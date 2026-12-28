from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import AUTOROLES_DATA, DB_NAME
from database import (
    build_board_embed,
    build_shop_embed,
    create_panel_embed,
    ensure_admin,
    get_stats,
)
from texts import WELCOME_PANEL_TEXT
from views import (
    AutoRoleControlView,
    FAQControlView,
    LoreControlView,
    NewsModal,
    OpenTicketView,
    QuestBoardView,
    RulesControlView,
    ShopControlView,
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
    total, pending, _, _, _, _ = await get_stats()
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