import asyncio
import csv
import html
import io
import json
import logging
import os
import re
import secrets
import sqlite3

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest
)
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    BufferedInputFile
)

# ============================================
# МИЛЛЕР STARS — НАСТРОЙКИ
# ============================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID = 7987319415

SUPPORT = os.getenv(
    "SUPPORT_USERNAME", ""
).lstrip("@")

# Реквизиты для оплаты
SBER_PHONE = "+7 909 338 45 56"
SBER_PHONE_RAW = "79093384556"

# Цены Stars (в копейках)
# Для пакетов используются цены, заданные вручную.
# Для произвольного количества 50–199 действует 1,40 ₽/шт.; от 200 — 1,35 ₽/шт.
STAR_PACKAGE_PRICES = {
    50: 7000,     # 70,00 ₽
    100: 13700,   # 137,00 ₽
    150: 20300,   # 203,00 ₽
    200: 27000,   # 270,00 ₽
}
STAR_PRICE_PER_STAR = 135  # 1,35 ₽ за звезду для остальных количеств
STAR_PAYMENT_FEE = 130    # +1,30 ₽ к сумме перевода
STAR_COST = 140           # текущая себестоимость: 1,40 ₽ за звезду
MIN_STARS = 50
MAX_STARS = 100000

# Premium: цена продажи и себестоимость (копейки)
PREMIUM = {
    3: 115000,
    6: 150000,
    12: 255000
}

PREMIUM_COST = {
    3: 100000,   # себестоимость 3 мес — 1 000 ₽
    6: 130000,   # 1 300 ₽
    12: 220000   # 2 200 ₽
}

# Конкурс завершается 5 января 2027 года в 18:00 по Москве.
MOSCOW_TZ = timezone(timedelta(hours=3))
CONTEST_END = datetime(2027, 1, 5, 18, 0, tzinfo=MOSCOW_TZ)
CONTEST_END_TEXT = "5 января 2027 года, 18:00 МСК"

if not TOKEN:
    raise ValueError(
        "Не указан BOT_TOKEN в файле .env"
    )

bot = Bot(
    token=TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML
    )
)

dp = Dispatcher()

dp.message.filter(
    F.chat.type == "private"
)

dp.callback_query.filter(
    F.message.chat.type == "private"
)

# ============================================
# БАЗА ДАННЫХ
# ============================================

db = sqlite3.connect(
    BASE_DIR / "miller_stars.db"
)

db.row_factory = sqlite3.Row

db.execute("PRAGMA journal_mode=WAL")

db.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
)
""")
