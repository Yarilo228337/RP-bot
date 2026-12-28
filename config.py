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
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", 1543110415129780229))
OWNER_ID = int(os.getenv("OWNER_ID", 0))
PROXY_URL = os.getenv("PROXY_URL", "").strip() or None

DATA_DIR = (
    os.getenv("DATA_DIR")
    or (
        "/app/data"
        if os.path.isdir("/app/data")
        else ("data" if os.path.isdir("data") else ".")
    )
)
os.makedirs(DATA_DIR, exist_ok=True)
DB_NAME = os.getenv("DB_NAME") or os.path.join(DATA_DIR, "rp_bot.db")

print(f"[DB DEBUG] cwd={os.getcwd()}")
print(f"[DB DEBUG] DATA_DIR={DATA_DIR}")
print(f"[DB DEBUG] DB_NAME={DB_NAME} (abs={os.path.abspath(DB_NAME)})")
print(f"[DB DEBUG] exists={os.path.exists(DB_NAME)}")
if os.path.isdir("/app/data"):
  try:
    print(f"[DB DEBUG] /app/data={os.listdir('/app/data')}")
  except OSError as exc:
    print(f"[DB DEBUG] /app/data error={exc}")

LUMENS_EMOJI = (
    os.getenv("LUMENS_EMOJI", "<:lumens:1578075192222027857>").strip()
    or "<:lumens:1578075192222027857>"
)

LUMENS_IMAGE_PATH = "minfats.png"
WORLD_MAP_IMAGE_PATH = "world_map.png"

HARDCORE_ROLE_ID = 1543110412386574428
HARDCORE_PLUS_ROLE_ID = 1543110412386574427
NON_RP_ROLE_ID = 1543110412302553128
SEX_ADDICT_ROLE_ID = 1543110412042764402

TAVERN_THREAD_ID = 1575103558695526440

LEVEL_TOKEN_MILESTONE = 5
LEVEL_TOKENS_PER_MILESTONE = 2
SLOT_BOOST_LUMENS = 250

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

# Сезонный пропуск (обновляется каждые 3 месяца, 30 фиксированных ступеней).
SEASON_MONTHS = 3
SEASON_PASS_TOTAL_TIERS = 30
SEASON_PASS_PER_PAGE = 10
SEASON_PASS_MAX_XP = 3000


def _build_season_rewards() -> list[dict]:
  rewards: list[dict] = []
  for tier in range(1, SEASON_PASS_TOTAL_TIERS + 1):
    # Плавная кривая до 3000 XP за 30 ступеней.
    req_xp = int(round(SEASON_PASS_MAX_XP * ((tier / SEASON_PASS_TOTAL_TIERS) ** 1.15)))
    tokens = 2 if tier in (10, 20, 30) else (1 if tier % 5 == 0 else 0)
    lumens = 250 if tier == 30 else (150 if tier % 3 == 0 else 75)
    item_name = ""
    item_qty = 0
    if tier == 5:
      item_name, item_qty = "Сухой паёк глубин", 2
    elif tier == 10:
      item_name, item_qty = "Флакон стабилизации", 1
    elif tier == 15:
      item_name, item_qty = "Редкий реагент глубин", 1
    elif tier == 20:
      item_name, item_qty = "Знак участника экспедиции", 1
    elif tier == 25:
      item_name, item_qty = "Свиток покровительства", 1
    elif tier == 30:
      item_name, item_qty = "Печать летописца сезона", 1

    rewards.append(
        {
            "tier": tier,
            "xp": req_xp,
            "title": f"Ступень {tier}",
            "tokens": tokens,
            "lumens": lumens,
            "role_id": 0,
            "item_name": item_name,
            "item_qty": item_qty,
        }
    )
  return rewards


SEASON_PASS_REWARDS = _build_season_rewards()

