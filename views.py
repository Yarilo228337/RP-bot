import asyncio
from typing import Optional
import aiosqlite
import discord
from discord.ext import commands

from config import (
    AUTOROLES_DATA,
    CURATOR_ROLE_ID,
    DB_NAME,
    LUMENS_IMAGE_PATH,
    NON_RP_ROLE_ID,
    OWNER_ID,
    RP_ACCESS_ROLE_ID,
    TICKET_CATEGORY_ID,
    WORLD_MAP_IMAGE_PATH,
)
from database import (
    build_board_embed,
    build_image_attachment,
    create_panel_embed,
    ensure_gm_or_staff,
    generate_character_embed,
    get_stats,
    send_log,
)
from texts import (
    BANNED_ABILITIES_TEXT,
    FAQ_HARDCORE_TEXT,
    FAQ_QUESTS_TEXT,
    FAQ_REWARDS_TEXT,
    FAQ_REWORKS_TEXT,
    FAQ_SKILLS_DEV_TEXT,
    FAQ_TRAINING_TEXT,
    GENERAL_RULES_TEXT,
    LORE_MAGIC_TEXT_1,
    LORE_MAGIC_TEXT_2,
    LORE_REGIONS_TEXT,
    LORE_WORLD_GENERAL_TEXT,
    RP_RULES_TEXT,
    START_SCENARIOS_TEXT,
    TEMPLATE_TEXT,
)


async def update_panel_message(bot_client: commands.Bot):
  total, pending, ch_id, msg_id, _, _ = await get_stats()
  if ch_id and msg_id:
    channel = bot_client.get_channel(ch_id)
    if channel:
      try:
        msg = await channel.fetch_message(msg_id)
        await msg.edit(
            embed=create_panel_embed(total, pending), view=OpenTicketView()
        )
      except (discord.NotFound, discord.HTTPException):
        pass


async def update_board_message(bot_client: commands.Bot):
  _, _, _, _, b_channel_id, b_message_id = await get_stats()
  if b_channel_id and b_message_id:
    channel = bot_client.get_channel(b_channel_id)
    if channel:
      try:
        msg = await channel.fetch_message(b_message_id)
        embed = await build_board_embed()
        await msg.edit(embed=embed, view=QuestBoardView())
      except (discord.NotFound, discord.HTTPException):
        pass


class RulesControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Правила",
      style=discord.ButtonStyle.primary,
      custom_id="btn_rules_general",
      emoji="📜",
  )
  async def show_general_rules(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    embed = discord.Embed(
        title="📜 Общие правила сервера",
        description=GENERAL_RULES_TEXT,
        color=discord.Color.blue(),
    )
    embed.set_footer(text="На глубине ⋅ Правила")
    await interaction.response.send_message(embed=embed, ephemeral=True)

  @discord.ui.button(
      label="Правила RolePlay",
      style=discord.ButtonStyle.secondary,
      custom_id="btn_rules_rp",
      emoji="🎭",
  )
  async def show_rp_rules(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    embed = discord.Embed(
        title="🎭 Правила RolePlay",
        description=RP_RULES_TEXT,
        color=discord.Color.purple(),
    )
    embed.set_footer(text="На глубине ⋅ Правила RolePlay")
    await interaction.response.send_message(embed=embed, ephemeral=True)

  @discord.ui.button(
      label="График",
      style=discord.ButtonStyle.secondary,
      custom_id="btn_rules_schedule",
      emoji="🕒",
  )
  async def show_schedule(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    owner_str = f"<@{OWNER_ID}>" if OWNER_ID else "Овнер"
    embed = discord.Embed(
        title="🕒 График Активности",
        description=(
            f"{owner_str} — 15:00-0:00 по МСК, на неделе 2 выходных в субботу и"
            " воскресенье (овнер)\n\n"
            "Естественно стоит учитывать, что это время, в которое чаще всего"
            " активны органы управления сервером. Эти люди могут ответить вам в"
            " любое время вне графика по возможности и желанию."
        ),
        color=discord.Color.gold(),
    )
    embed.set_footer(text="На глубине ⋅ График Активности")
    await interaction.response.send_message(embed=embed, ephemeral=True)


class LoreSelectMenu(discord.ui.Select):

  def __init__(self):
    options = [
        discord.SelectOption(
            label="Общая информация о мире",
            description="Устройство подземного мира, пробуждение из статуй и история",
            emoji="🌍",
            value="world_general",
        ),
        discord.SelectOption(
            label="Регионы мира",
            description="Пещерная пустошь, Свалка, Затопленные пещеры, Рудные пути, Дикая зона",
            emoji="🗺️",
            value="world_regions",
        ),
        discord.SelectOption(
            label="Магия и мана",
            description="Побольше о магии, её развитии, потоках и смешивании",
            emoji="🔮",
            value="magic_and_mana",
        ),
    ]
    super().__init__(
        placeholder="📜 Выберите раздел лора...",
        options=options,
        custom_id="select_lore_block",
    )

  async def callback(self, interaction: discord.Interaction):
    choice = self.values[0]
    if choice == "world_general":
      embed = discord.Embed(
          title="🌍 Общая информация о мире",
          description=LORE_WORLD_GENERAL_TEXT,
          color=discord.Color.teal(),
      )
      embed.set_footer(text="На глубине ⋅ Лор")
      await interaction.response.send_message(embed=embed, ephemeral=True)

    elif choice == "world_regions":
      embed = discord.Embed(
          title="🗺️ Регионы подземного мира",
          description=LORE_REGIONS_TEXT,
          color=discord.Color.dark_green(),
      )
      embed.set_footer(text="На глубине ⋅ Лор")
      map_file = build_image_attachment(
          WORLD_MAP_IMAGE_PATH, "world_map.png"
      )
      if map_file:
        embed.set_image(url="attachment://world_map.png")
        await interaction.response.send_message(
            embed=embed, file=map_file, ephemeral=True
        )
      else:
        await interaction.response.send_message(embed=embed, ephemeral=True)

    elif choice == "magic_and_mana":
      embed1 = discord.Embed(
          title="🔮 Магия и мана — Часть 1",
          description=LORE_MAGIC_TEXT_1,
          color=discord.Color.purple(),
      )
      embed1.set_footer(text="На глубине ⋅ Лор")

      embed2 = discord.Embed(
          title="🔮 Магия и мана — Часть 2",
          description=LORE_MAGIC_TEXT_2,
          color=discord.Color.purple(),
      )
      embed2.set_footer(text="На глубине ⋅ Лор")

      await interaction.response.send_message(
          embeds=[embed1, embed2], ephemeral=True
      )


class LoreControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.add_item(LoreSelectMenu())


class FAQSelectMenu(discord.ui.Select):

  def __init__(self):
    options = [
        discord.SelectOption(
            label="Тренировки",
            description="Условия, посты (~1500 символов), магия, физика и БРП",
            emoji="⚔️",
            value="faq_training",
        ),
        discord.SelectOption(
            label="Развитие способностей",
            description="Уровни развития (0-3), основные и второстепенные навыки",
            emoji="📈",
            value="faq_skills",
        ),
        discord.SelectOption(
            label="Роли Хардкор и Хардкор+",
            description="Условия разрешения на убийство персонажей и правила ролей",
            emoji="💀",
            value="faq_hardcore",
        ),
        discord.SelectOption(
            label="Задания",
            description="Категории сложности: Лёгкие, Средние, Сложные",
            emoji="📜",
            value="faq_quests",
        ),
        discord.SelectOption(
            label="Система наград",
            description="Валюта (люмены), предметы и репутация за выполнение",
            emoji="🎁",
            value="faq_rewards",
        ),
        discord.SelectOption(
            label="Реворки",
            description="Обновление и актуализация чарлистов персонажей",
            emoji="🔄",
            value="faq_reworks",
        ),
    ]
    super().__init__(
        placeholder="📚 Выберите механику для просмотра FAQ...",
        options=options,
        custom_id="select_faq_block",
    )

  async def callback(self, interaction: discord.Interaction):
    val = self.values[0]
    attachment_file = None

    if val == "faq_training":
      embed = discord.Embed(
          title="⚔️ FAQ: Тренировки",
          description=FAQ_TRAINING_TEXT,
          color=discord.Color.red(),
      )
    elif val == "faq_skills":
      embed = discord.Embed(
          title="📈 FAQ: Развитие способностей",
          description=FAQ_SKILLS_DEV_TEXT,
          color=discord.Color.teal(),
      )
    elif val == "faq_hardcore":
      embed = discord.Embed(
          title="💀 FAQ: Роли Хардкор и Хардкор+",
          description=FAQ_HARDCORE_TEXT,
          color=discord.Color.dark_red(),
      )
    elif val == "faq_quests":
      embed = discord.Embed(
          title="📜 FAQ: Задания и сложности",
          description=FAQ_QUESTS_TEXT,
          color=discord.Color.gold(),
      )
    elif val == "faq_rewards":
      embed = discord.Embed(
          title="🎁 FAQ: Система наград",
          description=FAQ_REWARDS_TEXT,
          color=discord.Color.green(),
      )
      attachment_file = build_image_attachment(
          LUMENS_IMAGE_PATH, "minfats.png"
      )
      if attachment_file:
        embed.set_image(url="attachment://minfats.png")
    elif val == "faq_reworks":
      embed = discord.Embed(
          title="🔄 FAQ: Реворки анкет",
          description=FAQ_REWORKS_TEXT,
          color=discord.Color.blue(),
      )
    else:
      return await interaction.response.send_message(
          "Раздел не найден.", ephemeral=True
      )

    embed.set_footer(text="На глубине ⋅ База знаний механик")
    if attachment_file:
      await interaction.response.send_message(
          embed=embed, file=attachment_file, ephemeral=True
      )
    else:
      await interaction.response.send_message(embed=embed, ephemeral=True)


class FAQControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.add_item(FAQSelectMenu())


class AutoRoleSelect(discord.ui.Select):

  def __init__(self):
    options = [
        discord.SelectOption(
            label=name,
            value=str(role_id),
            emoji=emoji,
            description=f"Получить / снять роль {name}",
        )
        for role_id, name, emoji in AUTOROLES_DATA
    ]
    super().__init__(
        placeholder="Выберите одну или несколько ролей...",
        min_values=1,
        max_values=len(AUTOROLES_DATA),
        options=options,
        custom_id="select_autoroles",
    )

  async def callback(self, interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    member = interaction.user
    selected_ids = [int(val) for val in self.values]

    added = []
    removed = []

    for role_id in selected_ids:
      role = interaction.guild.get_role(role_id)
      if not role:
        continue
      if role in member.roles:
        try:
          await member.remove_roles(role, reason="Снятие через автороли")
          removed.append(role.mention)
        except discord.Forbidden:
          pass
      else:
        try:
          await member.add_roles(role, reason="Выдача через автороли")
          added.append(role.mention)
        except discord.Forbidden:
          pass

    msgs = []
    if added:
      msgs.append(f"✅ **Выданы роли:** {', '.join(added)}")
    if removed:
      msgs.append(f"❌ **Сняты роли:** {', '.join(removed)}")
    if not msgs:
      msgs.append(
          "⚠️ Изменений не произошло (проверьте права бота на сервере)."
      )

    await interaction.followup.send("\n".join(msgs), ephemeral=True)


class AutoRoleControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.add_item(AutoRoleSelect())

  @discord.ui.button(
      label="Сбросить роли",
      style=discord.ButtonStyle.danger,
      emoji="🔄",
      custom_id="btn_reset_autoroles",
  )
  async def reset_roles(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.defer(ephemeral=True)
    member = interaction.user
    roles_to_remove = [
        r
        for role_id, _, _ in AUTOROLES_DATA
        if (r := interaction.guild.get_role(role_id)) and r in member.roles
    ]

    if not roles_to_remove:
      return await interaction.followup.send(
          "ℹ️ У вас нет активных ролей из этого списка.", ephemeral=True
      )

    try:
      await member.remove_roles(
          *roles_to_remove, reason="Сброс ролей через панель авторолей"
      )
      removed_mentions = ", ".join(r.mention for r in roles_to_remove)
      await interaction.followup.send(
          f"🧹 Все выбранные роли успешно сняты: {removed_mentions}",
          ephemeral=True,
      )
    except discord.Forbidden:
      await interaction.followup.send(
          "❌ Боту не хватило прав для снятия ролей.", ephemeral=True
      )


class NewsModal(discord.ui.Modal, title="Публикация новости проекта"):
  news_title = discord.ui.TextInput(
      label="Заголовок новости",
      placeholder="Например: Глобальное обновление или Ивент!",
      required=True,
      max_length=150,
  )
  news_body = discord.ui.TextInput(
      label="Текст новости (поддерживает Markdown)",
      placeholder="Напишите основной текст объявления с абзацами и списками...",
      required=True,
      style=discord.TextStyle.paragraph,
      max_length=3500,
  )
  news_color = discord.ui.TextInput(
      label="HEX-цвет полоски (не обязательно)",
      placeholder="По умолчанию: #2B2D31 (пример: #FF5733)",
      required=False,
      max_length=7,
  )

  def __init__(
      self,
      target_channel: discord.TextChannel,
      ping_text: str,
      image_url: Optional[str] = None,
  ):
    super().__init__()
    self.target_channel = target_channel
    self.ping_text = ping_text
    self.image_url = image_url

  async def on_submit(self, interaction: discord.Interaction):
    raw_color = self.news_color.value.strip().lstrip("#")
    embed_color = discord.Color(0x2B2D31)
    if raw_color:
      try:
        embed_color = discord.Color(int(raw_color, 16))
      except ValueError:
        pass

    embed = discord.Embed(
        title=f"📢 {self.news_title.value.strip()}",
        description=self.news_body.value.strip(),
        color=embed_color,
        timestamp=discord.utils.utcnow(),
    )
    embed.set_author(
        name=f"Опубликовал: {interaction.user.display_name}",
        icon_url=interaction.user.display_avatar.url,
    )
    if self.image_url:
      embed.set_image(url=self.image_url)

    embed.set_footer(
        text="На глубине ⋅ Новости проекта",
        icon_url=interaction.guild.icon.url if interaction.guild.icon else None,
    )

    try:
      await self.target_channel.send(
          content=self.ping_text if self.ping_text else None,
          embed=embed,
          allowed_mentions=discord.AllowedMentions(
              everyone=True, roles=True, users=True
          ),
      )
      await interaction.response.send_message(
          f"✅ Новость успешно опубликована в канале {self.target_channel.mention}!",
          ephemeral=True,
      )
      await send_log(
          guild=interaction.guild,
          title="📢 Опубликована новость",
          description=(
              f"**Автор:** {interaction.user.mention}\n"
              f"**Канал:** {self.target_channel.mention}\n"
              f"**Заголовок:** `{self.news_title.value.strip()}`"
          ),
          color=discord.Color.blue(),
      )
    except discord.Forbidden:
      await interaction.response.send_message(
          f"❌ У бота нет прав на отправку сообщений в {self.target_channel.mention}.",
          ephemeral=True,
      )


class ApproveCharacterModal(
    discord.ui.Modal, title="Регистрация персонажа в базу"
):
  char_name = discord.ui.TextInput(
      label="Имя и фамилия персонажа",
      placeholder="Например: Энтони Фильчеров",
      required=True,
      max_length=64,
  )
  char_age = discord.ui.TextInput(
      label="Возраст",
      placeholder="От 12 до 90 лет",
      required=True,
      max_length=16,
  )
  char_race = discord.ui.TextInput(
      label="Раса",
      placeholder="Например: Человек, Эльф...",
      required=True,
      max_length=32,
  )
  char_notes = discord.ui.TextInput(
      label="Краткая заметка / Особенности",
      placeholder="Основная способность, класс или особенности (по желанию)",
      required=False,
      style=discord.TextStyle.paragraph,
      max_length=300,
  )

  def __init__(self, target_user: discord.Member):
    super().__init__()
    self.target_user = target_user

  async def on_submit(self, interaction: discord.Interaction):
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT slot FROM characters WHERE user_id = ?",
          (self.target_user.id,),
      ) as cur:
        taken_slots = [row[0] for row in await cur.fetchall()]

      if len(taken_slots) >= 3:
        await db.rollback()
        return await interaction.response.send_message(
            f"❌ У пользователя {self.target_user.mention} уже заняты все 3"
            " слота персонажей (3/3).",
            ephemeral=True,
        )

      free_slot = next(s for s in [1, 2, 3] if s not in taken_slots)

      await db.execute(
          """INSERT INTO characters (user_id, slot, name, age, race, lumens, notes)
                   VALUES (?, ?, ?, ?, ?, 0, ?)""",
          (
              self.target_user.id,
              free_slot,
              self.char_name.value.strip(),
              self.char_age.value.strip(),
              self.char_race.value.strip(),
              self.char_notes.value.strip() or "Отсутствуют",
          ),
      )
      await db.commit()

    guild = interaction.guild
    rp_role = guild.get_role(RP_ACCESS_ROLE_ID)
    non_rp_role = guild.get_role(NON_RP_ROLE_ID)

    role_msg_parts = []
    if rp_role:
      try:
        await self.target_user.add_roles(
            rp_role, reason="Анкета персонажа одобрена"
        )
        role_msg_parts.append(f"🎭 Выдана роль допуска: {rp_role.mention}")
      except discord.Forbidden:
        role_msg_parts.append("⚠️ *Не удалось выдать роль допуска.*")

    if non_rp_role and non_rp_role in self.target_user.roles:
      try:
        await self.target_user.remove_roles(
            non_rp_role, reason="Снятие роли запрета РП после одобрения анкеты"
        )
        role_msg_parts.append(
            f"🔓 Снята роль запрета РП: {non_rp_role.mention}"
        )
      except discord.Forbidden:
        role_msg_parts.append("⚠️ *Не удалось снять роль запрета РП.*")

    role_msg = (
        ("\n" + "\n".join(role_msg_parts)) if role_msg_parts else ""
    )

    embed = discord.Embed(
        title="🎉 Анкета персонажа официально одобрена!",
        description=(
            f"**Владелец:** {self.target_user.mention}\n**Слот персонажа:**"
            f" `Слот {free_slot}` (из 3)\n**Проверил(а):**"
            f" {interaction.user.mention}\n\n👤 **Имя:**"
            f" {self.char_name.value.strip()}\n⏳ **Возраст:**"
            f" {self.char_age.value.strip()}\n🧬 **Раса:**"
            f" {self.char_race.value.strip()}\n✨ **Баланс:** `0` люменов\n📝"
            f" **Заметки:** {self.char_notes.value.strip() or 'Отсутствуют'}"
            f"{role_msg}"
        ),
        color=discord.Color.green(),
    )
    await interaction.response.send_message(embed=embed)

    await send_log(
        guild=guild,
        title="📝 Анкета одобрена",
        description=(
            f"**Анкетолог:** {interaction.user.mention}"
            f" (`{interaction.user.id}`)\n**Игрок:**"
            f" {self.target_user.mention} (`{self.target_user.id}`)\n**Персонаж:**"
            f" `{self.char_name.value.strip()}`\n**Слот:** `{free_slot}`\n**Раса"
            f" / Возраст:** `{self.char_race.value.strip()}` /"
            f" `{self.char_age.value.strip()}`"
        ),
        color=discord.Color.green(),
    )


class TicketControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Одобрить анкету",
      style=discord.ButtonStyle.success,
      custom_id="btn_approve_ticket",
  )
  async def approve(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    if not await ensure_gm_or_staff(interaction):
      return

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT user_id FROM tickets WHERE channel_id = ?",
          (interaction.channel_id,),
      ) as cur:
        row = await cur.fetchone()

    if not row:
      return await interaction.response.send_message(
          "❌ Не удалось найти владельца тикета в базе.", ephemeral=True
      )

    target_member = interaction.guild.get_member(row[0])
    if not target_member:
      return await interaction.response.send_message(
          "❌ Владелец анкеты не найден на сервере.", ephemeral=True
      )

    await interaction.response.send_modal(ApproveCharacterModal(target_member))

  @discord.ui.button(
      label="Закрыть тикет",
      style=discord.ButtonStyle.danger,
      custom_id="btn_close_ticket",
  )
  async def close(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message(
        "Тикет будет удалён через 5 секунд..."
    )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "DELETE FROM tickets WHERE channel_id = ?", (interaction.channel_id,)
      )
      await db.commit()

    await asyncio.sleep(5)

    bot_client = interaction.client
    try:
      await interaction.channel.delete()
    except discord.HTTPException:
      pass

    await update_panel_message(bot_client)


class OpenTicketView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Создать обращение",
      style=discord.ButtonStyle.secondary,
      emoji="📩",
      custom_id="btn_open_ticket",
  )
  async def open_ticket(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    guild = interaction.guild
    category = guild.get_channel(TICKET_CATEGORY_ID)
    curator_role = (
        guild.get_role(CURATOR_ROLE_ID) if CURATOR_ROLE_ID else None
    )

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT channel_id FROM tickets WHERE user_id = ?",
          (interaction.user.id,),
      ) as cursor:
        existing = await cursor.fetchone()
        if existing:
          return await interaction.response.send_message(
              f"У вас уже открыт тикет: <#{existing[0]}>", ephemeral=True
          )

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        interaction.user: discord.PermissionOverwrite(
            read_messages=True, send_messages=True, attach_files=True
        ),
        guild.me: discord.PermissionOverwrite(
            read_messages=True, send_messages=True, manage_channels=True
        ),
    }
    if curator_role:
      overwrites[curator_role] = discord.PermissionOverwrite(
          read_messages=True, send_messages=True
      )

    channel_name = f"анкета-{interaction.user.name}"
    ticket_channel = await guild.create_text_channel(
        name=channel_name, category=category, overwrites=overwrites
    )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "INSERT INTO tickets (channel_id, user_id) VALUES (?, ?)",
          (ticket_channel.id, interaction.user.id),
      )
      await db.execute(
          "UPDATE stats SET total_tickets = total_tickets + 1 WHERE id = 1"
      )
      await db.commit()

    info_embed = discord.Embed(
        title=f"Приёмная анкеты — {interaction.user.display_name}",
        description=(
            "Ознакомьтесь с ограничениями и скопируйте шаблон ниже.\n"
            "После заполнения отправьте анкету сюда.\n\n"
            f"{START_SCENARIOS_TEXT}"
        ),
        color=discord.Color.blue(),
    )
    await ticket_channel.send(
        content=(
            f"{interaction.user.mention} {curator_role.mention if curator_role else ''}"
        ),
        embed=info_embed,
        view=TicketControlView(),
    )

    rules_embed = discord.Embed(
        title="⛔ Запрещённые способности и ограничения",
        description=BANNED_ABILITIES_TEXT,
        color=discord.Color.red(),
    )
    await ticket_channel.send(embed=rules_embed)
    await ticket_channel.send(f"```{TEMPLATE_TEXT}```")

    await interaction.response.send_message(
        f"Ваш тикет создан: {ticket_channel.mention}", ephemeral=True
    )
    await update_panel_message(interaction.client)


