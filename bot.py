
import asyncio
import random
import sqlite3
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, ReplyKeyboardMarkup, KeyboardButton,
    CallbackQuery
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

# ========== SETTINGS ==========

TOKEN = "9241437489:AAGExGOgE-4iv-HUIWMz8Ub4jYPJi5kba0o"
ADMIN_ID = 7987319415
CHANNEL_ID = -1004426750067

bot = Bot(
    TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher(storage=MemoryStorage())

db = sqlite3.connect("miller_ton.db")
db.execute("PRAGMA foreign_keys = ON")

db.executescript("""
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER,
    active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS participants (
    giveaway_id INTEGER,
    user_id INTEGER,
    username TEXT,
    PRIMARY KEY (giveaway_id, user_id)
);

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id TEXT,
    caption TEXT
);
""")
db.commit()


# ========== KEYBOARDS ==========

user_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🎁 Участвовать")],
        [KeyboardButton(text="📸 Выдачи")]
    ],
    resize_keyboard=True
)

admin_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📝 Создать розыгрыш")],
        [KeyboardButton(text="🏆 Подвести итоги")],
        [KeyboardButton(text="📸 Добавить выдачу")],
        [KeyboardButton(text="📊 Статистика")]
    ],
    resize_keyboard=True
)


# ========== STATES ==========

class AdminStates(StatesGroup):
    post = State()
    delivery = State()


class UserStates(StatesGroup):
    captcha = State()


# ========== HELPERS ==========

def active_giveaway():
    return db.execute(
        "SELECT id FROM giveaways WHERE active = 1 ORDER BY id DESC LIMIT 1"
    ).fetchone()


def is_admin(message):
    return message.from_user.id == ADMIN_ID


# ========== START ==========

@dp.message(Command("start"))
async def start(message: Message, state: FSMContext):
    await state.clear()

    if is_admin(message):
        await message.answer(
            "🎁 <b>Miller Ton</b>\n\nПанель администратора.",
            reply_markup=admin_menu
        )
    else:
        await message.answer(
            "🎁 <b>Добро пожаловать в Miller Ton!</b>\n\n"
            "Участвуй в розыгрышах и выигрывай призы!",
            reply_markup=user_menu
        )


# ========== CREATE GIVEAWAY ==========

@dp.message(F.text == "📝 Создать розыгрыш")
async def create_giveaway(message: Message, state: FSMContext):
    if not is_admin(message):
        return

    await state.set_state(AdminStates.post)
    await message.answer(
        "Отправь фотографию с текстом или обычный текст конкурса."
    )


@dp.message(AdminStates.post)
async def publish_giveaway(message: Message, state: FSMContext):
    if not is_admin(message):
        return

    try:
        # Publish post in channel
        sent = await message.copy_to(CHANNEL_ID)

        # Close previous giveaway
        db.execute("UPDATE giveaways SET active = 0")

        # Create new giveaway
        db.execute(
            "INSERT INTO giveaways (post_id, active) VALUES (?, 1)",
            (sent.message_id,)
        )
        db.commit()

        await message.answer(
            "✅ Розыгрыш опубликован в канале!\n"
            "Теперь пользователи могут участвовать."
        )

    except Exception as e:
        await message.answer(f"Ошибка публикации: {e}")

    await state.clear()


# ========== JOIN GIVEAWAY ==========

@dp.message(F.text == "🎁 Участвовать")
async def join(message: Message, state: FSMContext):

    giveaway = active_giveaway()

    if not giveaway:
        await message.answer("Сейчас активных розыгрышей нет.")
        return

    giveaway_id = giveaway[0]
    user_id = message.from_user.id

    exists = db.execute(
        "SELECT 1 FROM participants WHERE giveaway_id=? AND user_id=?",
        (giveaway_id, user_id)
    ).fetchone()

    if exists:
        await message.answer("✅ Ты уже участвуешь в этом розыгрыше!")
        return

    a = random.randint(2, 15)
    b = random.randint(2, 15)

    await state.update_data(
        answer=a + b,
        giveaway_id=giveaway_id
    )
    await state.set_state(UserStates.captcha)

    await message.answer(
        f"🧩 Пройди капчу для участия:\n\n"
        f"<b>{a} + {b} = ?</b>\n\n"
        "Напиши ответ числом."
    )