TOKEN_SHOP_ITEMS = [
    {
        "id": "slot_boost",
        "name": "Стартовый буст нового слота",
        "price": 2,
        "category": "Дешёвая категория (1-2 жетона)",
        "short_desc": (
            "250 люменов, связи в городе и припасы в «Очаге» для свободного слота"
        ),
        "panel_desc": (
            "Начальные люмены и базовые припасы для нового персонажа. При покупке"
            " вы выбираете свободный слот, а когда там появится персонаж,"
            " припасы будут выданы автоматически. В припасы входит:\n1."
            " **250 люменов**.\n2. **Начальные связи** в Центральном городе с"
            " торговцами и правительством.\n3. **Случайный стартовый набор"
            " припасов**, который можно получить в таверне «Очаг»"
            f" (<#{TAVERN_THREAD_ID}>)."
        ),
        "mode": "slot_boost",
    },
    {
        "id": "rare_consumable",
        "name": "Редкий расходник глубин",
        "price": 2,
        "category": "Дешёвая категория (1-2 жетона)",
        "short_desc": (
            "Редкий припас/реагент под запрос игрока на рассмотрение ГМа"
        ),
        "panel_desc": (
            "Полезный припас, реагент или расходник для вылазок и сцен, который"
            " трудно найти в обычном поиске. Игрок может сам запросить"
            " конкретный предмет, а ГМ - рассмотреть его заявку."
        ),
        "mode": "gm_request",
    },
    {
        "id": "plot_clue",
        "name": "Сюжетная зацепка / слух",
        "price": 1,
        "category": "Дешёвая категория (1-2 жетона)",
        "short_desc": "Наводка, слух или деталь от ГМа по локации или фракции",
        "panel_desc": (
            "Небольшая наводка, слух или деталь от ГМа по локации или фракции"
            " для развития отыгрыша без необходимости самостоятельной добычи"
            " информации."
        ),
        "mode": "gm_request",
    },
    {
        "id": "remove_hardcore_plus",
        "name": "Снятие роли «Хардкор+»",
        "price": 4,
        "category": "Средняя категория (3-5 жетонов)",
        "short_desc": (
            "Снятие штрафной роли за исправление в РП и активность"
        ),
        "panel_desc": (
            "Снятие штрафной роли за исправление в РП и активность. Роль"
            " снимается сразу при покупке, если она есть на вашем профиле."
        ),
        "mode": "remove_hardcore_plus",
    },
    {
        "id": "rare_artifact",
        "name": "Редкий артефакт / особый предмет",
        "price": 5,
        "category": "Средняя категория (3-5 жетонов)",
        "short_desc": (
            "Редкий предмет с историей или свойством на усмотрение ГМов"
        ),
        "panel_desc": (
            "Редкий предмет с историей или свойством в инвентарь выбранного"
            " слота. Предмет придумывается и выдаётся на усмотрение ГМов."
        ),
        "mode": "slot_gm_request",
    },
    {
        "id": "rare_encounter",
        "name": "Редкая встреча / закрытый контакт",
        "price": 5,
        "category": "Средняя категория (3-5 жетонов)",
        "short_desc": (
            "Премиальная сюжетная ветка/встреча под развитие персонажа с ГМом"
        ),
        "panel_desc": (
            "Разовая сюжетная возможность по согласованию с ГМом (необычный"
            " собеседник, редкий источник сведений или доступ к закрытому"
            " месту). В каком-то роде «премиальная» сюжетная ветка, созданная"
            " специально под вашего персонажа с целью его развития и раскрытия."
        ),
        "mode": "slot_gm_request",
    },
    {
        "id": "personal_trophy",
        "name": "Личный трофей / именная гравировка",
        "price": 3,
        "category": "Средняя категория (3-5 жетонов)",
        "short_desc": (
            "Особый статус или свойство на предмет персонажа на усмотрение ГМов"
        ),
        "panel_desc": (
            "Особый статус или свойство, которое вешается на любой предмет в"
            " инвентаре любого из ваших персонажей. Статус или свойство"
            " придумывается и выдаётся на усмотрение ГМов."
        ),
        "mode": "slot_gm_request",
    },
    {
        "id": "revive_character",
        "name": "Воскрешение погибшего персонажа",
        "price": 8,
        "category": "Высокая категория (7-9 жетонов)",
        "short_desc": (
            "Редкий шанс вернуть погибшего героя с обоснованием для ГМа и"
            " последующим обсуждением"
        ),
        "panel_desc": (
            "Редчайший шанс вернуть погибшего героя в строй с обязательным"
            " сюжетным обоснованием, последствиями и одобрением ГМов. При"
            " покупке нужно указать обоснование целесообразности воскрешения"
            " для ГМа, а сам процесс обсуждается лично после покупки."
        ),
        "mode": "revive_request",
    },
    {
        "id": "unique_artifact",
        "name": "Уникальный артефакт глубин",
        "price": 9,
        "category": "Высокая категория (7-9 жетонов)",
        "short_desc": (
            "Штучный предмет исключительной ценности в рамках правил баланса"
        ),
        "panel_desc": (
            "Штучный предмет исключительной ценности с собственной историей и"
            " эффектом в рамках правил баланса."
        ),
        "mode": "slot_gm_request",
    },
]

