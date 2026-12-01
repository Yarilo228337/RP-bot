import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("DISCORD_TOKEN")
TICKET_CATEGORY_ID = int(os.getenv("TICKET_CATEGORY_ID", 0))
CURATOR_ROLE_ID = int(os.getenv("CURATOR_ROLE_ID", 0))
GM_ROLE_ID = int(os.getenv("GM_ROLE_ID", 1543110412625518681))
RP_ACCESS_ROLE_ID = int(os.getenv("RP_ACCESS_ROLE_ID", 0))
RULES_CHANNEL_ID = int(os.getenv("RULES_CHANNEL_ID", 0))
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", 0))
OWNER_ID = int(os.getenv("OWNER_ID", 0))
PROXY_URL = os.getenv("PROXY_URL", "").strip() or None
DB_NAME = os.getenv("DB_NAME", "rp_bot.db")

LUMENS_IMAGE_PATH = "minfats.png"
WORLD_MAP_IMAGE_PATH = "world_map.png"

HARDCORE_ROLE_ID = 1543110412386574428
HARDCORE_PLUS_ROLE_ID = 1543110412386574427
NON_RP_ROLE_ID = 1543110412302553128

XP_ALLOWED_CATEGORY_IDS = {
    1543116425403568218,
    1543116132716777535,
    1543116180225785926,
    1543116255567806485,
    1543116617242779658,
}

MIN_RP_POST_CHARS = 500
BASE_RP_XP = 20
BONUS_XP_STEP_CHARS = 500
BONUS_XP_PER_STEP = 5
POST_MERGE_TIMEOUT = 25.0

LEVEL_REWARDS = {
    5: {
        "add": [1543110412122329115],  # LVL 5
        "remove": [],
    },
    8: {
        "add": [1543110412042764402],  # Сексозависимый
        "remove": [],
    },
    10: {
        "add": [1543110412122329114],  # LVL 10
        "remove": [1543110412122329115],  # LVL 5
    },
    15: {
        "add": [1543110412386574432, 1543110412122329113],  # Старший рольщик, LVL 15
        "remove": [1543110412122329114],  # LVL 10
    },
    20: {
        "add": [1543110412122329112],  # LVL 20
        "remove": [1543110412122329113],  # LVL 15
    },
    25: {
        "add": [1543110412122329111],  # LVL 25
        "remove": [1543110412122329112],  # LVL 20
    },
    30: {
        "add": [1543110412625518676, 1543110412122329110],  # Рольщик со стажем, LVL 30
        "remove": [1543110412386574432, 1543110412122329111],  # Старший рольщик, LVL 25
    },
    35: {
        "add": [1543110412122329109],  # LVL 35
        "remove": [1543110412122329110],  # LVL 30
    },
    40: {
        "add": [1543110412122329108],  # LVL 40
        "remove": [1543110412122329109],  # LVL 35
    },
    45: {
        "add": [1543110412042764408],  # LVL 45
        "remove": [1543110412122329108],  # LVL 40
    },
    50: {
        "add": [1543110412625518677, 1543110412042764407],  # Мастер RolePlay, LVL 50
        "remove": [1543110412625518676, 1543110412042764408],  # Рольщик со стажем, LVL 45
    },
    80: {
        "add": [1543110412738756633],  # Живая легенда
        "remove": [1543110412625518677],  # Мастер RolePlay
    },
}

ALL_LEVEL_ROLE_IDS = set()
for _cfg in LEVEL_REWARDS.values():
  ALL_LEVEL_ROLE_IDS.update(_cfg["add"])
  ALL_LEVEL_ROLE_IDS.update(_cfg["remove"])

AUTOROLES_DATA = [
    (1543110412386574428, "🩸 || Хардкор", "🩸"),
    (1543110412197957652, "📞 || Гартик", "📞"),
    (1543110412197957651, "📦 || Джекbox", "📦"),
    (1543110412197957650, "💬 || Поиск сорола", "💬"),
    (1543110412197957649, "💡 || Предложения", "💡"),
    (1543110412197957647, "🛢️ || Токсик", "🛢️"),
    (1543110412197957646, "🪑 || На чиле", "🪑"),
    (1543110412197957644, "👄 || Педик", "👄"),
    (1543110412197957643, "🤕 || Опущенный", "🤕"),
]