from collections.abc import Mapping
import json
import logging
import os
from typing import Any

import aiohttp
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import (
    BaseStorage,
    DefaultKeyBuilder,
    StateType,
    StorageKey,
)
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

logger = logging.getLogger(__name__)


class UpstashRestStorage(BaseStorage):
    """FSM storage backed by Upstash Redis REST API (stateless HTTPS, safe on Vercel)."""

    def __init__(self, url: str, token: str, timeout_seconds: float = 5.0) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self._key_builder = DefaultKeyBuilder()

    async def _command(self, *args: str) -> Any:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }
        async with aiohttp.ClientSession(timeout=self._timeout) as session:
            async with session.post(self._url, headers=headers, json=list(args)) as resp:
                resp.raise_for_status()
                payload = await resp.json()
                if "error" in payload:
                    raise RuntimeError(f"Upstash REST error: {payload['error']}")
                return payload.get("result")

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        redis_key = self._key_builder.build(key, "state")
        state_value = state.state if isinstance(state, State) else state
        if state_value is None:
            await self._command("DEL", redis_key)
        else:
            await self._command("SET", redis_key, str(state_value))

    async def get_state(self, key: StorageKey) -> str | None:
        redis_key = self._key_builder.build(key, "state")
        result = await self._command("GET", redis_key)
        return str(result) if result is not None else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        redis_key = self._key_builder.build(key, "data")
        if not data:
            await self._command("DEL", redis_key)
        else:
            await self._command("SET", redis_key, json.dumps(dict(data)))

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        redis_key = self._key_builder.build(key, "data")
        result = await self._command("GET", redis_key)
        if not result:
            return {}
        return json.loads(result)

    async def close(self) -> None:
        return None


class ResilientStorage(BaseStorage):
    """Wrap a primary storage and fall back to MemoryStorage if the primary backend fails."""

    def __init__(self, primary: BaseStorage, fallback: BaseStorage | None = None) -> None:
        self._primary = primary
        self._fallback = fallback or MemoryStorage()

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        try:
            await self._primary.set_state(key=key, state=state)
        except Exception as exc:
            logger.warning("Primary FSM storage set_state failed (%s); using memory fallback", exc)
            await self._fallback.set_state(key=key, state=state)

    async def get_state(self, key: StorageKey) -> str | None:
        try:
            return await self._primary.get_state(key=key)
        except Exception as exc:
            logger.warning("Primary FSM storage get_state failed (%s); using memory fallback", exc)
            return await self._fallback.get_state(key=key)

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        try:
            await self._primary.set_data(key=key, data=data)
        except Exception as exc:
            logger.warning("Primary FSM storage set_data failed (%s); using memory fallback", exc)
            await self._fallback.set_data(key=key, data=data)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        try:
            return await self._primary.get_data(key=key)
        except Exception as exc:
            logger.warning("Primary FSM storage get_data failed (%s); using memory fallback", exc)
            return await self._fallback.get_data(key=key)

    async def close(self) -> None:
        await self._primary.close()
        await self._fallback.close()


def create_storage() -> BaseStorage:
    """Create the best available FSM storage for the current environment."""
    rest_url = os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL")
    rest_token = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN")
    if rest_url and rest_token:
        return ResilientStorage(UpstashRestStorage(url=rest_url, token=rest_token))

    redis_url = os.getenv("REDIS_URL")
    if redis_url:
        redis_client = Redis.from_url(
            redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        return ResilientStorage(RedisStorage(redis=redis_client))

    if os.getenv("VERCEL") == "1":
        logger.warning("No Redis credentials configured on Vercel; using in-memory FSM storage")

    return MemoryStorage()