@dp.message(UserStates.captcha)
async def check_captcha(message: Message, state: FSMContext):

    data = await state.get_data()

    try:
        answer = int(message.text)
    except (ValueError, TypeError):
        await message.answer("Напиши ответ цифрами.")
        return

    if answer != data["answer"]:
        await message.answer("❌ Неверно. Попробуй ещё раз.")
        return

    giveaway = db.execute(
        "SELECT active FROM giveaways WHERE id=?",
        (data["giveaway_id"],)
    ).fetchone()

    if not giveaway or not giveaway[0]:
        await state.clear()
        await message.answer("Этот розыгрыш уже завершён.")
        return

    user = message.from_user

    db.execute(
        "INSERT OR IGNORE INTO participants VALUES (?, ?, ?)",
        (data["giveaway_id"], user.id, user.username)
    )
    db.commit()

    await state.clear()

    await message.answer(
        "🎉 <b>Ты участвуешь в розыгрыше Miller Ton!</b>\n\n"
        "Удачи!"
    )


# ========== RESULTS ==========

@dp.message(F.text == "🏆 Подвести итоги")
async def results(message: Message):

    if not is_admin(message):
        return

    giveaway = active_giveaway()

    if not giveaway:
        await message.answer("Нет активного розыгрыша.")
        return

    giveaway_id = giveaway[0]

    users = db.execute(
        "SELECT user_id, username FROM participants WHERE giveaway_id=?",
        (giveaway_id,)
    ).fetchall()

    if not users:
        await message.answer("Пока нет участников.")
        return

    winner = random.choice(users)
    user_id, username = winner

    mention = (
        f"@{username}" if username
        else f'<a href="tg://user?id={user_id}">Победитель</a>'
    )

    result_text = (
        "🏆 <b>ИТОГИ РОЗЫГРЫША MILLER TON!</b>\n\n"
        f"🎉 Победитель: {mention}\n\n"
        "Поздравляем с победой! 🎁"
    )

    try:
        await bot.send_message(CHANNEL_ID, result_text)

        db.execute(
            "UPDATE giveaways SET active=0 WHERE id=?",
            (giveaway_id,)
        )
        db.commit()

        await message.answer(
            "✅ Итоги опубликованы!\n"
            f"Победитель: {mention}"
        )

    except Exception as e:
        await message.answer(f"Ошибка: {e}")


# ========== ADD DELIVERY ==========

@dp.message(F.text == "📸 Добавить выдачу")
async def add_delivery(message: Message, state: FSMContext):

    if not is_admin(message):
        return

    await state.set_state(AdminStates.delivery)

    await message.answer(
        "📸 Отправь фотографию выданного приза "
        "и добавь описание, например:\n\n"
        "Выдали победителю новый iPhone!"
    )


@dp.message(AdminStates.delivery, F.photo)
async def save_delivery(message: Message, state: FSMContext):

    if not is_admin(message):
        return

    photo_id = message.photo[-1].file_id
    caption = message.caption or "🎁 Выдача Miller Ton"

    db.execute(
        "INSERT INTO deliveries (photo_id, caption) VALUES (?, ?)",
        (photo_id, caption)
    )
    db.commit()

    await state.clear()

    await message.answer(
        "✅ Фотография добавлена в раздел выдач!",
        reply_markup=admin_menu
    )


# ========== DELIVERY GALLERY ==========

@dp.message(F.text == "📸 Выдачи")
async def show_deliveries(message: Message):

    deliveries = db.execute(
        "SELECT photo_id, caption FROM deliveries ORDER BY id DESC"
    ).fetchall()

    if not deliveries:
        await message.answer("Пока выдач нет.")
        return

    await message.answer("📸 <b>История выдач Miller Ton</b>")

    for photo_id, caption in deliveries:
        await message.answer_photo(
            photo_id,
            caption=caption
        )


# ========== STATISTICS ==========

@dp.message(F.text == "📊 Статистика")
async def stats(message: Message):

    if not is_admin(message):
        return

    giveaway = active_giveaway()

    if not giveaway:
        await message.answer("Нет активного розыгрыша.")
        return

    count = db.execute(
        "SELECT COUNT(*) FROM participants WHERE giveaway_id=?",
        (giveaway[0],)
    ).fetchone()[0]

    await message.answer(
        f"📊 <b>Miller Ton</b>\n\n"
        f"👥 Участников: {count}"
    )


# ========== RUN ==========

async def main():
    logging.basicConfig(level=logging.INFO)
    print("Miller Ton started!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
