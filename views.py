import asyncio
from datetime import datetime
from typing import Optional
import aiosqlite
import discord
from discord.ext import commands

from config import (
    AUTOROLES_DATA,
    CURATOR_ROLE_ID,
    DB_NAME,
    HARDCORE_PLUS_ROLE_ID,
    LUMENS_EMOJI,
    LUMENS_IMAGE_PATH,
    NON_RP_ROLE_ID,
    OWNER_ID,
    RP_ACCESS_ROLE_ID,
    SHARDS_EMOJI,
    SLOT_BOOST_LUMENS,
    TAVERN_THREAD_ID,
    TICKET_CATEGORY_ID,
    TOKEN_SHOP_ITEMS,
    WORLD_MAP_IMAGE_PATH,
)
from database import (
    build_black_market_embed,
    build_board_embed,
    build_image_attachment,
    create_panel_embed,
    ensure_gm_or_staff,
    format_lumens,
    format_shards,
    generate_character_embed,
    get_stats,
    send_admin_notification,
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

SHOP_ITEMS_BY_ID = {item["id"]: item for item in TOKEN_SHOP_ITEMS}


async def update_panel_message(bot_client: commands.Bot):
  total, pending, ch_id, msg_id, _, _, _, _ = await get_stats()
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
  _, _, _, _, b_channel_id, b_message_id, _, _ = await get_stats()
  if b_channel_id and b_message_id:
    channel = bot_client.get_channel(b_channel_id)
    if channel:
      try:
        msg = await channel.fetch_message(b_message_id)
        embed = await build_board_embed()
        await msg.edit(embed=embed, view=QuestBoardView())
      except (discord.NotFound, discord.HTTPException):
        pass


async def update_black_market_message(bot_client: commands.Bot):
  _, _, _, _, _, _, bm_channel_id, bm_message_id = await get_stats()
  if bm_channel_id and bm_message_id:
    channel = bot_client.get_channel(bm_channel_id)
    if channel:
      try:
        async with aiosqlite.connect(DB_NAME) as db:
          async with db.execute(
              "SELECT id, name, description, price_shards, quantity, stock"
              " FROM black_market_items WHERE active = 1 ORDER BY id ASC"
          ) as cur:
            items = await cur.fetchall()
        msg = await channel.fetch_message(bm_message_id)
        await msg.edit(
            embed=await build_black_market_embed(),
            view=BlackMarketView(items),
        )
      except (discord.NotFound, discord.HTTPException):
        pass


class BlackMarketSlotSelect(discord.ui.Select):

  def __init__(self, item_row: tuple, characters: list[tuple]):
    self.item_row = item_row
    options = [
        discord.SelectOption(
            label=f"Слот {c[0]}: {c[1]}"[:100],
            description=f"{SHARDS_EMOJI} {c[2]} осколков"[:100],
            value=str(c[0]),
        )
        for c in characters
    ]
    super().__init__(
        placeholder="Выберите слот персонажа для получения товара...",
        options=options,
    )

  async def callback(self, interaction: discord.Interaction):
    slot = int(self.values[0])
    item_id = self.item_row[0]
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, description, price_shards, quantity, stock, active"
          " FROM black_market_items WHERE id = ?",
          (item_id,),
      ) as cur:
        cur_item = await cur.fetchone()
      if not cur_item or not cur_item[5] or cur_item[4] == 0:
        await db.rollback()
        return await interaction.response.send_message(
            "❌ Товар недоступен или закончился.", ephemeral=True
        )
      name, desc, price, qty, stock, _ = cur_item
      async with db.execute(
          "SELECT name, shards FROM characters WHERE user_id = ? AND slot = ?",
          (interaction.user.id, slot),
      ) as cur:
        char_row = await cur.fetchone()
      if not char_row:
        await db.rollback()
        return await interaction.response.send_message(
            f"❌ У вас нет персонажа в слоте {slot}.", ephemeral=True
        )
      if char_row[1] < price:
        await db.rollback()
        return await interaction.response.send_message(
            f"❌ Недостаточно осколков у **{char_row[0]}** (баланс:"
            f" {format_shards(char_row[1])}, нужно {format_shards(price)}).",
            ephemeral=True,
        )
      new_shards = char_row[1] - price
      await db.execute(
          "UPDATE characters SET shards = ? WHERE user_id = ? AND slot = ?",
          (new_shards, interaction.user.id, slot),
      )
      async with db.execute(
          "SELECT id FROM inventory WHERE user_id = ? AND slot = ? AND"
          " item_name = ?",
          (interaction.user.id, slot, name),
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
                interaction.user.id,
                slot,
                name,
                qty,
                f"Чёрный рынок: {desc}"[:250],
            ),
        )
      if stock > 0:
        new_stock = stock - 1
        await db.execute(
            "UPDATE black_market_items SET stock = ?, active = ? WHERE id = ?",
            (new_stock, 1 if new_stock > 0 else 0, item_id),
        )
      await db.commit()

    await interaction.response.send_message(
        f"✅ Куплено **«{name}»** x{qty} для **{char_row[0]}** (Слот {slot})."
        f" Остаток: {format_shards(new_shards)}.",
        ephemeral=True,
    )
    await update_black_market_message(interaction.client)
    await send_log(
        guild=interaction.guild,
        title="🕶️ Покупка на чёрном рынке",
        description=(
            f"**Игрок:** {interaction.user.mention} (`{char_row[0]}`, Слот"
            f" {slot})\n**Товар:** `{name}` x{qty}\n**Списано:**"
            f" {format_shards(price)}\n**Остаток:** {format_shards(new_shards)}"
        ),
        color=discord.Color.dark_purple(),
    )


