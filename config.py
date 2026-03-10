import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Токен бота от @BotFather
    TOKEN = os.getenv("TOKEN")

    # ID вашего канала
    CHANNEL_ID = int(os.getenv("CHANNEL_ID", -1001234567890))

    # ID админов
    ADMIN_IDS_STR = os.getenv("ADMIN_IDS", "")
    if ADMIN_IDS_STR:
        ADMIN_IDS = [int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip()]
    else:
        ADMIN_IDS = []

    # Пароль для админ-панели
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

    # Цена платного открытия
    PAID_OPEN_PRICE = 75

    # Конверсия файдюкоинов в тенге
    FAIDYUCOIN_VALUE = 75

    # Награда за реферала
    REFERRAL_REWARD = 750

    # Длительность периода в днях
    PERIOD_DAYS = 3

    # Путь к папке с карточками
    CARDS_PATH = "data"

    # Время между открытиями в секундах (1 час)
    COOLDOWN_SECONDS = 3600