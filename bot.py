import asyncio
import html
import logging
import os
import re
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

# ----------------- КОНФИГУРАЦИЯ -----------------
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "1410351628"))  # Ваш числовой Telegram ID
# ------------------------------------------------

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
redis_url = os.getenv("REDIS_URL")
if os.getenv("VERCEL") == "1" and not redis_url:
    raise RuntimeError("REDIS_URL must be configured on Vercel for persistent bot state")

storage = RedisStorage.from_url(redis_url) if redis_url else MemoryStorage()
dp = Dispatcher(storage=storage)


class Form(StatesGroup):
    language = State()
    category = State()
    waiting_for_input = State()


class AdminReply(StatesGroup):
    waiting_for_reply = State()


REPLY_HEADERS = {
    "ru": "🔔 <b>Ответ от поддержки:</b>",
    "uz": "🔔 <b>Qo'llab-quvvatlash xizmati javobi:</b>",
}
DEFAULT_REPLY_HEADER = "🔔 <b>Ответ от поддержки / Qo'llab-quvvatlash xizmati javobi:</b>"


TEXTS = {
    "ru": {
        "welcome": "👋 Здравствуйте! Ответим в течении 3-х рабочих дней.\n Пожалуйста, выберите язык:\n\n👋 Assalomu alaykum! Arizalarga 3 ish kunida javob beriladi.\n  Iltimos, tilni tanlang:",
        "choose_action": "Выберите нужный раздел из меню ниже:",
        "btn_complaint": "⚠️ Жалоба / Претензия",
        "btn_improvement": "💡 Идея по улучшению продукта",
        "btn_order": "📦 Предложение / Заказ на продукт",
        "btn_lang": "🌐 Сменить язык",
        "prompt_complaint": "Пожалуйста, опишите вашу жалобу подробно. Вы также можете отправить фото.",
        "prompt_improvement": "Напишите ваше предложение или идею, что нам стоит улучшить или добавить:",
        "prompt_order": "Напишите, какой продукт вас интересует, количество или ваши пожелания:",
        "received": "✅ Спасибо! Ваше сообщение принято и передано руководству.",
        "btn_back": "⬅️ Отмена / Назад",
    },
    "uz": {
        "welcome": "👋 Assalomu alaykum! Arizalarga 3 ish kunida javob beriladi.\n  Iltimos, tilni tanlang: \n\n👋 Здравствуйте! Ответим в течении 3-х рабочих дней.\n  Пожалуйста, выберите язык:",
        "choose_action": "Quyidagi bo'limlardan birini tanlang:",
        "btn_complaint": "⚠️ Shikoyat / E'tiroz",
        "btn_improvement": "💡 Mahsulotni yaxshilash bo'yicha taklif",
        "btn_order": "📦 Taklif yoki buyurtma berish",
        "btn_lang": "🌐 Tilni o'zgartirish",
        "prompt_complaint": "Iltimos, shikoyatingizni batafsil yozib qoldiring. Rasm ham yuborishingiz mumkin.",
        "prompt_improvement": "Mahsulotimizni qanday yaxshilash yoki nima qo'shish bo'yicha taklifingizni yozing:",
        "prompt_order": "Qaysi mahsulot yoki qanday buyurtma sizni qiziqtirayotganini yozib qoldiring:",
        "received": "✅ Rahmat! Xabaringiz qabul qilindi va rahbariyatga yetkazildi.",
        "btn_back": "⬅️ Bekor qilish / Orqaga",
    },
}


def get_lang_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru"),
                InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="lang_uz"),
            ]
        ]
    )


def get_main_keyboard(lang: str):
    t = TEXTS[lang]
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t["btn_complaint"])],
            [KeyboardButton(text=t["btn_improvement"])],
            [KeyboardButton(text=t["btn_order"])],
            [KeyboardButton(text=t["btn_lang"])],
        ],
        resize_keyboard=True,
    )


def get_cancel_keyboard(lang: str):
    t = TEXTS[lang]
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t["btn_back"])]],
        resize_keyboard=True,
    )


def get_admin_reply_keyboard(user_id: int, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 Ответить клиенту",
                    callback_data=f"reply_to:{user_id}:{lang}",
                )
            ]
        ]
    )


def get_admin_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="reply_cancel")]
        ]
    )