class BlackMarketItemSelect(discord.ui.Select):

  def __init__(self, items: list[tuple]):
    options = [
        discord.SelectOption(
            label=f"[{i[0]}] {i[1]}"[:100],
            description=f"{i[3]} осколков | x{i[4]}"[:100],
            value=str(i[0]),
        )
        for i in items[:25]
    ]
    super().__init__(
        placeholder="Выберите товар чёрного рынка...",
        custom_id="select_black_market_item",
        disabled=not items,
        options=options,
    )

  async def callback(self, interaction: discord.Interaction):
    item_id = int(self.values[0])
    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT id, name, description, price_shards, quantity, stock FROM"
          " black_market_items WHERE id = ? AND active = 1",
          (item_id,),
      ) as cur:
        item = await cur.fetchone()
      async with db.execute(
          "SELECT slot, name, shards FROM characters WHERE user_id = ? ORDER BY"
          " slot ASC",
          (interaction.user.id,),
      ) as cur:
        chars = await cur.fetchall()
    if not item:
      return await interaction.response.send_message(
          "❌ Товар недоступен.", ephemeral=True
      )
    if not chars:
      return await interaction.response.send_message(
          "❌ У вас нет зарегистрированных персонажей.", ephemeral=True
      )
    view = discord.ui.View(timeout=60)
    view.add_item(BlackMarketSlotSelect(item, chars))
    await interaction.response.send_message(
        f"Товар: **{item[1]}** ({format_shards(item[3])}). Выберите слот:",
        view=view,
        ephemeral=True,
    )


class BlackMarketView(discord.ui.View):

  def __init__(self, items: Optional[list[tuple]] = None):
    super().__init__(timeout=None)
    if items:
      self.add_item(BlackMarketItemSelect(items))
    else:
      self.add_item(
          discord.ui.Select(
              placeholder="Ассортимент обновляется...",
              options=[discord.SelectOption(label="Нет товаров", value="empty")],
              disabled=True,
              custom_id="select_black_market_item_empty",
          )
      )

  @discord.ui.button(
      label="Обновить витрину",
      style=discord.ButtonStyle.secondary,
      emoji="🔄",
      custom_id="btn_bm_refresh",
  )
  async def refresh_bm(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT id, name, description, price_shards, quantity, stock FROM"
          " black_market_items WHERE active = 1 ORDER BY id ASC"
      ) as cur:
        items = await cur.fetchall()
    await interaction.response.edit_message(
        embed=await build_black_market_embed(), view=BlackMarketView(items)
    )


async def _spend_user_tokens(
    db: aiosqlite.Connection, user_id: int, price: int
) -> tuple[bool, int]:
  """Атомарно проверяет баланс жетонов и списывает цену. Возвращает (успех, остаток)."""
  async with db.execute(
      "SELECT tokens FROM user_levels WHERE user_id = ?", (user_id,)
  ) as cur:
    row = await cur.fetchone()
  current_tokens = row[0] if row else 0
  if current_tokens < price:
    return False, current_tokens

  new_tokens = current_tokens - price
  await db.execute(
      """INSERT INTO user_levels (user_id, tokens)
         VALUES (?, ?)
         ON CONFLICT(user_id) DO UPDATE SET
             tokens = excluded.tokens""",
      (user_id, new_tokens),
  )
  return True, new_tokens


