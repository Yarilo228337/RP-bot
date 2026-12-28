from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import AUTOROLES_DATA, DB_NAME
from database import (
    build_black_market_embed,
    build_board_embed,
    build_shop_embed,
    create_panel_embed,
    ensure_admin,
    format_shards,
    get_stats,
    send_log,
)
from texts import WELCOME_PANEL_TEXT
from views import (
    AutoRoleControlView,
    BlackMarketView,
    FAQControlView,
    LoreControlView,
    NewsModal,
    OpenTicketView,
    QuestBoardView,
    RulesControlView,
    ShopControlView,
    update_black_market_message,
)


def build_autoroles_description() -> str:
  lines = [
      "Выберите интересующие вас роли в выпадающем меню ниже!\n",
      "• Вы можете выбрать как одну, так и несколько ролей одновременно.",
      "• Повторный выбор роли снимет её с вашего профиля.",
      "• Кнопка **«Сбросить роли»** снимет с вас все роли из этого списка.\n",
      "**Назначение ролей:**",
  ]
  for role_id, name, _, _, panel_desc in AUTOROLES_DATA:
    lines.append(f"• <@&{role_id}> (*{name}*) — {panel_desc}")
  return "\n".join(lines)


class AdminPanelsCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="setup_rules",
      description="Отправить интерактивную панель правил и приветствия в канал",
  )
  async def setup_rules(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="👋 Приветствие",
        description=WELCOME_PANEL_TEXT,
        color=discord.Color.dark_purple(),
    )
    embed.set_footer(text="На глубине ⋅ Информация")

    await interaction.channel.send(embed=embed, view=RulesControlView())
    await interaction.followup.send(
        "✅ Панель правил успешно отправлена в канал!", ephemeral=True
    )

  @app_commands.command(
      name="setup_lore",
      description="Отправить интерактивную панель лора в текущий канал",
  )
  async def setup_lore(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="📖 Лор Проекта",
        description=(
            "Добро пожаловать в архив знаний вселенной «На глубине»!\n\n"
            "Для просмотра интересующей вас информации выберите раздел в меню"
            " ниже."
        ),
        color=discord.Color.blue(),
    )
    embed.set_footer(text="На глубине ⋅ Лор")

    await interaction.channel.send(embed=embed, view=LoreControlView())
    await interaction.followup.send(
        "✅ Панель лора успешно отправлена в канал!", ephemeral=True
    )

  @app_commands.command(
      name="setup_faq",
      description="Отправить интерактивную панель механик (FAQ) в канал",
  )
  async def setup_faq(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="🧭 База знаний и механик проекта",
        description=(
            "В этом разделе вы можете подробно ознакомиться с ключевыми"
            " игровыми механиками проекта «На глубине».\n\n"
            "Выберите интересующий вас раздел в меню ниже, чтобы открыть"
            " подробное руководство."
        ),
        color=discord.Color.dark_theme(),
    )
    embed.set_footer(text="На глубине ⋅ Механики и правила")

    await interaction.channel.send(embed=embed, view=FAQControlView())
    await interaction.followup.send(
        "✅ Панель FAQ успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="setup_autoroles",
      description="Отправить интерактивную панель авторолей в текущий канал",
  )
  async def setup_autoroles(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="🎭 Выбор ролей сервера",
        description=build_autoroles_description(),
        color=0x2B2D31,
    )
    embed.set_footer(text="На глубине ⋅ Автороли")

    await interaction.channel.send(embed=embed, view=AutoRoleControlView())
    await interaction.followup.send(
        "✅ Панель авторолей успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="setup_shop",
      description=(
          "Отправить интерактивную панель магазина жетонов уровня в текущий"
          " канал"
      ),
  )
  async def setup_shop(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    embed = build_shop_embed()
    await interaction.channel.send(embed=embed, view=ShopControlView())
    await interaction.followup.send(
        "✅ Панель магазина жетонов уровня успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="setup_tickets",
      description="Отправить панель создания персонажа в канал",
  )
  async def setup_tickets(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    total, pending, _, _, _, _, _, _ = await get_stats()
    embed = create_panel_embed(total, pending)
    msg = await interaction.channel.send(embed=embed, view=OpenTicketView())

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "UPDATE stats SET panel_channel_id = ?, panel_message_id = ? WHERE id ="
          " 1",
          (interaction.channel.id, msg.id),
      )
      await db.commit()
    await interaction.followup.send(
        "Панель создания персонажей успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="setup_board",
      description="Отправить интерактивную доску квестов в текущий канал",
  )
  async def setup_board(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    embed = await build_board_embed()
    msg = await interaction.channel.send(embed=embed, view=QuestBoardView())

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "UPDATE stats SET board_channel_id = ?, board_message_id = ? WHERE id ="
          " 1",
          (interaction.channel.id, msg.id),
      )
      await db.commit()
    await interaction.followup.send(
        "Доска контрактов успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="setup_black_market",
      description="Отправить витрину Чёрного рынка в текущий канал",
  )
  async def setup_black_market(self, interaction: discord.Interaction):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT id, name, description, price_shards, quantity, stock FROM"
          " black_market_items WHERE active = 1 ORDER BY id ASC"
      ) as cur:
        items = await cur.fetchall()

    embed = await build_black_market_embed()
    msg = await interaction.channel.send(
        embed=embed, view=BlackMarketView(items)
    )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          "UPDATE stats SET bm_channel_id = ?, bm_message_id = ? WHERE id = 1",
          (interaction.channel.id, msg.id),
      )
      await db.commit()

    await interaction.followup.send(
        "✅ Витрина Чёрного рынка успешно выставлена!", ephemeral=True
    )

  @app_commands.command(
      name="bm_add",
      description="Добавить товар на Чёрный рынок (для администрации)",
  )
  @app_commands.rename(
      name="название",
      description="описание",
      price_shards="цена_осколки",
      quantity="количество",
      stock="остаток",
  )
  @app_commands.describe(
      name="Название товара",
      description="Краткое описание товара",
      price_shards="Цена в осколках (> 0)",
      quantity="Количество штук в одной покупке (по умолчанию 1)",
      stock="Лимит штук на витрине (-1 для бесконечного)",
  )
  async def bm_add(
      self,
      interaction: discord.Interaction,
      name: str,
      description: str,
      price_shards: int,
      quantity: int = 1,
      stock: int = -1,
  ):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)
    if price_shards <= 0 or quantity <= 0:
      return await interaction.followup.send(
          "❌ Цена и количество должны быть больше нуля.", ephemeral=True
      )

    async with aiosqlite.connect(DB_NAME) as db:
      cur = await db.execute(
          "INSERT INTO black_market_items (name, description, price_shards,"
          " quantity, stock, active) VALUES (?, ?, ?, ?, ?, 1)",
          (name.strip(), description.strip(), price_shards, quantity, stock),
      )
      item_id = cur.lastrowid
      await db.commit()

    await update_black_market_message(self.bot)
    stock_txt = "∞" if stock < 0 else str(stock)
    await interaction.followup.send(
        f"✅ Товар `[{item_id}]` **{name.strip()}** x{quantity} добавлен на"
        f" Чёрный рынок ({format_shards(price_shards)}, остаток: `{stock_txt}`).",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="🕶️ Добавлен товар на Чёрный рынок",
        description=(
            f"**Администратор:** {interaction.user.mention}\n**Товар:**"
            f" `[{item_id}] {name.strip()}` x{quantity}\n**Цена:**"
            f" {format_shards(price_shards)}\n**Остаток:** `{stock_txt}`"
        ),
        color=discord.Color.dark_purple(),
    )

  @app_commands.command(
      name="bm_toggle",
      description="Включить или скрыть товар Чёрного рынка по ID",
  )
  @app_commands.rename(item_id="ид_товара", active="активен")
  async def bm_toggle(
      self, interaction: discord.Interaction, item_id: int, active: bool
  ):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    async with aiosqlite.connect(DB_NAME) as db:
      cur = await db.execute(
          "UPDATE black_market_items SET active = ? WHERE id = ?",
          (1 if active else 0, item_id),
      )
      await db.commit()
      if cur.rowcount == 0:
        return await interaction.followup.send(
            f"❌ Товар с ID `{item_id}` не найден.", ephemeral=True
        )

    await update_black_market_message(self.bot)
    state_txt = "активен" if active else "скрыт"
    await interaction.followup.send(
        f"✅ Товар `[{item_id}]` теперь **{state_txt}**.", ephemeral=True
    )

  @app_commands.command(
      name="bm_remove",
      description="Удалить товар Чёрного рынка по ID",
  )
  @app_commands.rename(item_id="ид_товара")
  async def bm_remove(self, interaction: discord.Interaction, item_id: int):
    if not await ensure_admin(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    async with aiosqlite.connect(DB_NAME) as db:
      cur = await db.execute(
          "DELETE FROM black_market_items WHERE id = ?", (item_id,)
      )
      await db.commit()
      if cur.rowcount == 0:
        return await interaction.followup.send(
            f"❌ Товар с ID `{item_id}` не найден.", ephemeral=True
        )

    await update_black_market_message(self.bot)
    await interaction.followup.send(
        f"🗑️ Товар `[{item_id}]` удалён с Чёрного рынка.", ephemeral=True
    )

  @app_commands.command(
      name="news",
      description=(
          "Опубликовать красиво оформленную новость (только для администрации)"
      ),
  )
  @app_commands.rename(
      channel="канал",
      ping_everyone="пинг_всех",
      ping_role="пинг_роли",
      image="картинка",
  )
  @app_commands.describe(
      channel="Канал для публикации (по умолчанию — текущий)",
      ping_everyone="Упомянуть @everyone или @here",
      ping_role="Упомянуть конкретную роль (не обязательно)",
      image="Прикрепить баннер или изображение к новости (не обязательно)",
  )
  @app_commands.choices(
      ping_everyone=[
          app_commands.Choice(name="Без общего пинга", value="none"),
          app_commands.Choice(name="@everyone", value="@everyone"),
          app_commands.Choice(name="@here", value="@here"),
      ]
  )
  async def publish_news(
      self,
      interaction: discord.Interaction,
      channel: Optional[discord.TextChannel] = None,
      ping_everyone: Optional[app_commands.Choice[str]] = None,
      ping_role: Optional[discord.Role] = None,
      image: Optional[discord.Attachment] = None,
  ):
    if not await ensure_admin(interaction):
      return
    target_channel = channel or interaction.channel

    pings = []
    if ping_everyone and ping_everyone.value != "none":
      pings.append(ping_everyone.value)
    if ping_role:
      pings.append(ping_role.mention)
    ping_text = " ".join(pings)

    image_url = image.url if image else None

    await interaction.response.send_modal(
        NewsModal(
            target_channel=target_channel,
            ping_text=ping_text,
            image_url=image_url,
        )
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(AdminPanelsCog(bot))