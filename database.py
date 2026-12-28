from datetime import datetime, timezone
import os
from typing import Optional
import aiosqlite
import discord

from config import (
    ADMIN_CHAT_ID,
    ALL_LEVEL_ROLE_IDS,
    BASE_RP_XP,
    BONUS_XP_PER_STEP,
    BONUS_XP_STEP_CHARS,
    CURATOR_ROLE_ID,
    DB_NAME,
    GM_ROLE_ID,
    LEVEL_REWARDS,
    LEVEL_TOKEN_MILESTONE,
    LEVEL_TOKENS_PER_MILESTONE,
    LOG_CHANNEL_ID,
    LUMENS_EMOJI,
    MIN_RP_POST_CHARS,
    OWNER_ID,
    RULES_CHANNEL_ID,
    SEASON_MONTHS,
    SEASON_PASS_REWARDS,
    SHARDS_EMOJI,
    TAVERN_THREAD_ID,
    TOKEN_SHOP_ITEMS,
)


def get_current_season_id(now: Optional[datetime] = None) -> str:
  """Возвращает идентификатор текущего 3-месячного сезона, например '2026-Q4'."""
  dt = now or datetime.now(timezone.utc)
  quarter = ((dt.month - 1) // SEASON_MONTHS) + 1
  return f"{dt.year}-Q{quarter}"


def get_season_end_utc(now: Optional[datetime] = None) -> datetime:
  """Возвращает дату окончания текущего 3-месячного сезона в UTC."""
  dt = now or datetime.now(timezone.utc)
  quarter = ((dt.month - 1) // SEASON_MONTHS) + 1
  end_month = quarter * SEASON_MONTHS
  if end_month == 12:
    return datetime(dt.year + 1, 1, 1, tzinfo=timezone.utc)
  return datetime(dt.year, end_month + 1, 1, tzinfo=timezone.utc)


def format_lumens(amount: int) -> str:
  return f"{LUMENS_EMOJI} `{amount}` люменов"


def format_shards(amount: int) -> str:
  return f"{SHARDS_EMOJI} `{amount}` осколков"


def calculate_milestone_tokens(
    old_max_rewarded: int, new_level: int
) -> tuple[int, int]:
  """Возвращает (сколько_жетонов_начислить, новый_max_rewarded_level)."""
  if LEVEL_TOKEN_MILESTONE <= 0 or LEVEL_TOKENS_PER_MILESTONE <= 0:
    return 0, max(old_max_rewarded, new_level)

  effective_level = max(old_max_rewarded, new_level)
  old_milestones = max(0, old_max_rewarded) // LEVEL_TOKEN_MILESTONE
  new_milestones = max(0, effective_level) // LEVEL_TOKEN_MILESTONE
  gained_milestones = max(0, new_milestones - old_milestones)
  return gained_milestones * LEVEL_TOKENS_PER_MILESTONE, effective_level


def build_image_attachment(
    path: str, filename: str
) -> Optional[discord.File]:
  if not path:
    return None
  candidates = [path]
  base, ext = os.path.splitext(path)
  if ext.lower() == ".png":
    candidates.append(f"{base}.jpg")
  elif ext.lower() in (".jpg", ".jpeg"):
    candidates.append(f"{base}.png")

  for candidate in candidates:
    if os.path.exists(candidate):
      return discord.File(candidate, filename=filename)

  print(f"[WARN] Файл изображения не найден: {path}")
  return None


def is_admin_member(member: discord.abc.User) -> bool:
  if not isinstance(member, discord.Member):
    return False
  return (
      member.id == OWNER_ID
      or member.guild_permissions.administrator
      or member.guild_permissions.manage_guild
  )


def is_gm_or_staff_member(member: discord.abc.User) -> bool:
  if not isinstance(member, discord.Member):
    return False
  if is_admin_member(member):
    return True
  role_ids = {r.id for r in member.roles}
  staff_roles = {rid for rid in (CURATOR_ROLE_ID, GM_ROLE_ID) if rid}
  return bool(role_ids & staff_roles)


async def ensure_admin(interaction: discord.Interaction) -> bool:
  if is_admin_member(interaction.user):
    return True
  msg = "❌ Эта команда доступна только администрации сервера."
  if interaction.response.is_done():
    await interaction.followup.send(msg, ephemeral=True)
  else:
    await interaction.response.send_message(msg, ephemeral=True)
  return False


async def ensure_gm_or_staff(interaction: discord.Interaction) -> bool:
  if is_gm_or_staff_member(interaction.user):
    return True
  msg = "❌ Эта команда доступна только ГМам, кураторам и администрации."
  if interaction.response.is_done():
    await interaction.followup.send(msg, ephemeral=True)
  else:
    await interaction.response.send_message(msg, ephemeral=True)
  return False


def xp_for_next_level(level: int) -> int:
  return 10 * level + 130


def total_xp_for_level(target_level: int) -> int:
  total = 0
  for lvl in range(max(0, target_level)):
    total += xp_for_next_level(lvl)
  return total


def calculate_level_from_xp(total_xp: int) -> tuple[int, int, int]:
  level = 0
  remaining_xp = max(0, total_xp)
  while True:
    needed = xp_for_next_level(level)
    if remaining_xp >= needed:
      remaining_xp -= needed
      level += 1
    else:
      return level, remaining_xp, needed


def calculate_post_xp(char_count: int) -> int:
  if char_count < MIN_RP_POST_CHARS:
    return 0
  extra_blocks = (char_count - MIN_RP_POST_CHARS) // BONUS_XP_STEP_CHARS
  return BASE_RP_XP + extra_blocks * BONUS_XP_PER_STEP


def build_progress_bar(current: int, total: int, length: int = 12) -> str:
  if total <= 0:
    return "█" * length
  filled = min(length, int((current / total) * length))
  return "█" * filled + "░" * (length - filled)


async def sync_level_roles(
    member: discord.Member, new_level: int
) -> tuple[list[discord.Role], list[discord.Role]]:
  expected_ids = set()
  for lvl in sorted(LEVEL_REWARDS.keys()):
    if lvl <= new_level:
      expected_ids.update(LEVEL_REWARDS[lvl]["add"])
      expected_ids.difference_update(LEVEL_REWARDS[lvl]["remove"])

  guild = member.guild
  added_roles = []
  removed_roles = []

  to_add = [
      r
      for rid in expected_ids
      if (r := guild.get_role(rid)) and r not in member.roles
  ]
  to_remove = [
      r
      for rid in (ALL_LEVEL_ROLE_IDS - expected_ids)
      if (r := guild.get_role(rid)) and r in member.roles
  ]

  if to_add:
    try:
      await member.add_roles(
          *to_add, reason=f"Достигнут {new_level} уровень РП"
      )
      added_roles = to_add
    except discord.Forbidden:
      pass

  if to_remove:
    try:
      await member.remove_roles(
          *to_remove, reason=f"Обновление уровневых ролей ({new_level} уровень)"
      )
      removed_roles = to_remove
    except discord.Forbidden:
      pass

  return added_roles, removed_roles


async def ensure_current_season(db: aiosqlite.Connection) -> str:
  """Проверяет активный сезон и при смене квартала сбрасывает сезонный прогресс."""
  current_season = get_current_season_id()
  async with db.execute(
      "SELECT active_season_id FROM season_state WHERE id = 1"
  ) as cur:
    row = await cur.fetchone()

  active_season = row[0] if row else current_season
  if active_season != current_season:
    await db.execute("DELETE FROM season_claims")
    await db.execute(
        "UPDATE user_levels SET season_xp = 0, season_id = ?",
        (current_season,),
    )
    await db.execute(
        "UPDATE season_state SET active_season_id = ? WHERE id = 1",
        (current_season,),
    )
  return current_season


async def sync_season_if_needed() -> tuple[str, bool]:
  """Публичная проверка смены сезона (возвращает (season_id, произошёл_ли_сброс))."""
  current_season = get_current_season_id()
  reset_happened = False
  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("BEGIN IMMEDIATE")
    async with db.execute(
        "SELECT active_season_id FROM season_state WHERE id = 1"
    ) as cur:
      row = await cur.fetchone()
    active_season = row[0] if row else current_season
    if active_season != current_season:
      await ensure_current_season(db)
      reset_happened = True
    await db.commit()
  return current_season, reset_happened


async def get_season_progress(user_id: int) -> tuple[str, int, set[int]]:
  """Возвращает (season_id, season_xp, claimed_tiers)."""
  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("BEGIN IMMEDIATE")
    season_id = await ensure_current_season(db)
    async with db.execute(
        "SELECT season_xp, season_id FROM user_levels WHERE user_id = ?",
        (user_id,),
    ) as cur:
      row = await cur.fetchone()

    season_xp = row[0] if (row and row[1] == season_id) else 0
    if row and row[1] != season_id:
      season_xp = 0
      await db.execute(
          "UPDATE user_levels SET season_xp = 0, season_id = ? WHERE user_id = ?",
          (season_id, user_id),
      )

    async with db.execute(
        "SELECT tier FROM season_claims WHERE user_id = ? AND season_id = ?",
        (user_id, season_id),
    ) as cur:
      claimed = {r[0] for r in await cur.fetchall()}
    await db.commit()
  return season_id, season_xp, claimed


async def claim_season_reward(
    member: discord.Member, tier: int, slot: int = 1
) -> tuple[bool, str]:
  """Выдаёт награду указанной ступени сезонного пропуска."""
  reward = next(
      (item for item in SEASON_PASS_REWARDS if item["tier"] == tier), None
  )
  if not reward:
    return False, "❌ Такой ступени сезонного пропуска не существует."

  shards_amount = reward.get("shards", 0)
  lumens_amount = reward.get("lumens", 0)

  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("BEGIN IMMEDIATE")
    season_id = await ensure_current_season(db)

    async with db.execute(
        "SELECT season_xp, season_id, tokens FROM user_levels WHERE user_id = ?",
        (member.id,),
    ) as cur:
      lvl_row = await cur.fetchone()

    season_xp = lvl_row[0] if (lvl_row and lvl_row[1] == season_id) else 0
    cur_tokens = lvl_row[2] if lvl_row else 0

    if season_xp < reward["xp"]:
      await db.rollback()
      return (
          False,
          f"❌ Недостаточно сезонного опыта: нужно `{reward['xp']}` XP, у вас"
          f" `{season_xp}` XP.",
      )

    async with db.execute(
        "SELECT 1 FROM season_claims WHERE user_id = ? AND season_id = ?"
        " AND tier = ?",
        (member.id, season_id, tier),
    ) as cur:
      if await cur.fetchone():
        await db.rollback()
        return False, "❌ Награда этой ступени уже получена в текущем сезоне."

    need_char = shards_amount > 0 or lumens_amount > 0 or bool(reward["item_name"])
    char_name = None
    if need_char:
      async with db.execute(
          "SELECT name, lumens, shards FROM characters WHERE user_id = ? AND"
          " slot = ?",
          (member.id, slot),
      ) as cur:
        char_row = await cur.fetchone()
      if not char_row:
        await db.rollback()
        return (
            False,
            f"❌ Для получения осколков/предмета нужен персонаж в слоте {slot}."
            " Укажите другой слот в `/pass_claim`.",
        )
      char_name = char_row[0]
      if shards_amount > 0:
        await db.execute(
            "UPDATE characters SET shards = shards + ? WHERE user_id = ?"
            " AND slot = ?",
            (shards_amount, member.id, slot),
        )
      if lumens_amount > 0:
        await db.execute(
            "UPDATE characters SET lumens = lumens + ? WHERE user_id = ?"
            " AND slot = ?",
            (lumens_amount, member.id, slot),
        )
      if reward["item_name"]:
        qty = max(1, reward.get("item_qty", 1))
        async with db.execute(
            "SELECT id FROM inventory WHERE user_id = ? AND slot = ?"
            " AND item_name = ?",
            (member.id, slot, reward["item_name"]),
        ) as cur:
          inv_row = await cur.fetchone()
        if inv_row:
          await db.execute(
              "UPDATE inventory SET quantity = quantity + ? WHERE id = ?",
              (qty, inv_row[0]),
          )
        else:
          await db.execute(
              "INSERT INTO inventory (user_id, slot, item_name, quantity,"
              " description) VALUES (?, ?, ?, ?, ?)",
              (
                  member.id,
                  slot,
                  reward["item_name"],
                  qty,
                  f"Награда сезонного пропуска ({season_id})",
              ),
          )

    if reward["tokens"] > 0:
      new_tokens = cur_tokens + reward["tokens"]
      await db.execute(
          """INSERT INTO user_levels (user_id, tokens, season_xp, season_id)
             VALUES (?, ?, ?, ?)
             ON CONFLICT(user_id) DO UPDATE SET
                 tokens = user_levels.tokens + ?,
                 season_xp = ?,
                 season_id = ?""",
          (
              member.id,
              new_tokens,
              season_xp,
              season_id,
              reward["tokens"],
              season_xp,
              season_id,
          ),
      )

    await db.execute(
        "INSERT INTO season_claims (user_id, season_id, tier, claimed_at)"
        " VALUES (?, ?, ?, ?)",
        (
            member.id,
            season_id,
            tier,
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        ),
    )
    await db.commit()

  if reward.get("role_id") and member.guild:
    role = member.guild.get_role(reward["role_id"])
    if role and role not in member.roles:
      try:
        await member.add_roles(
            role, reason=f"Сезонный пропуск {season_id}, ступень {tier}"
        )
      except discord.Forbidden:
        pass

  parts = [f"**{reward['title']}** (ступень {tier})"]
  if reward["tokens"] > 0:
    parts.append(f"+{reward['tokens']} жетонов")
  if shards_amount > 0:
    parts.append(f"{format_shards(shards_amount)} -> {char_name} (слот {slot})")
  if lumens_amount > 0:
    parts.append(f"{format_lumens(lumens_amount)} -> {char_name} (слот {slot})")
  if reward["item_name"]:
    parts.append(
        f"{reward['item_name']} x{max(1, reward.get('item_qty', 1))} ->"
        f" {char_name} (слот {slot})"
    )

  if member.guild:
    await send_log(
        guild=member.guild,
        title="🎟️ Получена награда сезонного пропуска",
        description=(
            f"**Игрок:** {member.mention}\n"
            f"**Сезон:** `{season_id}`\n"
            f"**Награда:** {', '.join(parts)}"
        ),
        color=discord.Color.gold(),
    )
  return True, f"✅ Выдана награда: {', '.join(parts)}."


async def grant_xp_to_member(
    member: discord.Member,
    xp_delta: int,
    channel: Optional[discord.abc.Messageable] = None,
    post_chars: int = 0,
    is_rp_post: bool = False,
):
  earned_tokens = 0

  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("BEGIN IMMEDIATE")
    season_id = await ensure_current_season(db)

    async with db.execute(
        "SELECT xp, level, total_posts, total_chars, tokens, max_rewarded_level,"
        " season_xp, season_id FROM user_levels WHERE user_id = ?",
        (member.id,),
    ) as cur:
      row = await cur.fetchone()

    old_xp = row[0] if row else 0
    old_level = row[1] if row else 0
    old_posts = row[2] if row else 0
    old_chars = row[3] if row else 0
    old_tokens = row[4] if row else 0
    old_max_rewarded = row[5] if row else 0
    old_season_xp = row[6] if (row and row[7] == season_id) else 0

    new_xp = max(0, old_xp + xp_delta)
    new_level, _, _ = calculate_level_from_xp(new_xp)
    new_posts = old_posts + (1 if is_rp_post else 0)
    new_chars = old_chars + (post_chars if is_rp_post else 0)
    new_season_xp = max(0, old_season_xp + xp_delta)

    earned_tokens, new_max_rewarded = calculate_milestone_tokens(
        old_max_rewarded, new_level
    )
    new_tokens = old_tokens + earned_tokens

    await db.execute(
        """INSERT INTO user_levels (
               user_id, xp, level, total_posts, total_chars, tokens,
               max_rewarded_level, season_xp, season_id
           )
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET
               xp = excluded.xp,
               level = excluded.level,
               total_posts = excluded.total_posts,
               total_chars = excluded.total_chars,
               tokens = excluded.tokens,
               max_rewarded_level = excluded.max_rewarded_level,
               season_xp = excluded.season_xp,
               season_id = excluded.season_id""",
        (
            member.id,
            new_xp,
            new_level,
            new_posts,
            new_chars,
            new_tokens,
            new_max_rewarded,
            new_season_xp,
            season_id,
        ),
    )
    await db.commit()

  added_roles, _ = await sync_level_roles(member, new_level)

  if earned_tokens > 0 and member.guild:
    await send_log(
        guild=member.guild,
        title="🎟️ Начислены жетоны уровня",
        description=(
            f"**Игрок:** {member.mention} (`{member.id}`)\n"
            f"**Достигнутый уровень:** `{new_level}`\n"
            f"**Начислено жетонов:** `+{earned_tokens}` (Новый баланс: `{new_tokens}`)"
        ),
        color=discord.Color.gold(),
    )

  if new_level > old_level and channel is not None:
    try:
      token_note = (
          f"\n🎟️ За достижение ступени уровня вам начислено **+{earned_tokens} жетона уровня**!"
          if earned_tokens > 0
          else ""
      )
      if added_roles:
        roles_str = ", ".join(r.mention for r in added_roles)
        embed = discord.Embed(
            title="🌟 Новый ранг и уровень в проекте «На глубине»!",
            description=(
                f"Поздравляем, {member.mention}! Вы достигли **{new_level}-го уровня** "
                f"активного отыгрыша и получили новую роль: {roles_str}!{token_note}"
            ),
            color=discord.Color.gold(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="На глубине ⋅ Система уровней")
        await channel.send(content=member.mention, embed=embed)
      else:
        await channel.send(
            f"✨ {member.mention}, вы повысили свой уровень до **{new_level}**!{token_note} "
            f"*(Проверить прогресс: `/rank`)*",
            delete_after=15,
        )
    except (discord.Forbidden, discord.HTTPException):
      pass


async def send_log(
    guild: discord.Guild,
    title: str,
    description: str,
    color: discord.Color = discord.Color.blue(),
):
  if LOG_CHANNEL_ID == 0 or not guild:
    return
  log_channel = guild.get_channel(LOG_CHANNEL_ID)
  if log_channel:
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    try:
      await log_channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
      pass


async def send_admin_notification(
    guild: discord.Guild,
    title: str,
    description: str,
    color: discord.Color = discord.Color.gold(),
    ping_gm: bool = True,
):
  if ADMIN_CHAT_ID == 0 or not guild:
    return
  admin_channel = guild.get_channel(ADMIN_CHAT_ID)
  if admin_channel:
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=discord.utils.utcnow(),
    )
    ping_content = (
        f"<@&{GM_ROLE_ID}>" if (ping_gm and GM_ROLE_ID != 0) else None
    )
    try:
      await admin_channel.send(
          content=ping_content,
          embed=embed,
          allowed_mentions=discord.AllowedMentions(roles=True),
      )
    except (discord.Forbidden, discord.HTTPException):
      pass


async def _ensure_column(
    db: aiosqlite.Connection, table: str, column: str, definition: str
):
  async with db.execute(f"PRAGMA table_info({table})") as cur:
    cols = {row[1] for row in await cur.fetchall()}
  if column not in cols:
    await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


async def init_db():
  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                channel_id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS stats (
                id INTEGER PRIMARY KEY,
                total_tickets INTEGER DEFAULT 0,
                panel_channel_id INTEGER DEFAULT 0,
                panel_message_id INTEGER DEFAULT 0,
                board_channel_id INTEGER DEFAULT 0,
                board_message_id INTEGER DEFAULT 0,
                bm_channel_id INTEGER DEFAULT 0,
                bm_message_id INTEGER DEFAULT 0
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS season_state (
                id INTEGER PRIMARY KEY,
                active_season_id TEXT NOT NULL
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS season_claims (
                user_id INTEGER NOT NULL,
                season_id TEXT NOT NULL,
                tier INTEGER NOT NULL,
                claimed_at TEXT NOT NULL,
                PRIMARY KEY (user_id, season_id, tier)
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS characters (
                user_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                name TEXT NOT NULL,
                age TEXT NOT NULL,
                race TEXT NOT NULL,
                lumens INTEGER DEFAULT 0,
                shards INTEGER DEFAULT 0,
                notes TEXT DEFAULT 'Отсутствуют',
                PRIMARY KEY (user_id, slot)
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS black_market_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price_shards INTEGER NOT NULL,
                quantity INTEGER DEFAULT 1,
                stock INTEGER DEFAULT -1,
                active INTEGER DEFAULT 1
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                item_name TEXT NOT NULL,
                quantity INTEGER DEFAULT 1,
                description TEXT DEFAULT ''
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS achievements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                awarded_at TEXT DEFAULT ''
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS quests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                reward_lumens INTEGER DEFAULT 0,
                reward_item TEXT DEFAULT '',
                status TEXT DEFAULT 'open',
                user_id INTEGER DEFAULT 0,
                slot INTEGER DEFAULT 0
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS user_levels (
                user_id INTEGER PRIMARY KEY,
                xp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 0,
                total_posts INTEGER DEFAULT 0,
                total_chars INTEGER DEFAULT 0,
                tokens INTEGER DEFAULT 0,
                max_rewarded_level INTEGER DEFAULT 0,
                season_xp INTEGER DEFAULT 0,
                season_id TEXT DEFAULT ''
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS pending_slot_boosts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                lumens INTEGER DEFAULT 250,
                created_at TEXT DEFAULT ''
            )
        """)
    await _ensure_column(db, "characters", "shards", "INTEGER DEFAULT 0")
    await _ensure_column(db, "stats", "bm_channel_id", "INTEGER DEFAULT 0")
    await _ensure_column(db, "stats", "bm_message_id", "INTEGER DEFAULT 0")
    await _ensure_column(db, "user_levels", "tokens", "INTEGER DEFAULT 0")
    await _ensure_column(
        db, "user_levels", "max_rewarded_level", "INTEGER DEFAULT 0"
    )
    await _ensure_column(db, "user_levels", "season_xp", "INTEGER DEFAULT 0")
    await _ensure_column(db, "user_levels", "season_id", "TEXT DEFAULT ''")
    await db.execute(
        "INSERT OR IGNORE INTO stats (id, total_tickets) VALUES (1, 0)"
    )
    await db.execute(
        "INSERT OR IGNORE INTO season_state (id, active_season_id) VALUES (1, ?)",
        (get_current_season_id(),),
    )
    await ensure_current_season(db)
    await db.commit()


async def get_stats():
  async with aiosqlite.connect(DB_NAME) as db:
    async with db.execute(
        "SELECT total_tickets, panel_channel_id, panel_message_id,"
        " board_channel_id, board_message_id, bm_channel_id, bm_message_id"
        " FROM stats WHERE id = 1"
    ) as cur:
      stat_row = await cur.fetchone()
    async with db.execute("SELECT COUNT(*) FROM tickets") as cur:
      pending_count = (await cur.fetchone())[0]

  total_count = stat_row[0] if stat_row else 0
  channel_id = stat_row[1] if stat_row else 0
  message_id = stat_row[2] if stat_row else 0
  b_channel_id = stat_row[3] if stat_row else 0
  b_message_id = stat_row[4] if stat_row else 0
  bm_channel_id = stat_row[5] if stat_row and len(stat_row) > 5 else 0
  bm_message_id = stat_row[6] if stat_row and len(stat_row) > 6 else 0
  return (
      total_count,
      pending_count,
      channel_id,
      message_id,
      b_channel_id,
      b_message_id,
      bm_channel_id,
      bm_message_id,
  )


async def build_black_market_embed() -> discord.Embed:
  async with aiosqlite.connect(DB_NAME) as db:
    async with db.execute(
        "SELECT id, name, description, price_shards, quantity, stock FROM"
        " black_market_items WHERE active = 1 ORDER BY id ASC"
    ) as cur:
      items = await cur.fetchall()

  embed = discord.Embed(
      title="🕶️ Лавка нижних уровней — Чёрный рынок",
      description=(
          f"Нелегальные и редкие товары. Оплата в **Осколках** ({SHARDS_EMOJI})"
          " — товар идёт в инвентарь выбранного слота."
      ),
      color=0x1E1F22,
  )
  if not items:
    embed.add_field(
        name="Ассортимент пуст",
        value="*Сейчас нет активных товаров (`/bm_add`).*",
        inline=False,
    )
    return embed

  for item_id, name, desc, price, qty, stock in items:
    stock_txt = "∞" if stock < 0 else str(stock)
    qty_txt = f" x{qty}" if qty > 1 else ""
    embed.add_field(
        name=f"[{item_id}] {name}{qty_txt} — {format_shards(price)}",
        value=f"• {desc}\n• **Остаток:** `{stock_txt}`",
        inline=False,
    )
  return embed


def create_panel_embed(total: int, pending: int) -> discord.Embed:
  rules_mention = (
      f"<#{RULES_CHANNEL_ID}>" if RULES_CHANNEL_ID != 0 else "#неизвестно"
  )
  owner_mention = f"<@{OWNER_ID}>" if OWNER_ID != 0 else "@*Yarilo*"

  desc = (
      f"> Перед созданием персонажа ознакомьтесь с — {rules_mention}\n> Чтобы"
      ' создать персонажа, нажмите на кнопку "Создать обращение"\n> Пока вами'
      " не будет написана хотя бы одна анкета, вы не будете допущены к РП.\n>"
      " Если вас просят переделать что-то в анкете или не принимают её, не"
      " нужно беситься, а просто спокойно слушайте указания.\n> Лимит"
      " количества активных персонажей - 3.\n> Если возникают вопросы или"
      f" проблемы — {owner_mention}.\n\n**Правила:** 📜\n• Запрещено"
      " оффтопить\n\n📈 **Статистика**\n\n🎫 **Тикеты за всё время:**"
      f" `{total}`\n🎫 **Тикетов в ожидании:** `{pending}`"
  )
  return discord.Embed(
      title="📋 Создание персонажа", description=desc, color=0x2B2D31
  )


def build_shop_embed() -> discord.Embed:
  embed = discord.Embed(
      title="🎟️ Магазин жетонов уровня",
      description=(
          "За каждые **5 уровней** (`5, 10, 15, 20...`) вы получаете **2 жетона уровня**, "
          "а также можете зарабатывать их на ивентах.\n"
          "• **Уровень и опыт при покупках не сбрасываются** - тратите только жетоны.\n"
          "• Ассортимент не конечный и может обновляться.\n"
          "• Нажмите кнопку **«Мой баланс»** ниже, чтобы посмотреть свои жетоны и бронь слотов."
      ),
      color=discord.Color.gold(),
  )

  grouped: dict[str, list[dict]] = {}
  for item in TOKEN_SHOP_ITEMS:
    grouped.setdefault(item["category"], []).append(item)

  for category_name, items in grouped.items():
    lines = []
    for item in items:
      lines.append(
          f"**{item['name']} — `{item['price']}` жетонов**\n{item['panel_desc']}"
      )
    val = "\n\n".join(lines)
    if len(val) > 1024:
      val = val[:1020] + "..."
    embed.add_field(name=f"🏷️ {category_name}", value=val, inline=False)

  embed.set_footer(
      text=f"На глубине ⋅ Таверна «Очаг» (ID ветки: {TAVERN_THREAD_ID})"
  )
  return embed


async def build_board_embed() -> discord.Embed:
  async with aiosqlite.connect(DB_NAME) as db:
    async with db.execute("""
            SELECT q.id, q.title, q.description, q.reward_lumens, q.reward_item, q.status, c.name, q.slot 
            FROM quests q 
            LEFT JOIN characters c ON q.user_id = c.user_id AND q.slot = c.slot 
            WHERE q.status != 'completed'
        """) as cur:
      quests = await cur.fetchall()

  embed = discord.Embed(
      title="📜 Доска квестов и контрактов",
      description=(
          "Здесь публикуются поручения и задания от жителей и гильдий.\nНажмите"
          " кнопку ниже, чтобы взять контракт одним из ваших персонажей.\n"
      ),
      color=discord.Color.dark_gold(),
  )

  if not quests:
    embed.description += (
        "\n*На данный момент доступных контрактов нет. Загляните позже!*"
    )
    return embed

  for q in quests:
    q_id, title, desc, rew_lum, rew_item, status, char_name, slot = q
    status_badge = (
        "🟢 Доступен"
        if status == "open"
        else f"🟡 На руках у: {char_name} (Слот {slot})"
    )
    rewards = []
    if rew_lum > 0:
      rewards.append(format_lumens(rew_lum))
    if rew_item:
      rewards.append(f"Предмет: `{rew_item}`")
    reward_str = ", ".join(rewards) if rewards else "Без награды"

    embed.add_field(
        name=f"[{q_id}] {title} — {status_badge}",
        value=f"• {desc}\n• **Награда:** {reward_str}",
        inline=False,
    )
  return embed


async def generate_character_embed(
    user_id: int, slot: int, target_user: discord.User
) -> Optional[discord.Embed]:
  async with aiosqlite.connect(DB_NAME) as db:
    async with db.execute(
        "SELECT slot, name, age, race, lumens, shards, notes FROM characters"
        " WHERE user_id = ? AND slot = ?",
        (user_id, slot),
    ) as cur:
      char = await cur.fetchone()

    if not char:
      return None

    async with db.execute(
        "SELECT id, title FROM quests WHERE user_id = ? AND slot = ? AND status"
        " = 'in_progress'",
        (user_id, slot),
    ) as cur:
      active_quests = await cur.fetchall()

    async with db.execute(
        "SELECT item_name, quantity, description FROM inventory WHERE user_id ="
        " ? AND slot = ?",
        (user_id, slot),
    ) as cur:
      items = await cur.fetchall()

    async with db.execute(
        "SELECT id, title, description, awarded_at FROM achievements WHERE"
        " user_id = ? AND slot = ? ORDER BY id ASC",
        (user_id, slot),
    ) as cur:
      achievements = await cur.fetchall()

  embed = discord.Embed(
      title=f"👤 Персонаж: {char[1]} (Слот {char[0]})",
      color=discord.Color.gold(),
  )
  embed.set_author(
      name=f"Игрок: {target_user.display_name}",
      icon_url=target_user.display_avatar.url,
  )
  embed.add_field(name="⏳ Возраст", value=char[2], inline=True)
  embed.add_field(name="🧬 Раса", value=char[3], inline=True)
  embed.add_field(
      name="✨ Баланс",
      value=f"{format_lumens(char[4])}\n{format_shards(char[5])}",
      inline=True,
  )

  if achievements:
    ach_lines = []
    for ach_id, ach_title, ach_desc, ach_date in achievements:
      date_part = f" `({ach_date})`" if ach_date else ""
      desc_part = f" — *{ach_desc}*" if ach_desc else ""
      ach_lines.append(
          f"• `[{ach_id}]` **{ach_title}**{date_part}{desc_part}"
      )
    ach_text = "\n".join(ach_lines)
    if len(ach_text) > 1024:
      ach_text = ach_text[:1020] + "..."
    embed.add_field(
        name=f"🏆 Достижения ({len(achievements)})",
        value=ach_text,
        inline=False,
    )
  else:
    embed.add_field(
        name="🏆 Достижения",
        value="*Достижений пока нет*",
        inline=False,
    )

  if active_quests:
    q_lines = [f"• **[{q[0]}] {q[1]}**" for q in active_quests]
    embed.add_field(
        name="🎯 Активные квесты", value="\n".join(q_lines), inline=False
    )
  else:
    embed.add_field(
        name="🎯 Активные квесты",
        value="*Нет активных заданий*",
        inline=False,
    )

  if items:
    inv_lines = []
    for it in items:
      desc_text = f" — *{it[2]}*" if it[2] else ""
      inv_lines.append(f"• **{it[0]}** x{it[1]}{desc_text}")
    embed.add_field(
        name="🎒 Инвентарь", value="\n".join(inv_lines), inline=False
    )
  else:
    embed.add_field(
        name="🎒 Инвентарь", value="*Инвентарь пуст*", inline=False
    )

  embed.add_field(name="📝 Заметки / Особенности", value=char[6], inline=False)
  embed.set_footer(text=f"Слот: {char[0]} из 3")
  return embed