async def send_reply_to_client(
    target_user_id: int,
    admin_message: types.Message | None = None,
    text: str | None = None,
    client_lang: str | None = None,
) -> None:
    """Send an anonymous reply from the bot to a client without exposing the owner's username."""
    header = REPLY_HEADERS.get(client_lang or "", DEFAULT_REPLY_HEADER)
    reply_text = text if text is not None else (admin_message.text if admin_message else None)

    if reply_text is not None:
        await bot.send_message(
            chat_id=target_user_id,
            text=f"{header}\n\n{html.escape(reply_text)}",
            parse_mode="HTML",
        )
        return

    if admin_message is not None:
        await bot.send_message(
            chat_id=target_user_id,
            text=header,
            parse_mode="HTML",
        )
        await bot.copy_message(
            chat_id=target_user_id,
            from_chat_id=admin_message.chat.id,
            message_id=admin_message.message_id,
        )


# --- Ответ администратора (кнопка, /reply или Reply на сообщение) ---
@dp.callback_query(F.from_user.id == ADMIN_ID, F.data == "reply_cancel")
async def admin_reply_cancel_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Отправка ответа отменена.")
    await callback.answer()


@dp.callback_query(F.from_user.id == ADMIN_ID, F.data.startswith("reply_to:"))
async def admin_reply_button_callback(callback: types.CallbackQuery, state: FSMContext):
    parts = callback.data.split(":")
    target_user_id = int(parts[1])
    client_lang = parts[2] if len(parts) > 2 else ""

    await state.set_state(AdminReply.waiting_for_reply)
    await state.update_data(reply_target_id=target_user_id, reply_target_lang=client_lang)

    await callback.message.answer(
        f"✍️ Напишите ответ для клиента (ID: <code>{target_user_id}</code>).\n"
        f"Вы можете отправить текст, фото, документ или голосовое сообщение — клиент получит его от имени бота.",
        parse_mode="HTML",
        reply_markup=get_admin_cancel_keyboard(),
    )
    await callback.answer()


@dp.message(AdminReply.waiting_for_reply, F.from_user.id == ADMIN_ID, Command("cancel"))
async def admin_reply_cancel_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Отправка ответа отменена.")


@dp.message(AdminReply.waiting_for_reply, F.from_user.id == ADMIN_ID)
async def admin_reply_state_handler(message: types.Message, state: FSMContext):
    data = await state.get_data()
    target_user_id = data.get("reply_target_id")
    client_lang = data.get("reply_target_lang")

    if not target_user_id:
        await state.clear()
        await message.reply("⚠️ Не найден получатель. Нажмите «💬 Ответить клиенту» снова.")
        return

    try:
        await send_reply_to_client(
            target_user_id=target_user_id,
            admin_message=message,
            client_lang=client_lang,
        )
        await state.clear()
        await message.reply(f"✅ Ответ успешно отправлен клиенту (ID: <code>{target_user_id}</code>)!", parse_mode="HTML")
    except Exception as e:
        await message.reply(f"❌ Не удалось отправить ответ: {e}")


@dp.message(F.from_user.id == ADMIN_ID, Command("reply"))
async def admin_reply_command(message: types.Message, state: FSMContext):
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2 or not parts[1].isdigit():
        await message.reply(
            "Использование:\n"
            "<code>/reply ID_клиента текст ответа</code>\n"
            "или\n"
            "<code>/reply ID_клиента</code> — чтобы отправить сообщение (текст/фото/файл) следующим шагом.",
            parse_mode="HTML",
        )
        return

    target_user_id = int(parts[1])
    if len(parts) == 3 and parts[2].strip():
        try:
            await send_reply_to_client(target_user_id=target_user_id, text=parts[2].strip())
            await message.reply(f"✅ Ответ успешно отправлен клиенту (ID: <code>{target_user_id}</code>)!", parse_mode="HTML")
        except Exception as e:
            await message.reply(f"❌ Не удалось отправить ответ: {e}")
        return

    await state.set_state(AdminReply.waiting_for_reply)
    await state.update_data(reply_target_id=target_user_id, reply_target_lang="")
    await message.reply(
        f"✍️ Отправьте сообщение для клиента (ID: <code>{target_user_id}</code>).",
        parse_mode="HTML",
        reply_markup=get_admin_cancel_keyboard(),
    )


