import asyncio
import logging
import os
import random
import sqlite3
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message, ReplyKeyboardMarkup
)

# Railway Variables (set these in Railway -> Variables)
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "7987319415"))
CHANNEL_ID = int(os.getenv("CHANNEL_ID", "0"))

# Railway volume can be mounted at /data. Locally, SQLite is stored beside this file.
DATA_DIR = Path(os.getenv("DATA_DIR", "/data" if Path("/data").exists() else "."))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "miller_ton.db"

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add it in Railway Variables.")
if CHANNEL_ID == 0:
    raise RuntimeError("CHANNEL_ID is missing. Add your channel ID in Railway Variables.")

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())


class AdminStates(StatesGroup):
    giveaway_post = State()
    delivery = State()


class UserStates(StatesGroup):
    captcha = State()


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_message_id INTEGER,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS participants (
            giveaway_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            username TEXT,
            first_name TEXT,
            PRIMARY KEY (giveaway_id, user_id),
            FOREIGN KEY (giveaway_id) REFERENCES giveaways(id)
        );

        CREATE TABLE IF NOT EXISTS deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            photo_id TEXT NOT NULL,
            caption TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)


def is_admin(message: Message) -> bool:
    return bool(message.from_user and message.from_user.id == ADMIN_ID)


def active_giveaway():
    with connect_db() as db:
        return db.execute(
            "SELECT id FROM giveaways WHERE active=1 ORDER BY id DESC LIMIT 1"
        ).fetchone()


user_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🎁 Участвовать")],
        [KeyboardButton(text="📸 Выдачи")],
    ],
    resize_keyboard=True,
)

admin_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📝 Создать розыгрыш")],
        [KeyboardButton(text="🏆 Подвести итоги")],
        [KeyboardButton(text="📸 Добавить выдачу")],
        [KeyboardButton(text="📊 Статистика")],
    ],
    resize_keyboard=True,
)


async def begin_giveaway_entry(message: Message, state: FSMContext, giveaway_id: int):
    """Start captcha for the giveaway selected by the channel deep link."""
    with connect_db() as db:
        giveaway = db.execute(
            "SELECT active FROM giveaways WHERE id=?", (giveaway_id,)
        ).fetchone()
        exists = db.execute(
            "SELECT 1 FROM participants WHERE giveaway_id=? AND user_id=?",
            (giveaway_id, message.from_user.id),
        ).fetchone()

    if not giveaway or not giveaway[0]:
        await message.answer("Этот розыгрыш уже завершён или не существует.", reply_markup=user_menu)
        return
    if exists:
        await message.answer("✅ Ты уже участвуешь в этом розыгрыше!", reply_markup=user_menu)
        return

    a, b = random.randint(2, 15), random.randint(2, 15)
    await state.update_data(answer=a + b, giveaway_id=giveaway_id)
    await state.set_state(UserStates.captcha)
    await message.answer(
        "🎁 <b>Miller Ton</b>\n\n"
        "Чтобы принять участие, реши пример:\n\n"
        f"🧩 <b>{a} + {b} = ?</b>\n\n"
        "Напиши ответ цифрами."
    )


@dp.message(Command("start"))
async def start(message: Message, state: FSMContext):
    await state.clear()

    # A channel button opens: https://t.me/BOT_USERNAME?start=join_GIVEAWAY_ID
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].startswith("join_"):
        try:
            giveaway_id = int(parts[1][5:])
        except ValueError:
            giveaway_id = 0
        if giveaway_id:
            await begin_giveaway_entry(message, state, giveaway_id)
            return

    if is_admin(message):
        await message.answer(
            "🎁 <b>Miller Ton</b>\n\nПанель администратора.",
            reply_markup=admin_menu,
        )
    else:
        await message.answer(
            "🎁 <b>Добро пожаловать в Miller Ton!</b>\n\n"
            "Нажми кнопку «Участвовать» под постом в канале или используй меню бота.\n"
            "Также здесь можно посмотреть историю выдач.",
            reply_markup=user_menu,
        )


@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Действие отменено.",
        reply_markup=admin_menu if is_admin(message) else user_menu,
    )


# Admin: publish a giveaway post (text or photo with caption)
@dp.message(F.text == "📝 Создать розыгрыш")
async def create_giveaway(message: Message, state: FSMContext):
    if not is_admin(message):
        return
    await state.set_state(AdminStates.giveaway_post)
    await message.answer(
        "Отправь пост для канала: текст или фотографию с подписью.\n"
        "Для отмены отправь /cancel."
    )


@dp.message(AdminStates.giveaway_post)
async def publish_giveaway(message: Message, state: FSMContext):
    if not is_admin(message):
        return
    if not message.text and not message.photo:
        await message.answer("Поддерживаются текст или фото с подписью. Попробуй ещё раз.")
        return

    giveaway_id = None
    try:
        # Reserve an ID first so the channel button can contain a deep link to this giveaway.
        with connect_db() as db:
            cursor = db.execute(
                "INSERT INTO giveaways (channel_message_id, active) VALUES (NULL, 0)"
            )
            giveaway_id = cursor.lastrowid

        me = await bot.get_me()
        if not me.username:
            raise RuntimeError("У бота не задан username в BotFather")

        join_url = f"https://t.me/{me.username}?start=join_{giveaway_id}"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🎁 Участвовать", url=join_url)
        ]])
        sent = await message.copy_to(chat_id=CHANNEL_ID, reply_markup=keyboard)

        with connect_db() as db:
            db.execute("UPDATE giveaways SET active=0 WHERE active=1")
            db.execute(
                "UPDATE giveaways SET channel_message_id=?, active=1 WHERE id=?",
                (sent.message_id, giveaway_id),
            )

        await message.answer(
            "✅ Розыгрыш опубликован в канале!\n"
            "Под постом есть кнопка «Участвовать», которая открывает бота и запускает капчу.",
            reply_markup=admin_menu,
        )
        await state.clear()
    except Exception:
        logging.exception("Could not publish giveaway")
        if giveaway_id is not None:
            with connect_db() as db:
                db.execute("DELETE FROM giveaways WHERE id=?", (giveaway_id,))
        await message.answer(
            "❌ Не удалось опубликовать пост. Проверь ID канала и права бота."
        )