class ShopRequestModal(discord.ui.Modal):

  def __init__(
      self,
      item: dict,
      slot_label: Optional[str] = None,
      slot_num: Optional[int] = None,
  ):
    is_revive = item.get("mode") == "revive_request"
    modal_title = (
        "Обоснование воскрешения"
        if is_revive
        else f"Заявка: {item['name'][:32]}"
    )
    super().__init__(title=modal_title[:45])
    self.item = item
    self.slot_label = slot_label
    self.slot_num = slot_num

    field_label = (
        "Обоснование для ГМа"
        if is_revive
        else "Пожелания / детали заявки для ГМа"
    )
    field_placeholder = (
        "Зачем воскрешать персонажа (дальше обсудим лично)..."
        if is_revive
        else (
            "Опишите желаемый предмет, персонажа, детали сцены или уточнения..."
        )
    )

    self.details = discord.ui.TextInput(
        label=field_label[:45],
        placeholder=field_placeholder[:100],
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=1000,
    )
    self.add_item(self.details)

  async def on_submit(self, interaction: discord.Interaction):
    price = self.item["price"]
    detail_text = self.details.value.strip()
    is_revive = self.item.get("mode") == "revive_request"

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      ok, rem_tokens = await _spend_user_tokens(db, interaction.user.id, price)
      if not ok:
        await db.rollback()
        return await interaction.response.send_message(
            f"❌ Недостаточно жетонов уровня. Нужно `{price}`, у вас `{rem_tokens}`.",
            ephemeral=True,
        )
      await db.commit()

    slot_line = (
        f"**Выбранный слот:** {self.slot_label}\n"
        if self.slot_label
        else ""
    )
    details_heading = (
        "**Обоснование целесообразности воскрешения:**"
        if is_revive
        else "**Пожелания / детали заявки:**"
    )
    user_reply = (
        f"✅ Покупка **«{self.item['name']}»** оформлена! Списано `{price}`"
        f" жетонов (остаток: `{rem_tokens}`).\nОбоснование передано ГМам в"
        " админ-чат; дальнейший процесс воскрешения обсуждается лично."
        if is_revive
        else (
            f"✅ Покупка **«{self.item['name']}»** оформлена! Списано `{price}`"
            f" жетонов (остаток: `{rem_tokens}`).\nЗаявка передана ГМам в"
            " админ-чат."
        )
    )
    await interaction.response.send_message(user_reply, ephemeral=True)
    await send_admin_notification(
        guild=interaction.guild,
        title="🎟️ Новая покупка из магазина жетонов",
        description=(
            f"**Игрок:** {interaction.user.mention} (`{interaction.user.id}`)\n"
            f"**Позиция:** **{self.item['name']}** (`{price}` жетонов)\n"
            f"{slot_line}"
            f"**Остаток жетонов игрока:** `{rem_tokens}`\n"
            f"{details_heading}\n{detail_text}"
        ),
        color=discord.Color.gold(),
        ping_gm=True,
    )