class CharacterSelectMenu(discord.ui.Select):

  def __init__(self, characters, target_user: discord.User):
    self.target_user = target_user
    options = [
        discord.SelectOption(
            label=f"Слот {char[0]}: {char[1]}",
            description=f"Раса: {char[3]} | Баланс: {char[4]} люменов",
            value=str(char[0]),
        )
        for char in characters
    ]
    super().__init__(
        placeholder="Выберите слот персонажа для деталей...", options=options
    )

  async def callback(self, interaction: discord.Interaction):
    slot = int(self.values[0])
    embed = await generate_character_embed(
        self.target_user.id, slot, self.target_user
    )
    if not embed:
      return await interaction.response.send_message(
          "Персонаж не найден.", ephemeral=True
      )
    await interaction.response.edit_message(embed=embed)


class ProfileView(discord.ui.View):

  def __init__(self, characters, target_user: discord.User):
    super().__init__(timeout=180)
    if characters:
      self.add_item(CharacterSelectMenu(characters, target_user))


class TakeQuestSelect(discord.ui.Select):

  def __init__(self, quests, characters):
    self.quests = quests
    self.characters = characters
    options = [
        discord.SelectOption(
            label=f"[{q[0]}] {q[1][:40]}",
            description=f"Люмены: {q[3]} | Предмет: {q[4] or 'нет'}"[:95],
            value=str(q[0]),
        )
        for q in quests
    ]
    super().__init__(placeholder="Шаг 1: Выберите контракт...", options=options)

  async def callback(self, interaction: discord.Interaction):
    quest_id = int(self.values[0])
    view = discord.ui.View(timeout=60)
    view.add_item(AssignCharacterSelect(quest_id, self.characters))
    await interaction.response.send_message(
        "Шаг 2: Выберите слот персонажа для выполнения:", view=view, ephemeral=True
    )


