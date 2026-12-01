import os
from typing import Optional
import aiosqlite
import discord

from config import (
    ALL_LEVEL_ROLE_IDS,
    BASE_RP_XP,
    BONUS_XP_PER_STEP,
    BONUS_XP_STEP_CHARS,
    CURATOR_ROLE_ID,
    DB_NAME,
    GM_ROLE_ID,
    LEVEL_REWARDS,
    LOG_CHANNEL_ID,
    MIN_RP_POST_CHARS,
    OWNER_ID,
    RULES_CHANNEL_ID,
)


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


async def grant_xp_to_member(
    member: discord.Member,
    xp_delta: int,
    channel: Optional[discord.abc.Messageable] = None,
    post_chars: int = 0,
    is_rp_post: bool = False,
):
  async with aiosqlite.connect(DB_NAME) as db:
    await db.execute("BEGIN IMMEDIATE")
    async with db.execute(
        "SELECT xp, level, total_posts, total_chars FROM user_levels WHERE user_id = ?",
        (member.id,),
    ) as cur:
      row = await cur.fetchone()

    old_xp = row[0] if row else 0
    old_level = row[1] if row else 0
    old_posts = row[2] if row else 0
    old_chars = row[3] if row else 0

    new_xp = max(0, old_xp + xp_delta)
    new_level, _, _ = calculate_level_from_xp(new_xp)
    new_posts = old_posts + (1 if is_rp_post else 0)
    new_chars = old_chars + (post_chars if is_rp_post else 0)

    await db.execute(
        """INSERT INTO user_levels (user_id, xp, level, total_posts, total_chars)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET
               xp = excluded.xp,
               level = excluded.level,
               total_posts = excluded.total_posts,
               total_chars = excluded.total_chars""",
        (member.id, new_xp, new_level, new_posts, new_chars),
    )
    await db.commit()

  added_roles, _ = await sync_level_roles(member, new_level)

  if new_level > old_level and channel is not None:
    try:
      if added_roles:
        roles_str = ", ".join(r.mention for r in added_roles)
        embed = discord.Embed(
            title="🌟 Новый ранг и уровень в проекте «На глубине»!",
            description=(
                f"Поздравляем, {member.mention}! Вы достигли **{new_level}-го уровня** "
                f"активного отыгрыша и получили новую роль: {roles_str}!"
            ),
            color=discord.Color.gold(),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="На глубине ⋅ Система уровней")
        await channel.send(content=member.mention, embed=embed)
      else:
        await channel.send(
            f"✨ {member.mention}, вы повысили свой уровень до **{new_level}**! "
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
                board_message_id INTEGER DEFAULT 0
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
                notes TEXT DEFAULT 'Отсутствуют',
                PRIMARY KEY (user_id, slot)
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
                total_chars INTEGER DEFAULT 0
            )
        """)
    await db.execute(
        "INSERT OR IGNORE INTO stats (id, total_tickets) VALUES (1, 0)"
    )
    await db.commit()


async def get_stats():
  async with aiosqlite.connect(DB_NAME) as db:
    async with db.execute(
        "SELECT total_tickets, panel_channel_id, panel_message_id,"
        " board_channel_id, board_message_id FROM stats WHERE id = 1"
    ) as cur:
      stat_row = await cur.fetchone()
    async with db.execute("SELECT COUNT(*) FROM tickets") as cur:
      pending_count = (await cur.fetchone())[0]

  total_count = stat_row[0] if stat_row else 0
  channel_id = stat_row[1] if stat_row else 0
  message_id = stat_row[2] if stat_row else 0
  b_channel_id = stat_row[3] if stat_row else 0
  b_message_id = stat_row[4] if stat_row else 0
  return (
      total_count,
      pending_count,
      channel_id,
      message_id,
      b_channel_id,
      b_message_id,
  )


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
      " количества активных персонажей – 3.\n> Если возникают вопросы или"
      f" проблемы — {owner_mention}.\n\n**Правила:** 📜\n• Запрещено"
      " оффтопить\n\n📈 **Статистика**\n\n🎫 **Тикеты за всё время:**"
      f" `{total}`\n🎫 **Тикетов в ожидании:** `{pending}`"
  )
  return discord.Embed(
      title="📋 Создание персонажа", description=desc, color=0x2B2D31
  )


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
      rewards.append(f"`{rew_lum}` люменов")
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
        "SELECT slot, name, age, race, lumens, notes FROM characters WHERE"
        " user_id = ? AND slot = ?",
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
  embed.add_field(name="✨ Баланс", value=f"`{char[4]}` люменов", inline=True)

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

  embed.add_field(name="📝 Заметки / Особенности", value=char[5], inline=False)
  embed.set_footer(text=f"Слот: {char[0]} из 3")
  return embed