# User: join active giveaway through a simple math captcha
@dp.message(F.text == "🎁 Участвовать")
async def join_giveaway(message: Message, state: FSMContext):
    giveaway = active_giveaway()
    if not giveaway:
        await message.answer("Сейчас активных розыгрышей нет.")
        return
    await begin_giveaway_entry(message, state, giveaway[0])


@dp.message(UserStates.captcha)
async def check_captcha(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("Напиши ответ цифрами.")
        return

    data = await state.get_data()
    if int(message.text) != data["answer"]:
        await message.answer("❌ Неверно. Попробуй ещё раз.")
        return

    # Check that the same giveaway is still active.
    current = active_giveaway()
    if not current or current[0] != data["giveaway_id"]:
        await state.clear()
        await message.answer("Этот розыгрыш уже завершён. Проверь, есть ли новый.")
        return

    user = message.from_user
    with connect_db() as db:
        db.execute(
            """INSERT OR IGNORE INTO participants
               (giveaway_id, user_id, username, first_name)
               VALUES (?, ?, ?, ?)""",
            (data["giveaway_id"], user.id, user.username, user.first_name),
        )

    await state.clear()
    await message.answer("🎉 <b>Готово!</b> Ты участвуешь в розыгрыше Miller Ton.", reply_markup=user_menu)


# Admin: select a random winner and publish results to the channel.
@dp.message(F.text == "🏆 Подвести итоги")
async def draw_winner(message: Message):
    if not is_admin(message):
        return

    giveaway = active_giveaway()
    if not giveaway:
        await message.answer("Нет активного розыгрыша.")
        return

    giveaway_id = giveaway[0]
    with connect_db() as db:
        users = db.execute(
            "SELECT user_id, username, first_name FROM participants WHERE giveaway_id=?",
            (giveaway_id,),
        ).fetchall()

    if not users:
        await message.answer("В этом розыгрыше пока нет участников.")
        return

    winner_id, username, first_name = random.choice(users)
    if username:
        winner_link = f"@{username}"
    else:
        safe_name = (first_name or "Победитель").replace("<", "").replace(">", "")
        winner_link = f'<a href="tg://user?id={winner_id}">{safe_name}</a>'

    results_text = (
        "🏆 <b>ИТОГИ РОЗЫГРЫША MILLER TON</b>\n\n"
        f"🎉 Победитель: {winner_link}\n\n"
        "Поздравляем! Спасибо всем за участие ❤️"
    )

    try:
        await bot.send_message(CHANNEL_ID, results_text)
        with connect_db() as db:
            db.execute("UPDATE giveaways SET active=0 WHERE id=?", (giveaway_id,))
        await message.answer(
            f"✅ Итоги опубликованы!\nПобедитель: {winner_link}",
            reply_markup=admin_menu,
        )
    except Exception:
        logging.exception("Could not publish results")
        await message.answer("❌ Не удалось опубликовать итоги. Проверь права бота в канале.")


# Admin: save a photo of a delivered prize for the public gallery.
@dp.message(F.text == "📸 Добавить выдачу")
async def add_delivery_start(message: Message, state: FSMContext):
    if not is_admin(message):
        return
    await state.set_state(AdminStates.delivery)
    await message.answer(
        "Отправь фотографию выданного приза с подписью.\n"
        "Например: «Выдали победителю новый телефон».\n"
        "Для отмены отправь /cancel."
    )


@dp.message(AdminStates.delivery, F.photo)
async def save_delivery(message: Message, state: FSMContext):
    if not is_admin(message):
        return
    photo_id = message.photo[-1].file_id
    caption = message.caption or "🎁 Выдача Miller Ton"
    with connect_db() as db:
        db.execute(
            "INSERT INTO deliveries (photo_id, caption) VALUES (?, ?)",
            (photo_id, caption),
        )
    await state.clear()
    await message.answer("✅ Выдача добавлена в галерею.", reply_markup=admin_menu)


@dp.message(AdminStates.delivery)
async def delivery_needs_photo(message: Message):
    if is_admin(message):
        await message.answer("Пожалуйста, отправь именно фотографию с подписью или /cancel.")


# Public gallery
@dp.message(F.text == "📸 Выдачи")
async def show_deliveries(message: Message):
    with connect_db() as db:
        deliveries = db.execute(
            "SELECT photo_id, caption FROM deliveries ORDER BY id DESC"
        ).fetchall()

    if not deliveries:
        await message.answer("Пока выдач нет. Загляни позже!")
        return

    await message.answer("📸 <b>История выдач Miller Ton</b>")
    for photo_id, caption in deliveries:
        await message.answer_photo(photo=photo_id, caption=caption)


@dp.message(F.text == "📊 Статистика")
async def statistics(message: Message):
    if not is_admin(message):
        return
    giveaway = active_giveaway()
    if not giveaway:
        await message.answer("Сейчас нет активного розыгрыша.", reply_markup=admin_menu)
        return

    with connect_db() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM participants WHERE giveaway_id=?",
            (giveaway[0],),
        ).fetchone()[0]

    await message.answer(f"📊 <b>Miller Ton</b>\nУчастников: <b>{count}</b>")


async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    logging.info("Miller Ton bot is starting")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