class AssignCharacterSelect(discord.ui.Select):

  def __init__(self, quest_id: int, characters):
    self.quest_id = quest_id
    options = [
        discord.SelectOption(
            label=f"Слот {c[0]}: {c[1]}",
            description=f"Раса: {c[3]}",
            value=str(c[0]),
        )
        for c in characters
    ]
    super().__init__(placeholder="Выберите персонажа...", options=options)

  async def callback(self, interaction: discord.Interaction):
    slot = int(self.values[0])
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT status, title FROM quests WHERE id = ?", (self.quest_id,)
      ) as cur:
        q = await cur.fetchone()
      if not q or q[0] != "open":
        await db.rollback()
        return await interaction.response.send_message(
            "❌ Этот квест уже занят другим персонажем или недоступен.",
            ephemeral=True,
        )

      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (interaction.user.id, slot),
      ) as cur:
        char_row = await cur.fetchone()
      if not char_row:
        await db.rollback()
        return await interaction.response.send_message(
            "❌ Персонаж в выбранном слоте не найден.", ephemeral=True
        )
      char_name = char_row[0]

      await db.execute(
          "UPDATE quests SET status = 'in_progress', user_id = ?, slot = ?"
          " WHERE id = ?",
          (interaction.user.id, slot, self.quest_id),
      )
      await db.commit()

    await interaction.response.send_message(
        f"✅ Персонаж **{char_name}** (Слот {slot}) взял контракт **«{q[1]}»**!"
        " Задание отобразится в его `/profile`.",
        ephemeral=True,
    )
    await update_board_message(interaction.client)

    await send_log(
        guild=interaction.guild,
        title="📜 Контракт взят",
        description=(
            f"**Игрок:** {interaction.user.mention}\n**Персонаж:**"
            f" `{char_name}` (Слот {slot})\n**Контракт:** `[{self.quest_id}]"
            f" {q[1]}`"
        ),
        color=discord.Color.blue(),
    )


class QuestBoardView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Взять контракт",
      style=discord.ButtonStyle.primary,
      emoji="✍️",
      custom_id="btn_take_quest",
  )
  async def take_quest(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT id, title, description, reward_lumens, reward_item FROM"
          " quests WHERE status = 'open'"
      ) as cur:
        open_quests = await cur.fetchall()

      async with db.execute(
          "SELECT slot, name, age, race FROM characters WHERE user_id = ? ORDER"
          " BY slot ASC",
          (interaction.user.id,),
      ) as cur:
        user_chars = await cur.fetchall()

    if not user_chars:
      return await interaction.response.send_message(
          "❌ У вас нет ни одного зарегистрированного персонажа, чтобы брать"
          " задания.",
          ephemeral=True,
      )
    if not open_quests:
      return await interaction.response.send_message(
          "ℹ️ На доске сейчас нет открытых контрактов.", ephemeral=True
      )

    view = discord.ui.View(timeout=60)
    view.add_item(TakeQuestSelect(open_quests, user_chars))
    await interaction.response.send_message(
        "Выберите контракт, который хотите взять:", view=view, ephemeral=True
    )