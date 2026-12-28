import math
from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import (
    ALL_LEVEL_ROLE_IDS,
    DB_NAME,
    LEVEL_TOKEN_MILESTONE,
    LEVEL_TOKENS_PER_MILESTONE,
    SEASON_PASS_ITEM_DESCRIPTIONS,
    SEASON_PASS_MAX_XP,
    SEASON_PASS_PER_PAGE,
    SEASON_PASS_REWARDS,
    SEASON_PASS_TOTAL_TIERS,
)
from database import (
    build_progress_bar,
    calculate_level_from_xp,
    calculate_milestone_tokens,
    claim_season_reward,
    ensure_gm_or_staff,
    format_shards,
    get_season_end_utc,
    get_season_progress,
    grant_xp_to_member,
    send_log,
    sync_level_roles,
    total_xp_for_level,
)


class SeasonSlotModal(discord.ui.Modal, title="Выбор слота персонажа"):
  slot_input = discord.ui.TextInput(
      label="Номер слота персонажа (1, 2 или 3)",
      placeholder="1",
      default="1",
      min_length=1,
      max_length=1,
  )

  def __init__(self, parent_view: "SeasonPassView", tier: int):
    super().__init__()
    self.parent_view = parent_view
    self.tier = tier

  async def on_submit(self, interaction: discord.Interaction):
    raw = self.slot_input.value.strip()
    if raw not in ("1", "2", "3"):
      return await interaction.response.send_message(
          "❌ Укажите слот 1, 2 или 3.", ephemeral=True
      )
    slot = int(raw)
    member = (
        interaction.user
        if isinstance(interaction.user, discord.Member)
        else interaction.guild.get_member(interaction.user.id)
    )
    if not member:
      return await interaction.response.send_message(
          "❌ Не удалось определить участника сервера.", ephemeral=True
      )

    await interaction.response.defer(ephemeral=True)
    _, message = await claim_season_reward(member, tier=self.tier, slot=slot)
    await self.parent_view.refresh_message(interaction)
    await interaction.followup.send(message, ephemeral=True)


class SeasonClaimSelect(discord.ui.Select):

  def __init__(self, parent_view: "SeasonPassView", claimable_tiers: list[dict]):
    self.parent_view = parent_view
    options: list[discord.SelectOption] = []
    for r in claimable_tiers[:25]:
      tier = r["tier"]
      extras = []
      if r["tokens"] > 0:
        extras.append(f"+{r['tokens']} жетонов")
      if r.get("shards", 0) > 0:
        extras.append(f"{r['shards']} осколков")
      if r.get("lumens", 0) > 0:
        extras.append(f"{r['lumens']} люменов")
      if r["item_name"]:
        extras.append(r["item_name"])
      desc = ", ".join(extras) if extras else "Награда сезона"
      options.append(
          discord.SelectOption(
              label=f"Забрать ступень {tier} ({r['xp']} XP)",
              value=str(tier),
              description=desc[:100],
          )
      )

    super().__init__(
        placeholder="Выберите доступную награду для получения...",
        min_values=1,
        max_values=1,
        options=options
        or [
            discord.SelectOption(
                label="Нет доступных наград",
                value="none",
                description="Копите сезонный XP за РП-посты",
            )
        ],
        disabled=not options,
    )

  async def callback(self, interaction: discord.Interaction):
    if interaction.user.id != self.parent_view.owner_id:
      return await interaction.response.send_message(
          "❌ Это виджет другого игрока. Вызовите `/pass` для себя.",
          ephemeral=True,
      )
    if self.values[0] == "none":
      return await interaction.response.defer()

    tier = int(self.values[0])
    reward = next(
        (item for item in SEASON_PASS_REWARDS if item["tier"] == tier), None
    )
    if not reward:
      return await interaction.response.send_message(
          "❌ Ступень не найдена.", ephemeral=True
      )

    needs_slot = (
        reward.get("shards", 0) > 0
        or reward.get("lumens", 0) > 0
        or bool(reward["item_name"])
    )
    if needs_slot:
      return await interaction.response.send_modal(
          SeasonSlotModal(self.parent_view, tier=tier)
      )

    member = (
        interaction.user
        if isinstance(interaction.user, discord.Member)
        else interaction.guild.get_member(interaction.user.id)
    )
    if not member:
      return await interaction.response.send_message(
          "❌ Не удалось определить участника сервера.", ephemeral=True
      )

    await interaction.response.defer(ephemeral=True)
    _, message = await claim_season_reward(member, tier=tier, slot=1)
    await self.parent_view.refresh_message(interaction)
    await interaction.followup.send(message, ephemeral=True)


