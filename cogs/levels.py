from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import ALL_LEVEL_ROLE_IDS, DB_NAME
from database import (
    build_progress_bar,
    calculate_level_from_xp,
    ensure_gm_or_staff,
    grant_xp_to_member,
    send_log,
    sync_level_roles,
    total_xp_for_level,
)


class LevelsCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="rank",
      description="Посмотреть свой уровень, прогресс опыта и статистику РП-постов",
  )
  @app_commands.rename(member="игрок")
  @app_commands.describe(
      member="Участник, карточку уровня которого вы хотите посмотреть"
  )
  async def rank_command(
      self,
      interaction: discord.Interaction,
      member: Optional[discord.Member] = None,
  ):
    await interaction.response.defer()
    target = member or interaction.user

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT xp, level, total_posts, total_chars FROM user_levels WHERE user_id = ?",
          (target.id,),
      ) as cur:
        row = await cur.fetchone()

      total_xp = row[0] if row else 0
      total_posts = row[2] if row else 0
      total_chars = row[3] if row else 0

      async with db.execute(
          "SELECT COUNT(*) FROM user_levels WHERE xp > ?",
          (total_xp,),
      ) as cur:
        higher_count = (await cur.fetchone())[0]

    server_rank = higher_count + 1
    level, cur_level_xp, needed_xp = calculate_level_from_xp(total_xp)
    progress_bar = build_progress_bar(cur_level_xp, needed_xp, length=14)
    percent = int((cur_level_xp / needed_xp) * 100) if needed_xp > 0 else 100

    active_rank_roles = [
        r.mention
        for rid in ALL_LEVEL_ROLE_IDS
        if (r := interaction.guild.get_role(rid)) and r in target.roles
    ]
    roles_display = (
        ", ".join(active_rank_roles)
        if active_rank_roles
        else "*Пока не получены*"
    )

    embed = discord.Embed(
        title=f"📊 Карточка уровня — {target.display_name}",
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="🏅 Уровень", value=f"`{level}` LVL", inline=True)
    embed.add_field(
        name="🏆 Место в топе", value=f"`#{server_rank}`", inline=True
    )
    embed.add_field(name="✨ Всего опыта", value=f"`{total_xp}` XP", inline=True)
    embed.add_field(
        name=f"📈 Прогресс до {level + 1} уровня ({percent}%)",
        value=f"`[{progress_bar}]` **{cur_level_xp} / {needed_xp} XP**",
        inline=False,
    )
    embed.add_field(
        name="🎭 Активные уровневые роли", value=roles_display, inline=False
    )
    embed.add_field(
        name="✍️ Статистика РП-постов",
        value=(
            f"• Засчитанных постов: `{total_posts}`\n"
            f"• Написано символов в РП: `{total_chars:,}`".replace(",", " ")
        ),
        inline=False,
    )
    embed.set_footer(
        text="На глубине ⋅ От 500 символов = 20 XP (+5 XP за каждые 500)"
    )
    await interaction.followup.send(embed=embed)

  @app_commands.command(
      name="leaderboard",
      description="Таблица лидеров сервера по уровню и опыту за RolePlay",
  )
  async def leaderboard_command(self, interaction: discord.Interaction):
    await interaction.response.defer()

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT user_id, xp, level, total_posts FROM user_levels WHERE xp > 0 ORDER BY xp DESC LIMIT 10"
      ) as cur:
        rows = await cur.fetchall()

    embed = discord.Embed(
        title="🏆 Топ-10 самых активных рольщиков «На глубине»",
        color=discord.Color.gold(),
    )

    if not rows:
      embed.description = "*Пока никто не заработал опыт за РП-посты.*"
      return await interaction.followup.send(embed=embed)

    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for idx, (uid, xp, _, posts) in enumerate(rows, start=1):
      lvl, _, _ = calculate_level_from_xp(xp)
      prefix = medals.get(idx, f"`#{idx}`")
      member = interaction.guild.get_member(uid)
      name_str = member.mention if member else f"<@{uid}>"
      lines.append(
          f"{prefix} {name_str} — **{lvl} LVL** (`{xp}` XP • постов: `{posts}`)"
      )

    embed.description = "\n".join(lines)
    embed.set_footer(text="На глубине ⋅ Рейтинг активности")
    await interaction.followup.send(embed=embed)

  @app_commands.command(
      name="xp_add",
      description="Начислить опыт (XP) участнику (для ГМ и администрации)",
  )
  @app_commands.rename(member="игрок", amount="опыт")
  @app_commands.describe(
      member="Участник, которому нужно начислить опыт",
      amount="Количество XP для начисления",
  )
  async def xp_add(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество опыта должно быть больше нуля.", ephemeral=True
      )

    await grant_xp_to_member(
        member=member,
        xp_delta=amount,
        channel=interaction.channel,
        is_rp_post=False,
    )
    await interaction.followup.send(
        f"✅ Участнику {member.mention} начислено `{amount}` XP.", ephemeral=True
    )
    await send_log(
        guild=interaction.guild,
        title="✨ Начислен опыт (XP)",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Начислено:** `+{amount}` XP"
        ),
        color=discord.Color.green(),
    )

  @app_commands.command(
      name="xp_remove",
      description="Списать опыт (XP) у участника (для ГМ и администрации)",
  )
  @app_commands.rename(member="игрок", amount="опыт")
  @app_commands.describe(
      member="Участник, у которого нужно списать опыт",
      amount="Количество XP для списания",
  )
  async def xp_remove(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество опыта должно быть больше нуля.", ephemeral=True
      )

    await grant_xp_to_member(
        member=member,
        xp_delta=-amount,
        channel=None,
        is_rp_post=False,
    )
    await interaction.followup.send(
        f"💸 У участника {member.mention} списано `{amount}` XP.", ephemeral=True
    )
    await send_log(
        guild=interaction.guild,
        title="💸 Списан опыт (XP)",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Списано:** `-{amount}` XP"
        ),
        color=discord.Color.red(),
    )

  @app_commands.command(
      name="level_set",
      description="Установить конкретный уровень участнику (для ГМ и администрации)",
  )
  @app_commands.rename(member="игрок", level="уровень")
  @app_commands.describe(
      member="Участник, которому устанавливается уровень",
      level="Новый уровень (от 0 до 200)",
  )
  async def level_set(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      level: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if level < 0 or level > 200:
      return await interaction.followup.send(
          "❌ Укажите уровень от 0 до 200.", ephemeral=True
      )

    target_xp = total_xp_for_level(level)

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      await db.execute(
          """INSERT INTO user_levels (user_id, xp, level, total_posts, total_chars)
             VALUES (?, ?, ?, 0, 0)
             ON CONFLICT(user_id) DO UPDATE SET
                 xp = excluded.xp,
                 level = excluded.level""",
          (member.id, target_xp, level),
      )
      await db.commit()

    await sync_level_roles(member, level)
    await interaction.followup.send(
        f"🏅 Участнику {member.mention} установлен **{level}-й уровень** (`{target_xp}` XP), роли синхронизированы.",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="🏅 Изменён уровень участника",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Новый уровень:** `{level}` (`{target_xp}` XP)"
        ),
        color=discord.Color.gold(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(LevelsCog(bot))