class ShopSlotSelect(discord.ui.Select):

  def __init__(self, item: dict, slot_options: list[tuple[int, str, str]]):
    self.item = item
    options = [
        discord.SelectOption(
            label=label[:100],
            description=desc[:100],
            value=str(slot_num),
        )
        for slot_num, label, desc in slot_options
    ]
    super().__init__(
        placeholder="Выберите слот персонажа...",
        options=options,
    )

  async def callback(self, interaction: discord.Interaction):
    chosen_slot = int(self.values[0])
    chosen_label = next(
        (opt.label for opt in self.options if opt.value == str(chosen_slot)),
        f"Слот {chosen_slot}",
    )

    if self.item["mode"] == "slot_boost":
      price = self.item["price"]
      now_str = datetime.now().strftime("%d.%m.%Y")
      async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute(
            "SELECT 1 FROM characters WHERE user_id = ? AND slot = ?",
            (interaction.user.id, chosen_slot),
        ) as cur:
          if await cur.fetchone():
            await db.rollback()
            return await interaction.response.send_message(
                f"❌ Слот {chosen_slot} уже занят персонажем. Выберите свободный слот.",
                ephemeral=True,
            )

        async with db.execute(
            "SELECT 1 FROM pending_slot_boosts WHERE user_id = ? AND slot = ?",
            (interaction.user.id, chosen_slot),
        ) as cur:
          if await cur.fetchone():
            await db.rollback()
            return await interaction.response.send_message(
                f"❌ На слот {chosen_slot} уже активирован стартовый буст.",
                ephemeral=True,
            )

        ok, rem_tokens = await _spend_user_tokens(
            db, interaction.user.id, price
        )
        if not ok:
          await db.rollback()
          return await interaction.response.send_message(
              f"❌ Недостаточно жетонов уровня. Нужно `{price}`, у вас `{rem_tokens}`.",
              ephemeral=True,
          )

        await db.execute(
            "INSERT INTO pending_slot_boosts (user_id, slot, lumens, created_at)"
            " VALUES (?, ?, ?, ?)",
            (interaction.user.id, chosen_slot, SLOT_BOOST_LUMENS, now_str),
        )
        await db.commit()

      await interaction.response.send_message(
          f"✅ **Стартовый буст** куплен для **Слота {chosen_slot}**! Списано"
          f" `{price}` жетонов (остаток: `{rem_tokens}`).\n"
          f"Когда в этом слоте появится одобренный персонаж, ему автоматически"
          f" начислятся **{SLOT_BOOST_LUMENS} люменов**, а также будут учтены"
          " начальные связи в Центральном городе и случайный стартовый набор"
          f" припасов в таверне «Очаг» (<#{TAVERN_THREAD_ID}>).",
          ephemeral=True,
      )
      await send_admin_notification(
          guild=interaction.guild,
          title="🎟️ Куплен стартовый буст слота",
          description=(
              f"**Игрок:** {interaction.user.mention} (`{interaction.user.id}`)\n"
              f"**Слот:** `Слот {chosen_slot}` (свободный)\n"
              f"**Цена:** `{price}` жетонов (остаток: `{rem_tokens}`)\n"
              f"**Бонус при регистрации:** `{SLOT_BOOST_LUMENS}` люменов +"
              f" связи в городе + припасы в <#{TAVERN_THREAD_ID}>"
          ),
          color=discord.Color.gold(),
          ping_gm=True,
      )
      return

    await interaction.response.send_modal(
        ShopRequestModal(
            item=self.item, slot_label=chosen_label, slot_num=chosen_slot
        )
    )