class SeasonPassView(discord.ui.View):

  def __init__(self, owner_id: int, page: int = 0):
    super().__init__(timeout=300)
    self.owner_id = owner_id
    self.total_pages = max(
        1, math.ceil(len(SEASON_PASS_REWARDS) / SEASON_PASS_PER_PAGE)
    )
    self.page = max(0, min(page, self.total_pages - 1))
    self._rebuild_items()

  def _rebuild_items(self, claimable_tiers: Optional[list[dict]] = None):
    self.clear_items()

    prev_btn = discord.ui.Button(
        label="◀ Назад",
        style=discord.ButtonStyle.secondary,
        disabled=self.page <= 0,
        row=0,
    )
    prev_btn.callback = self._on_prev
    self.add_item(prev_btn)

    page_btn = discord.ui.Button(
        label=f"Стр. {self.page + 1}/{self.total_pages}",
        style=discord.ButtonStyle.primary,
        disabled=True,
        row=0,
    )
    self.add_item(page_btn)

    next_btn = discord.ui.Button(
        label="Вперёд ▶",
        style=discord.ButtonStyle.secondary,
        disabled=self.page >= self.total_pages - 1,
        row=0,
    )
    next_btn.callback = self._on_next
    self.add_item(next_btn)

    refresh_btn = discord.ui.Button(
        label="🔄 Обновить",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    refresh_btn.callback = self._on_refresh
    self.add_item(refresh_btn)

    items_btn = discord.ui.Button(
        label="📖 Предметы",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    items_btn.callback = self._on_items_info
    self.add_item(items_btn)

    select = SeasonClaimSelect(self, claimable_tiers or [])
    select.row = 1
    self.add_item(select)

  async def build_embed_and_sync(self) -> discord.Embed:
    season_id, season_xp, claimed_tiers = await get_season_progress(
        self.owner_id
    )
    end_dt = get_season_end_utc()

    claimed_count = len(claimed_tiers)
    tiers_bar = build_progress_bar(
        claimed_count, SEASON_PASS_TOTAL_TIERS, length=12
    )
    xp_bar = build_progress_bar(
        min(season_xp, SEASON_PASS_MAX_XP), SEASON_PASS_MAX_XP, length=12
    )

    claimable = [
        r
        for r in SEASON_PASS_REWARDS
        if season_xp >= r["xp"] and r["tier"] not in claimed_tiers
    ]
    self._rebuild_items(claimable_tiers=claimable)

    start_idx = self.page * SEASON_PASS_PER_PAGE
    end_idx = start_idx + SEASON_PASS_PER_PAGE
    page_rewards = SEASON_PASS_REWARDS[start_idx:end_idx]

    lines = []
    for r in page_rewards:
      tier = r["tier"]
      req_xp = r["xp"]
      if tier in claimed_tiers:
        badge = "✅"
      elif season_xp >= req_xp:
        badge = "🎁"
      else:
        badge = "🔒"

      parts = []
      if r["tokens"] > 0:
        parts.append(f"+{r['tokens']} жетонов")
      if r.get("shards", 0) > 0:
        parts.append(format_shards(r["shards"]))
      if r.get("lumens", 0) > 0:
        parts.append(f"{r['lumens']} люменов")
      if r["item_name"]:
        parts.append(f"{r['item_name']} x{max(1, r.get('item_qty', 1))}")
      reward_txt = ", ".join(parts) if parts else "Награда"
      lines.append(f"{badge} **{tier}.** `{req_xp} XP` — {reward_txt}")

    embed = discord.Embed(
        title=(
            f"🎟️ Сезонный пропуск ({season_id}) — Стр."
            f" {self.page + 1}/{self.total_pages}"
        ),
        description=(
            f"**Опыт сезона:** `[{xp_bar}]` **{season_xp} /"
            f" {SEASON_PASS_MAX_XP} XP**\n**Получено наград:** `[{tiers_bar}]`"
            f" **{claimed_count} / {SEASON_PASS_TOTAL_TIERS}**\n**Доступно к"
            f" получению:** `{len(claimable)}` • **Сброс:**"
            f" `{end_dt.strftime('%d.%m.%Y')} UTC`\n\n" + "\n".join(lines)
        ),
        color=discord.Color.gold(),
    )
    embed.set_footer(
        text="✅ получено • 🎁 доступно в меню ниже • 🔒 не хватает сезонного XP"
    )
    return embed

  async def refresh_message(self, interaction: discord.Interaction):
    embed = await self.build_embed_and_sync()
    try:
      await interaction.message.edit(embed=embed, view=self)
    except (discord.HTTPException, AttributeError):
      pass

  async def _on_prev(self, interaction: discord.Interaction):
    if interaction.user.id != self.owner_id:
      return await interaction.response.send_message(
          "❌ Это виджет другого игрока. Вызовите `/pass` для себя.",
          ephemeral=True,
      )
    self.page = max(0, self.page - 1)
    embed = await self.build_embed_and_sync()
    await interaction.response.edit_message(embed=embed, view=self)

  async def _on_next(self, interaction: discord.Interaction):
    if interaction.user.id != self.owner_id:
      return await interaction.response.send_message(
          "❌ Это виджет другого игрока. Вызовите `/pass` для себя.",
          ephemeral=True,
      )
    self.page = min(self.total_pages - 1, self.page + 1)
    embed = await self.build_embed_and_sync()
    await interaction.response.edit_message(embed=embed, view=self)

  async def _on_refresh(self, interaction: discord.Interaction):
    if interaction.user.id != self.owner_id:
      return await interaction.response.send_message(
          "❌ Это виджет другого игрока. Вызовите `/pass` для себя.",
          ephemeral=True,
      )
    embed = await self.build_embed_and_sync()
    await interaction.response.edit_message(embed=embed, view=self)

  async def _on_items_info(self, interaction: discord.Interaction):
    if interaction.user.id != self.owner_id:
      return await interaction.response.send_message(
          "❌ Это виджет другого игрока. Вызовите `/pass` для себя.",
          ephemeral=True,
      )
    embed = discord.Embed(
        title="📖 Предметы сезонного пропуска",
        description=(
            "Назначение ключевых предметов из наград пропуска (остальные"
            " награды без изменений):"
        ),
        color=discord.Color.gold(),
    )
    for item_name, desc in SEASON_PASS_ITEM_DESCRIPTIONS.items():
      embed.add_field(name=item_name, value=desc, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


class LevelsCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="rank",
      description=(
          "Посмотреть свой уровень, жетоны, прогресс опыта и статистику"
          " РП-постов"
      ),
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
    season_id, season_xp, claimed_tiers = await get_season_progress(target.id)

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT xp, level, total_posts, total_chars, tokens FROM user_levels"
          " WHERE user_id = ?",
          (target.id,),
      ) as cur:
        row = await cur.fetchone()

      total_xp = row[0] if row else 0
      total_posts = row[2] if row else 0
      total_chars = row[3] if row else 0
      tokens_balance = row[4] if row else 0

      async with db.execute(
          "SELECT COUNT(*) FROM user_levels WHERE xp > ?",
          (total_xp,),
      ) as cur:
        higher_count = (await cur.fetchone())[0]

    server_rank = higher_count + 1
    level, cur_level_xp, needed_xp = calculate_level_from_xp(total_xp)
    progress_bar = build_progress_bar(cur_level_xp, needed_xp, length=14)
    percent = int((cur_level_xp / needed_xp) * 100) if needed_xp > 0 else 100

    season_bar = build_progress_bar(
        min(season_xp, SEASON_PASS_MAX_XP), SEASON_PASS_MAX_XP, length=12
    )
    available_claims = sum(
        1
        for r in SEASON_PASS_REWARDS
        if season_xp >= r["xp"] and r["tier"] not in claimed_tiers
    )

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
    embed.add_field(
        name="🎟️ Жетоны уровня", value=f"`{tokens_balance}`", inline=True
    )
    embed.add_field(name="✨ Всего опыта", value=f"`{total_xp}` XP", inline=False)
    embed.add_field(
        name=f"📈 Прогресс до {level + 1} уровня ({percent}%)",
        value=f"`[{progress_bar}]` **{cur_level_xp} / {needed_xp} XP**",
        inline=False,
    )
    embed.add_field(
        name=f"🗓️ Сезонный пропуск ({season_id})",
        value=(
            f"`[{season_bar}]` **{season_xp} / {SEASON_PASS_MAX_XP} XP**\n"
            f"Наград получено: `{len(claimed_tiers)}/{SEASON_PASS_TOTAL_TIERS}`"
            f" • Доступно: `{available_claims}` (`/pass`)"
        ),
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
        text=(
            "На глубине ⋅ От 500 символов = 20 XP (+5 XP за каждые 500) •"
            f" Каждые {LEVEL_TOKEN_MILESTONE} LVL ="
            f" +{LEVEL_TOKENS_PER_MILESTONE} жетона"
        )
    )
    await interaction.followup.send(embed=embed)

  @app_commands.command(
      name="pass",
      description="Открыть виджет сезонного пропуска (30 наград, 3 страницы)",
  )
  async def pass_command(self, interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    view = SeasonPassView(owner_id=interaction.user.id, page=0)
    embed = await view.build_embed_and_sync()
    await interaction.followup.send(embed=embed, view=view, ephemeral=True)

  @app_commands.command(
      name="pass_claim",
      description="Забрать награду достигнутой ступени сезонного пропуска",
  )
  @app_commands.rename(tier="ступень", slot="слот")
  @app_commands.describe(
      tier="Номер ступени пропуска (1-30)",
      slot="Слот персонажа (1-3) для осколков и предметов",
  )
  async def pass_claim_command(
      self,
      interaction: discord.Interaction,
      tier: int,
      slot: int = 1,
  ):
    if slot not in (1, 2, 3):
      return await interaction.response.send_message(
          "❌ Слот персонажа должен быть 1, 2 или 3.", ephemeral=True
      )
    await interaction.response.defer(ephemeral=True)
    member = (
        interaction.user
        if isinstance(interaction.user, discord.Member)
        else interaction.guild.get_member(interaction.user.id)
    )
    if not member:
      return await interaction.followup.send(
          "❌ Не удалось определить участника сервера.", ephemeral=True
      )

    _, message = await claim_season_reward(member, tier=tier, slot=slot)
    await interaction.followup.send(message, ephemeral=True)

  @app_commands.command(
      name="leaderboard",
      description="Таблица лидеров сервера по уровню и опыту за RolePlay",
  )
  async def leaderboard_command(self, interaction: discord.Interaction):
    await interaction.response.defer()

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT user_id, xp, level, total_posts FROM user_levels WHERE xp > 0"
          " ORDER BY xp DESC LIMIT 10"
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
      name="tokens_add",
      description="Начислить жетоны уровня участнику (для ГМ и администрации)",
  )
  @app_commands.rename(member="игрок", amount="жетоны", reason="причина")
  @app_commands.describe(
      member="Участник, которому начисляются жетоны",
      amount="Количество жетонов для начисления",
      reason="За что выданы жетоны (например: ивент)",
  )
  async def tokens_add(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      amount: int,
      reason: str = "Награда от ГМа / администрации",
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество жетонов должно быть больше нуля.", ephemeral=True
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT tokens FROM user_levels WHERE user_id = ?",
          (member.id,),
      ) as cur:
        row = await cur.fetchone()
      cur_tokens = row[0] if row else 0
      new_tokens = cur_tokens + amount
      await db.execute(
          """INSERT INTO user_levels (user_id, tokens)
             VALUES (?, ?)
             ON CONFLICT(user_id) DO UPDATE SET
                 tokens = excluded.tokens""",
          (member.id, new_tokens),
      )
      await db.commit()

    await interaction.followup.send(
        f"🎟️ Участнику {member.mention} начислено **+{amount}** жетонов уровня."
        f" Текущий баланс: `{new_tokens}`.",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="🎟️ Начислены жетоны уровня",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Начислено:** `+{amount}` (Новый баланс: `{new_tokens}`)\n"
            f"**Причина:** `{reason.strip()}`"
        ),
        color=discord.Color.gold(),
    )

  @app_commands.command(
      name="tokens_remove",
      description="Списать жетоны уровня у участника (для ГМ и администрации)",
  )
  @app_commands.rename(member="игрок", amount="жетоны", reason="причина")
  @app_commands.describe(
      member="Участник, у которого списываются жетоны",
      amount="Количество жетонов для списания",
      reason="Причина списания",
  )
  async def tokens_remove(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      amount: int,
      reason: str = "Списание ГМом / администрацией",
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество жетонов должно быть больше нуля.", ephemeral=True
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT tokens FROM user_levels WHERE user_id = ?",
          (member.id,),
      ) as cur:
        row = await cur.fetchone()
      cur_tokens = row[0] if row else 0
      new_tokens = max(0, cur_tokens - amount)
      await db.execute(
          """INSERT INTO user_levels (user_id, tokens)
             VALUES (?, ?)
             ON CONFLICT(user_id) DO UPDATE SET
                 tokens = excluded.tokens""",
          (member.id, new_tokens),
      )
      await db.commit()

    await interaction.followup.send(
        f"🎟️ У участника {member.mention} списано **-{amount}** жетонов уровня."
        f" Текущий баланс: `{new_tokens}`.",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="🎟️ Списаны жетоны уровня",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Списано:** `-{amount}` (Новый баланс: `{new_tokens}`)\n"
            f"**Причина:** `{reason.strip()}`"
        ),
        color=discord.Color.orange(),
    )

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
      async with db.execute(
          "SELECT tokens, max_rewarded_level FROM user_levels WHERE user_id = ?",
          (member.id,),
      ) as cur:
        row = await cur.fetchone()
      cur_tokens = row[0] if row else 0
      old_max_rewarded = row[1] if row else 0

      earned_tokens, new_max_rewarded = calculate_milestone_tokens(
          old_max_rewarded, level
      )
      new_tokens = cur_tokens + earned_tokens

      await db.execute(
          """INSERT INTO user_levels (user_id, xp, level, total_posts, total_chars, tokens, max_rewarded_level)
             VALUES (?, ?, ?, 0, 0, ?, ?)
             ON CONFLICT(user_id) DO UPDATE SET
                 xp = excluded.xp,
                 level = excluded.level,
                 tokens = excluded.tokens,
                 max_rewarded_level = excluded.max_rewarded_level""",
          (member.id, target_xp, level, new_tokens, new_max_rewarded),
      )
      await db.commit()

    await sync_level_roles(member, level)
    token_msg = (
        f" Начислено **+{earned_tokens}** жетонов уровня."
        if earned_tokens > 0
        else ""
    )
    await interaction.followup.send(
        f"🏅 Участнику {member.mention} установлен **{level}-й уровень**"
        f" (`{target_xp}` XP), роли синхронизированы.{token_msg}",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="🏅 Изменён уровень участника",
        description=(
            f"**Администратор / ГМ:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention}\n"
            f"**Новый уровень:** `{level}` (`{target_xp}` XP)\n"
            f"**Начислено жетонов:** `+{earned_tokens}` (Баланс: `{new_tokens}`)"
        ),
        color=discord.Color.gold(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(LevelsCog(bot))