@dp.message(F.from_user.id == ADMIN_ID, F.reply_to_message)
async def admin_reply_handler(message: types.Message):
    replied = message.reply_to_message
    source_text = replied.text or replied.caption or ""
    id_match = re.search(r"#id(\d+)", source_text)

    if not id_match:
        await message.reply("⚠️ Не удалось найти ID пользователя в этом сообщении.")
        return

    target_user_id = int(id_match.group(1))
    lang_match = re.search(r"#lang_(ru|uz)", source_text)
    client_lang = lang_match.group(1) if lang_match else None

    try:
        await send_reply_to_client(
            target_user_id=target_user_id,
            admin_message=message,
            client_lang=client_lang,
        )
        await message.reply("✅ Ответ успешно отправлен пользователю!")
    except Exception as e:
        await message.reply(f"❌ Не удалось отправить ответ: {e}")


# --- Старт и смена языка ---
@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(TEXTS["ru"]["welcome"], reply_markup=get_lang_keyboard())
    await state.set_state(Form.language)


@dp.callback_query(F.data.startswith("lang_"))
async def set_language(callback: types.CallbackQuery, state: FSMContext):
    lang = callback.data.split("_")[1]
    await state.update_data(lang=lang)
    await callback.message.delete()
    await callback.message.answer(
        TEXTS[lang]["choose_action"], reply_markup=get_main_keyboard(lang)
    )
    await state.set_state(Form.category)


@dp.message(Form.category)
async def process_menu_selection(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("lang", "ru")
    t = TEXTS[lang]
    text = message.text

    if text in [TEXTS["ru"]["btn_lang"], TEXTS["uz"]["btn_lang"]]:
        await message.answer(t["welcome"], reply_markup=get_lang_keyboard())
        await state.set_state(Form.language)
        return

    category_map = {
        t["btn_complaint"]: ("Жалоба / Shikoyat", t["prompt_complaint"]),
        t["btn_improvement"]: (
            "Идея по улучшению / Taklif",
            t["prompt_improvement"],
        ),
        t["btn_order"]: ("Предложение заказа / Buyurtma", t["prompt_order"]),
    }

    if text in category_map:
        cat_name, prompt = category_map[text]
        await state.update_data(selected_category=cat_name)
        await message.answer(prompt, reply_markup=get_cancel_keyboard(lang))
        await state.set_state(Form.waiting_for_input)
    else:
        await message.answer(t["choose_action"], reply_markup=get_main_keyboard(lang))


# --- Приём обращения от клиента ---
@dp.message(Form.waiting_for_input)
async def handle_user_submission(message: types.Message, state: FSMContext):
    data = await state.get_data()
    lang = data.get("lang", "ru")
    category = data.get("selected_category", "Обращение")
    t = TEXTS[lang]

    if message.text in [TEXTS["ru"]["btn_back"], TEXTS["uz"]["btn_back"]]:
        await message.answer(
            t["choose_action"], reply_markup=get_main_keyboard(lang)
        )
        await state.set_state(Form.category)
        return

    user = message.from_user
    username_str = f"@{html.escape(user.username)}" if user.username else "Нет юзернейма"
    safe_name = html.escape(user.full_name or "Без имени")
    safe_category = html.escape(category)
    reply_markup = get_admin_reply_keyboard(user.id, lang)

    # В начало сообщения добавляем теги #id... и #lang_... для ответа через Reply
    admin_header = (
        f"📩 <b>НОВОЕ ОБРАЩЕНИЕ</b> #id{user.id} #lang_{lang}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>Категория:</b> {safe_category}\n"
        f"👤 <b>Клиент:</b> {safe_name}\n"
        f"🔗 <b>Username:</b> {username_str}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
    )

    try:
        if message.text:
            await bot.send_message(
                chat_id=ADMIN_ID,
                text=f"{admin_header}💬 <b>Текст:</b>\n{html.escape(message.text)}",
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
        elif message.photo:
            photo_id = message.photo[-1].file_id
            safe_caption = html.escape(message.caption) if message.caption else "Без текста"
            await bot.send_photo(
                chat_id=ADMIN_ID,
                photo=photo_id,
                caption=f"{admin_header}💬 <b>Подпись:</b>\n{safe_caption}",
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
        else:
            await bot.send_message(
                chat_id=ADMIN_ID,
                text=f"{admin_header}📎 <b>Вложение ниже:</b>",
                parse_mode="HTML",
                reply_markup=reply_markup,
            )
            await bot.copy_message(
                chat_id=ADMIN_ID,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )

        await message.answer(t["received"], reply_markup=get_main_keyboard(lang))
        await state.set_state(Form.category)

    except Exception as e:
        logging.error(f"Error forwarding: {e}")
        await message.answer(
            "Произошла ошибка. Пожалуйста, попробуйте позже.",
            reply_markup=get_main_keyboard(lang),
        )


async def main():
    print("Bot is running...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())