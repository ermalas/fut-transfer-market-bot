
import asyncio
import logging
import os
import sqlite3
import html

from threading import Thread
from flask import Flask

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)

# =========================
# НАСТРОЙКИ
# =========================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_GROUP_ID = os.getenv("ADMIN_GROUP_ID")
PUBLIC_CHANNEL_ID = os.getenv("PUBLIC_CHANNEL_ID", "").strip()

if not TOKEN:
    raise ValueError("Не задан BOT_TOKEN")

if not ADMIN_GROUP_ID:
    raise ValueError("Не задан ADMIN_GROUP_ID")

ADMIN_GROUP_ID = int(ADMIN_GROUP_ID)

bot = Bot(
    token=TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)

dp = Dispatcher(storage=MemoryStorage())

logging.basicConfig(level=logging.INFO)

# =========================
# FLASK ДЛЯ RENDER
# =========================

app = Flask(__name__)

@app.route("/")
def home():
    return "FUT TRANSFER MARKET ONLINE"

def run_flask():
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)


# =========================
# БАЗА ДАННЫХ
# =========================

db = sqlite3.connect("market.db", check_same_thread=False)
cursor = db.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    author TEXT,
    category TEXT,
    content TEXT,
    status TEXT DEFAULT 'pending'
)
""")

db.commit()


# =========================
# ФОРМЫ
# =========================

FORMS = {
    "🔎 Поиск игроков": [
        "Название команды",
        "Дополнительная информация"
    ],

    "🆓 Свободный агент": [
        "Никнейм игрока",
        "Позиция",
        "Информация о себе"
    ],

    "⚽ Поиск товы": [
        "Название клуба",
        "Желаемое время",
        "Дополнительная информация"
    ],

    "🔄 Переход в клуб": [
        "Никнейм игрока",
        "Текущий клуб",
        "Новый клуб",
        "Позиция"
    ],

    "✏️ Смена никнейма": [
        "Старый никнейм",
        "Новый никнейм"
    ],

    "📋 Смена позиции": [
        "Никнейм игрока",
        "Текущая позиция",
        "Новая позиция"
    ],

    "🏁 Завершение карьеры": [
        "Никнейм игрока",
        "Последний клуб"
    ],

    "↩️ Возврат карьеры": [
        "Никнейм игрока",
        "Последний клуб",
        "Дополнительная информация"
    ]
}

PUBLIC_CATEGORIES = {
    "🔎 Поиск игроков",
    "🆓 Свободный агент",
    "⚽ Поиск товы"
}


# =========================
# КЛАВИАТУРА
# =========================

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="🔎 Поиск игроков"),
            KeyboardButton(text="🆓 Свободный агент")
        ],
        [
            KeyboardButton(text="⚽ Поиск товы"),
            KeyboardButton(text="🔄 Переход в клуб")
        ],
        [
            KeyboardButton(text="✏️ Смена никнейма"),
            KeyboardButton(text="📋 Смена позиции")
        ],
        [
            KeyboardButton(text="🏁 Завершение карьеры"),
            KeyboardButton(text="↩️ Возврат карьеры")
        ]
    ],
    resize_keyboard=True
)


class Form(StatesGroup):
    waiting_answer = State()


# =========================
# КНОПКИ АДМИНОВ
# =========================

def admin_keyboard(application_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Принять",
                    callback_data=f"accept:{application_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{application_id}"
                )
            ]
        ]
    )


# =========================
# ПРОВЕРКА АДМИНА
# =========================

async def is_admin(user_id):
    try:
        member = await bot.get_chat_member(
            ADMIN_GROUP_ID,
            user_id
        )

        return member.status in (
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR
        )

    except Exception:
        return False


# =========================
# СТАРТ
# =========================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "⚽ <b>FUT TRANSFER MARKET</b>\n\n"
        "Привет! Какое объявление ты хочешь увидеть?",
        reply_markup=main_keyboard
    )


@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "❌ Заполнение отменено.",
        reply_markup=main_keyboard
    )


# =========================
# ВЫБОР РАЗДЕЛА
# =========================

@dp.message(F.text.in_(list(FORMS.keys())))
async def choose_form(message: Message, state: FSMContext):
    category = message.text
    fields = FORMS[category]

    await state.clear()

    await state.update_data(
        category=category,
        fields=fields,
        answers=[],
        index=0
    )

    await state.set_state(Form.waiting_answer)

    await message.answer(
        f"📋 <b>{html.escape(category)}</b>\n\n"
        f"Введите: <b>{html.escape(fields[0])}</b>\n\n"
        "Для отмены напишите /cancel."
    )


# =========================
# ПОЛУЧЕНИЕ ОТВЕТОВ
# =========================

@dp.message(Form.waiting_answer, F.text)
async def receive_answer(message: Message, state: FSMContext):
    answer = message.text.strip()

    if not answer:
        await message.answer("Пожалуйста, заполните поле.")
        return

    if len(answer) > 1500:
        await message.answer(
            "Слишком длинный ответ. Максимум 1500 символов."
        )
        return

    data = await state.get_data()

    answers = data["answers"]
    fields = data["fields"]
    index = data["index"]

    answers.append(answer)
    index += 1

    if index < len(fields):
        await state.update_data(
            answers=answers,
            index=index
        )

        await message.answer(
            f"Введите: <b>{html.escape(fields[index])}</b>"
        )
        return

    category = data["category"]

    if message.from_user.username:
        author = "@" + message.from_user.username
    else:
        author = message.from_user.full_name

    content = "\n".join(
        f"📝 <b>{html.escape(field)}:</b> "
        f"{html.escape(value)}"
        for field, value in zip(fields, answers)
    )

    cursor.execute(
        """
        INSERT INTO applications
        (user_id, author, category, content, status)
        VALUES (?, ?, ?, ?, 'pending')
        """,
        (
            message.from_user.id,
            author,
            category,
            content
        )
    )

    db.commit()

    application_id = cursor.lastrowid

    admin_text = (
        "📥 <b>НОВОЕ ОБЪЯВЛЕНИЕ / ЗАЯВКА</b>\n\n"
        f"<b>Раздел:</b> {html.escape(category)}\n\n"
        f"{content}\n\n"
        "━━━━━━━━━━━━━━\n"
        f"👤 <b>Автор:</b> {html.escape(author)}"
    )

    try:
        await bot.send_message(
            ADMIN_GROUP_ID,
            admin_text,
            reply_markup=admin_keyboard(application_id)
        )

        await message.answer(
            "✅ <b>ЗАЯВКА ОТПРАВЛЕНА!</b>\n\n"
            "Твоя заявка передана администрации "
            "FUT TRANSFER MARKET.\n"
            "Ожидай проверки.",
            reply_markup=main_keyboard
        )

    except Exception:
        logging.exception("Ошибка отправки заявки")

        cursor.execute(
            "UPDATE applications SET status = 'failed' WHERE id = ?",
            (application_id,)
        )
        db.commit()

        await message.answer(
            "⚠️ Не удалось отправить заявку. "
            "Попробуй позже.",
            reply_markup=main_keyboard
        )

    await state.clear()


@dp.message(Form.waiting_answer)
async def wrong_answer(message: Message):
    await message.answer(
        "Пожалуйста, отправь ответ обычным текстом."
    )


# =========================
# ПРИНЯТИЕ ЗАЯВКИ
# =========================

@dp.callback_query(F.data.startswith("accept:"))
async def accept_application(callback: CallbackQuery):

    if callback.message.chat.id != ADMIN_GROUP_ID:
        await callback.answer("Недоступно.", show_alert=True)
        return

    if not await is_admin(callback.from_user.id):
        await callback.answer(
            "У тебя нет прав администратора.",
            show_alert=True
        )
        return

    application_id = int(callback.data.split(":")[1])

    cursor.execute(
        "SELECT user_id, category, content, status "
        "FROM applications WHERE id = ?",
        (application_id,)
    )
    application = cursor.fetchone()

    if not application or application[3] != "pending":
        await callback.answer(
            "Заявка уже обработана или не найдена.",
            show_alert=True
        )
        return

    user_id, category, content, status = application

    cursor.execute(
        "UPDATE applications SET status = 'accepted' "
        "WHERE id = ? AND status = 'pending'",
        (application_id,)
    )
    db.commit()

    if cursor.rowcount == 0:
        await callback.answer("Заявка уже обработана.")
        return

    published = False

    if category in PUBLIC_CATEGORIES and PUBLIC_CHANNEL_ID:
        try:
            await bot.send_message(
                PUBLIC_CHANNEL_ID,
                f"⚽ <b>FUT TRANSFER MARKET</b>\n\n"
                f"<b>{html.escape(category)}</b>\n\n"
                f"{content}"
            )
            published = True
        except Exception:
            logging.exception("Не удалось опубликовать объявление")

    try:
        if category in PUBLIC_CATEGORIES:
            if published:
                user_text = (
                    "✅ <b>ТВОЁ ОБЪЯВЛЕНИЕ ОДОБРЕНО!</b>\n\n"
                    "Оно опубликовано в канале FUT TRANSFER MARKET."
                )
            elif PUBLIC_CHANNEL_ID:
                user_text = (
                    "✅ <b>ОБЪЯВЛЕНИЕ ОДОБРЕНО!</b>\n\n"
                    "Но опубликовать его в канале не удалось. "
                    "Обратись к администрации."
                )
            else:
                user_text = (
                    "✅ <b>ОБЪЯВЛЕНИЕ ОДОБРЕНО!</b>\n\n"
                    "Администрация приняла твоё объявление."
                )
        else:
            user_text = (
                "✅ <b>ТВОЯ ЗАЯВКА ПРИНЯТА!</b>\n\n"
                "Администрация одобрила твою заявку."
            )

        await bot.send_message(user_id, user_text)

    except Exception:
        logging.warning("Не удалось уведомить пользователя")

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Заявка принята!")


# =========================
# ОТКЛОНЕНИЕ ЗАЯВКИ
# =========================

@dp.callback_query(F.data.startswith("reject:"))
async def reject_application(callback: CallbackQuery):

    if callback.message.chat.id != ADMIN_GROUP_ID:
        await callback.answer("Недоступно.", show_alert=True)
        return

    if not await is_admin(callback.from_user.id):
        await callback.answer(
            "У тебя нет прав администратора.",
            show_alert=True
        )
        return

    application_id = int(callback.data.split(":")[1])

    cursor.execute(
        "SELECT user_id, status FROM applications WHERE id = ?",
        (application_id,)
    )
    application = cursor.fetchone()

    if not application or application[1] != "pending":
        await callback.answer(
            "Заявка уже обработана или не найдена.",
            show_alert=True
        )
        return

    user_id = application[0]

    cursor.execute(
        "UPDATE applications SET status = 'rejected' "
        "WHERE id = ? AND status = 'pending'",
        (application_id,)
    )
    db.commit()

    if cursor.rowcount == 0:
        await callback.answer("Заявка уже обработана.")
        return

    try:
        await bot.send_message(
            user_id,
            "❌ <b>ТВОЯ ЗАЯВКА ОТКЛОНЕНА</b>\n\n"
            "Администрация FUT TRANSFER MARKET "
            "не одобрила твою заявку."
        )
    except Exception:
        logging.warning("Не удалось уведомить пользователя")

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Заявка отклонена!")


# =========================
# ЗАПУСК
# =========================

async def main():
    Thread(
        target=run_flask,
        daemon=True
    ).start()

    logging.info("FUT TRANSFER MARKET запущен!")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
  