class ShopItemSelect(discord.ui.Select):

  def __init__(self):
    options = [
        discord.SelectOption(
            label=f"[{item['price']} 🎟️] {item['name']}"[:100],
            description=item["short_desc"][:100],
            value=item["id"],
        )
        for item in TOKEN_SHOP_ITEMS
    ]
    super().__init__(
        placeholder="Выберите позицию в магазине жетонов...",
        options=options,
        custom_id="select_token_shop_item",
    )

  async def callback(self, interaction: discord.Interaction):
    item = SHOP_ITEMS_BY_ID.get(self.values[0])
    if not item:
      return await interaction.response.send_message(
          "❌ Товар не найден.", ephemeral=True
      )

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT tokens FROM user_levels WHERE user_id = ?",
          (interaction.user.id,),
      ) as cur:
        row = await cur.fetchone()
      user_tokens = row[0] if row else 0

      async with db.execute(
          "SELECT slot, name, race FROM characters WHERE user_id = ? ORDER BY"
          " slot ASC",
          (interaction.user.id,),
      ) as cur:
        chars = await cur.fetchall()

      async with db.execute(
          "SELECT slot FROM pending_slot_boosts WHERE user_id = ?",
          (interaction.user.id,),
      ) as cur:
        boosted_slots = {r[0] for r in await cur.fetchall()}

    if user_tokens < item["price"]:
      return await interaction.response.send_message(
          f"❌ Недостаточно жетонов для **«{item['name']}»**: нужно"
          f" `{item['price']}`, ваш баланс — `{user_tokens}`.",
          ephemeral=True,
      )

    if item["mode"] == "remove_hardcore_plus":
      member = (
          interaction.guild.get_member(interaction.user.id)
          if interaction.guild
          else None
      )
      hc_plus_role = (
          interaction.guild.get_role(HARDCORE_PLUS_ROLE_ID)
          if interaction.guild
          else None
      )
      if not member or not hc_plus_role or hc_plus_role not in member.roles:
        return await interaction.response.send_message(
            "❌ На вашем профиле нет роли **«Хардкор+»**. Жетоны не списаны.",
            ephemeral=True,
        )

      try:
        await member.remove_roles(
            hc_plus_role, reason="Снятие роли Хардкор+ за жетоны уровня"
        )
      except discord.Forbidden:
        return await interaction.response.send_message(
            "❌ У бота недостаточно прав для снятия роли **«Хардкор+»**. Жетоны"
            " не списаны.",
            ephemeral=True,
        )

      async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")
        ok, rem_tokens = await _spend_user_tokens(
            db, interaction.user.id, item["price"]
        )
        if not ok:
          await db.rollback()
          return await interaction.response.send_message(
              f"❌ Недостаточно жетонов уровня. Нужно `{item['price']}`, у вас"
              f" `{rem_tokens}`.",
              ephemeral=True,
          )
        await db.commit()

      await interaction.response.send_message(
          f"✅ Роль {hc_plus_role.mention} успешно снята! Списано"
          f" `{item['price']}` жетонов (остаток: `{rem_tokens}`).",
          ephemeral=True,
      )
      await send_admin_notification(
          guild=interaction.guild,
          title="🎟️ Снята роль «Хардкор+» за жетоны",
          description=(
              f"**Игрок:** {interaction.user.mention} (`{interaction.user.id}`)\n"
              f"**Позиция:** **{item['name']}** (`{item['price']}` жетонов)\n"
              f"**Остаток жетонов игрока:** `{rem_tokens}`"
          ),
          color=discord.Color.gold(),
          ping_gm=True,
      )
      return

    if item["mode"] == "slot_boost":
      taken_slots = {c[0] for c in chars}
      free_slots = [
          (s, f"Слот {s} (свободный)", "Начислить буст при появлении персонажа")
          for s in [1, 2, 3]
          if s not in taken_slots and s not in boosted_slots
      ]
      if not free_slots:
        return await interaction.response.send_message(
            "❌ У вас нет свободных слотов без активного буста (лимит слотов — 3).",
            ephemeral=True,
        )
      view = discord.ui.View(timeout=60)
      view.add_item(ShopSlotSelect(item, free_slots))
      return await interaction.response.send_message(
          f"Ваш баланс: `{user_tokens}` жетонов. Выберите свободный слот для"
          f" **«{item['name']}»** (`{item['price']}` жетонов):",
          view=view,
          ephemeral=True,
      )

    if item["mode"] == "slot_gm_request":
      if not chars:
        return await interaction.response.send_message(
            "❌ Для этой позиции нужен хотя бы один зарегистрированный персонаж.",
            ephemeral=True,
        )
      slot_opts = [
          (c[0], f"Слот {c[0]}: {c[1]}", f"Раса: {c[2]}") for c in chars
      ]
      view = discord.ui.View(timeout=60)
      view.add_item(ShopSlotSelect(item, slot_opts))
      return await interaction.response.send_message(
          f"Ваш баланс: `{user_tokens}` жетонов. Выберите персонажа для"
          f" **«{item['name']}»** (`{item['price']}` жетонов):",
          view=view,
          ephemeral=True,
      )

    await interaction.response.send_modal(ShopRequestModal(item=item))


