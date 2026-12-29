# Telegram bot on Vercel

This bot uses Telegram webhooks on Vercel. Its FSM state is stored in Redis so
conversation state survives separate serverless function invocations.

## Deploy

1. Import this GitHub repository into Vercel and deploy it.
2. Add these environment variables to the Vercel project:
   - `BOT_TOKEN`: the bot token from BotFather.
   - `WEBHOOK_SECRET`: a random 1-256 character string containing only letters,
     digits, `_`, or `-`.
   - `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` (or `KV_REST_API_URL` / `KV_REST_API_TOKEN`): recommended on Vercel so FSM state uses stateless HTTPS instead of TCP Redis sockets.
   - `REDIS_URL`: optional TCP Redis fallback (`redis://` or `rediss://`) if REST env vars are not set.
3. Ensure **System Environment Variables** are enabled for the project.
4. Redeploy after saving the environment variables.
5. Open the production deployment URL once. On its first request, the app
   registers the Telegram webhook using Vercel's production URL automatically.

The webhook endpoint is `/webhook`. The root URL returns a small health check.