LEVEL_REWARDS = {
    5: {
        "add": [1543110412122329115],
        "remove": [],
    },
    10: {
        "add": [1543110412122329114],
        "remove": [1543110412122329115],
    },
    15: {
        "add": [
            1543110412386574432,
            1543110412122329113,
        ],
        "remove": [1543110412122329114],
    },
    20: {
        "add": [1543110412122329112],
        "remove": [1543110412122329113],
    },
    25: {
        "add": [1543110412122329111],
        "remove": [1543110412122329112],
    },
    30: {
        "add": [
            1543110412625518676,
            1543110412122329110,
        ],
        "remove": [
            1543110412386574432,
            1543110412122329111,
        ],
    },
    35: {
        "add": [1543110412122329109],
        "remove": [1543110412122329110],
    },
    40: {
        "add": [1543110412122329108],
        "remove": [1543110412122329109],
    },
    45: {
        "add": [1543110412042764408],
        "remove": [1543110412122329108],
    },
    50: {
        "add": [
            1543110412625518677,
            1543110412042764407,
        ],
        "remove": [
            1543110412625518676,
            1543110412042764408,
        ],
    },
    80: {
        "add": [1543110412738756633],
        "remove": [1543110412625518677],
    },
}

ALL_LEVEL_ROLE_IDS = set()
for _cfg in LEVEL_REWARDS.values():
  ALL_LEVEL_ROLE_IDS.update(_cfg["add"])
  ALL_LEVEL_ROLE_IDS.update(_cfg["remove"])

AUTOROLES_DATA = [
    (
        1543110412386574428,
        "🩸‖ Хардкор",
        "🩸",
        "Разрешение на убийство персонажей без согласия",
        "Разрешает убийство ваших персонажей без вашего согласия (по правилам хардкора).",
    ),
    (
        1543110412197957652,
        "📞‖ Гартик",
        "📞",
        "Для тех, кто не против поиграть в Gartic Phone",
        "Для тех, кто не против поиграть в **Gartic Phone**.",
    ),
    (
        1543110412197957651,
        "📦‖ Джекbox",
        "📦",
        "Для тех, кто не против поиграть в Jackbox Party Pack",
        "Для тех, кто не против поиграть в **Jackbox Party Pack**.",
    ),
    (
        1543110412197957650,
        "💬‖ Поиск сорола",
        "💬",
        "Отметки в канале для поиска сорола",
        "Для тех, кто хочет, чтобы его могли отмечать в канале для поиска сорола.",
    ),
    (
        1543110412197957649,
        "💡‖ Предложения",
        "💡",
        "Следить за предложениями о нововведениях",
        "Для тех, кто хочет следить за предложениями о нововведениях на сервере.",
    ),
    (
        1543110412197957647,
        "🛢‖ Токсик",
        "🛢",
        "Для доступа к токс-чату",
        "Для доступа к токс-чату.",
    ),
    (
        1543110412042764402,
        "🔞‖ Сексозависимый",
        "🔞",
        "Для доступа к ЕРП-чату",
        "Для доступа к ЕРП-чату.",
    ),
    (
        1543110412197957646,
        "🪑‖ На чиле",
        "🪑",
        "Чисто косметическая роль",
        "Чисто косметическая роль.",
    ),
    (
        1543110412197957644,
        "👄‖ Педик",
        "👄",
        "Чисто косметическая роль",
        "Чисто косметическая роль.",
    ),
    (
        1543110412197957643,
        "🤕‖ Опущенный",
        "🤕",
        "Чисто косметическая роль",
        "Чисто косметическая роль.",
    ),
]