class ShopControlView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.add_item(ShopItemSelect())

  @discord.ui.button(
      label="Мой баланс",
      style=discord.ButtonStyle.secondary,
      emoji="🎟️",
      custom_id="btn_shop_my_balance",
  )
  async def check_balance(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT tokens, level FROM user_levels WHERE user_id = ?",
          (interaction.user.id,),
      ) as cur:
        row = await cur.fetchone()
      async with db.execute(
          "SELECT slot, lumens FROM pending_slot_boosts WHERE user_id = ?"
          " ORDER BY slot ASC",
          (interaction.user.id,),
      ) as cur:
        boosts = await cur.fetchall()

    tokens = row[0] if row else 0
    lvl = row[1] if row else 0
    boost_text = (
        "\n• Забронированные слоты под буст: "
        + ", ".join(f"Слот {s} ({lum} люменов)" for s, lum in boosts)
        if boosts
        else ""
    )
    await interaction.response.send_message(
        f"🎟️ **Ваш баланс жетонов:** `{tokens}` *(Текущий уровень:"
        f" `{lvl}`)*{boost_text}",
        ephemeral=True,
    )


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
            description=(
                "Устройство подземного мира, пробуждение из статуй и история"
            ),
            emoji="🌍",
            value="world_general",
        ),
        discord.SelectOption(
            label="Регионы мира",
            description=(
                "Пещерная пустошь, Свалка, Затопленные пещеры, Рудные пути,"
                " Дикая зона"
            ),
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
            description=(
                "Уровни развития (0-3), основные и второстепенные навыки"
            ),
            emoji="📈",
            value="faq_skills",
        ),
        discord.SelectOption(
            label="Роли Хардкор и Хардкор+",
            description=(
                "Условия разрешения на убийство персонажей и правила ролей"
            ),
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
            description=menu_desc[:100],
        )
        for role_id, name, emoji, menu_desc, _ in AUTOROLES_DATA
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
        for role_id, _, _, _, _ in AUTOROLES_DATA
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
    boost_note = ""
    applied_boost_lumens = 0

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

      async with db.execute(
          "SELECT id, lumens FROM pending_slot_boosts WHERE user_id = ? AND"
          " slot = ?",
          (self.target_user.id, free_slot),
      ) as cur:
        boost_row = await cur.fetchone()

      notes_val = self.char_notes.value.strip() or "Отсутствуют"
      if boost_row:
        applied_boost_lumens = boost_row[1]
        boost_note = (
            f"\n🎟️ **Применён стартовый буст слота:** +{applied_boost_lumens}"
            f" люменов, начальные связи в Центральном городе и припасы в"
            f" таверне «Очаг» (<#{TAVERN_THREAD_ID}>)."
        )
        if notes_val == "Отсутствуют":
          notes_val = (
              "Стартовый буст: связи в Центральном городе, припасы в таверне"
              " «Очаг»"
          )
        else:
          notes_val = (
              f"{notes_val} | Буст: связи в Центральном городе, припасы в"
              " таверне «Очаг»"
          )
        await db.execute(
            "DELETE FROM pending_slot_boosts WHERE id = ?", (boost_row[0],)
        )

      await db.execute(
          """INSERT INTO characters (user_id, slot, name, age, race, lumens, shards, notes)
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
          (
              self.target_user.id,
              free_slot,
              self.char_name.value.strip(),
              self.char_age.value.strip(),
              self.char_race.value.strip(),
              applied_boost_lumens,
              notes_val[:300],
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
            f" {self.char_race.value.strip()}\n✨ **Баланс:**"
            f" {format_lumens(applied_boost_lumens)} • {format_shards(0)}\n📝 **Заметки:**"
            f" {notes_val[:300]}{boost_note}{role_msg}"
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
            + (
                f"\n**Стартовый буст:** `+{applied_boost_lumens}` люменов"
                if applied_boost_lumens
                else ""
            )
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
    if not interaction.guild or not interaction.channel:
      return await interaction.response.send_message(
          "❌ Не удалось определить сервер или канал тикета.", ephemeral=True
      )

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT user_id FROM tickets WHERE channel_id = ?",
          (interaction.channel_id,),
      ) as cur:
        row = await cur.fetchone()

    if not row:
      return await interaction.response.send_message(
          "❌ Этот тикет не найден в базе данных.", ephemeral=True
      )

    is_owner = interaction.user.id == row[0]
    if not is_owner and not await ensure_gm_or_staff(interaction):
      return

    await interaction.response.send_message(
        "Тикет будет удалён через 5 секунд...", ephemeral=is_owner
    )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "DELETE FROM tickets WHERE channel_id = ? AND user_id = ?",
          (interaction.channel_id, row[0]),
      )
      await db.commit()

    await asyncio.sleep(5)

    bot_client = interaction.client
    try:
      await interaction.channel.delete()
    except discord.NotFound:
      pass
    except discord.Forbidden:
      if not interaction.response.is_done():
        await interaction.response.send_message(
            "❌ У бота недостаточно прав для удаления канала.", ephemeral=True
        )
      return
    except discord.HTTPException:
      return

    await update_panel_message(bot_client)


class OpenTicketView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)
    self.user_locks: dict[int, asyncio.Lock] = {}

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
    if guild is None:
      return await interaction.response.send_message(
          "❌ Создать тикет можно только на сервере.", ephemeral=True
      )

    await interaction.response.defer(ephemeral=True)

    user_id = interaction.user.id
    lock = self.user_locks.setdefault(user_id, asyncio.Lock())

    async with lock:
      category = guild.get_channel(TICKET_CATEGORY_ID)
      if not isinstance(category, discord.CategoryChannel):
        return await interaction.followup.send(
            "❌ Категория для тикетов не найдена. Обратитесь к администрации.",
            ephemeral=True,
        )

      curator_role = (
          guild.get_role(CURATOR_ROLE_ID) if CURATOR_ROLE_ID else None
      )

      async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(
            "SELECT channel_id FROM tickets WHERE user_id = ?",
            (user_id,),
        ) as cursor:
          existing = await cursor.fetchone()

      if existing:
        existing_channel = guild.get_channel(existing[0])
        if existing_channel:
          return await interaction.followup.send(
              f"У вас уже открыт тикет: {existing_channel.mention}",
              ephemeral=True,
          )

        async with aiosqlite.connect(DB_NAME) as db:
          await db.execute(
              "DELETE FROM tickets WHERE user_id = ? AND channel_id = ?",
              (user_id, existing[0]),
          )
          await db.commit()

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
      try:
        ticket_channel = await guild.create_text_channel(
            name=channel_name, category=category, overwrites=overwrites
        )
      except discord.Forbidden:
        return await interaction.followup.send(
            "❌ У бота недостаточно прав для создания тикета.", ephemeral=True
        )
      except discord.HTTPException:
        return await interaction.followup.send(
            "❌ Не удалось создать тикет. Попробуйте позже.", ephemeral=True
        )

      try:
        async with aiosqlite.connect(DB_NAME) as db:
          await db.execute(
              "INSERT INTO tickets (channel_id, user_id) VALUES (?, ?)",
              (ticket_channel.id, user_id),
          )
          await db.execute(
              "UPDATE stats SET total_tickets = total_tickets + 1 WHERE id = 1"
          )
          await db.commit()
      except Exception:
        try:
          await ticket_channel.delete(
              reason="Не удалось зарегистрировать тикет в базе"
          )
        except discord.HTTPException:
          pass
        return await interaction.followup.send(
            "❌ Не удалось зарегистрировать тикет. Попробуйте позже.",
            ephemeral=True,
        )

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
              f"{interaction.user.mention}"
              f" {curator_role.mention if curator_role else ''}"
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

      await interaction.followup.send(
          f"Ваш тикет создан: {ticket_channel.mention}", ephemeral=True
      )
      await update_panel_message(interaction.client)


class CharacterSelectMenu(discord.ui.Select):

  def __init__(self, characters, target_user: discord.User):
    self.target_user = target_user
    options = [
        discord.SelectOption(
            label=f"Слот {char[0]}: {char[1]}"[:100],
            description=(
                f"Раса: {char[3]} | {char[4]} люменов | {char[5]} осколков"
            )[:100],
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
            description=f"{LUMENS_EMOJI} {q[3]} | Предмет: {q[4] or 'нет'}"[:95],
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
      if not q or (q[0] or "").strip().lower() != "open":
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
          " quests WHERE LOWER(TRIM(status)) = 'open' ORDER BY id ASC"
      ) as cur:
        open_quests = await cur.fetchall()

      async with db.execute(
          "SELECT COUNT(*) FROM quests WHERE LOWER(TRIM(status)) = 'in_progress'"
      ) as cur:
        in_progress_count = (await cur.fetchone())[0]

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
      msg = "ℹ️ На доске сейчас нет открытых контрактов."
      if in_progress_count:
        msg += (
            f" Сейчас в работе: `{in_progress_count}`"
            " (они отображаются на доске жёлтым статусом)."
        )
      return await interaction.response.send_message(msg, ephemeral=True)

    view = discord.ui.View(timeout=60)
    view.add_item(TakeQuestSelect(open_quests, user_chars))
    await interaction.response.send_message(
        "Выберите контракт, который хотите взять:", view=view, ephemeral=True
    )