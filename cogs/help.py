import discord
from discord import app_commands
from discord.ext import commands

from config import LEVEL_TOKEN_MILESTONE, LEVEL_TOKENS_PER_MILESTONE, TAVERN_THREAD_ID
from database import is_gm_or_staff_member


HELP_SECTIONS: dict[str, dict] = {
    "characters": {
        "label": "Персонажи и инвентарь",
        "emoji": "👤",
        "description": "Карточки, слоты 1–3, люмены, достижения и предметы",
        "staff_only": False,
        "commands": [
            (
                "/character (или команда профиля)",
                "Открывает карточку персонажа выбранного слота (1–3): возраст, расу, баланс люменов, достижения, активные квесты, инвентарь и заметки.",
            ),
            (
                "Создание анкеты (панель тикетов)",
                "Открывает обращение на создание персонажа. Лимит — до 3 слотов на аккаунт.",
            ),
            (
                "Переводы и предметы",
                "Работа с люменами и предметами в инвентаре привязанного слота (сверяйте точное имя команды в вашем коге персонажей).",
            ),
        ],
    },
    "quests": {
        "label": "Квесты и контракты",
        "emoji": "📜",
        "description": "Доска поручений, взятие и сдача заданий",
        "staff_only": False,
        "commands": [
            (
                "Доска квестов",
                "Показывает открытые контракты и задания на руках у персонажей с наградами в люменах или предметах.",
            ),
            (
                "Взять / сдать контракт",
                "Закрепляет доступное задание за слотом персонажа и фиксирует выполнение (точное имя команды — в коге квестов).",
            ),
        ],
    },
    "levels": {
        "label": "Уровни и жетоны",
        "emoji": "🎟️",
        "description": "Опыт за посты, ранги и магазин жетонов",
        "staff_only": False,
        "commands": [
            (
                "/rank (или команда уровня)",
                "Показывает текущий уровень, шкалу опыта, число РП-постов, символов и баланс жетонов.",
            ),
            (
                f"Магазин жетонов (Таверна: {TAVERN_THREAD_ID})",
                f"Каждые {LEVEL_TOKEN_MILESTONE} уровней начисляется {LEVEL_TOKENS_PER_MILESTONE} жетона уровня. Опыт при покупках не сбрасывается.",
            ),
        ],
    },
    "staff": {
        "label": "ГМам и администрации",
        "emoji": "🛠️",
        "description": "Восстановление карточек, панели и логирование",
        "staff_only": True,
        "commands": [
            (
                "/character_restore",
                "Вручную создаёт или перезаписывает персонажа в слоте 1–3 (имя, возраст, раса, люмены, заметки, опционально стартовый предмет).",
            ),
            (
                "Панели и начисления",
                "Управление панелью тикетов, доской квестов, выдачей наград и отправкой уведомлений в админ-чат.",
            ),
        ],
    },
}


def build_help_embed(section_key: str, member: discord.abc.User) -> discord.Embed:
  section = HELP_SECTIONS.get(section_key, HELP_SECTIONS["characters"])
  embed = discord.Embed(
      title=f"{section['emoji']} Справка: {section['label']}",
      description=section["description"],
      color=(
          discord.Color.gold()
          if section_key != "staff"
          else discord.Color.orange()
      ),
  )

  for cmd_name, cmd_desc in section["commands"]:
    embed.add_field(name=cmd_name, value=cmd_desc, inline=False)

  embed.set_footer(text="На глубине ⋅ Выберите раздел в меню ниже")
  if isinstance(member, discord.Member):
    embed.set_author(
        name=member.display_name, icon_url=member.display_avatar.url
    )
  return embed


class HelpSelect(discord.ui.Select):

  def __init__(self, is_staff: bool):
    options = [
        discord.SelectOption(
            label=data["label"],
            value=key,
            emoji=data["emoji"],
            description=data["description"][:100],
        )
        for key, data in HELP_SECTIONS.items()
        if not data["staff_only"] or is_staff
    ]
    super().__init__(
        placeholder="Выберите раздел команд...",
        min_values=1,
        max_values=1,
        options=options,
    )

  async def callback(self, interaction: discord.Interaction):
    is_staff = is_gm_or_staff_member(interaction.user)
    chosen = self.values[0]
    if HELP_SECTIONS.get(chosen, {}).get("staff_only") and not is_staff:
      await interaction.response.send_message(
          "❌ Этот раздел доступен только ГМам и администрации.",
          ephemeral=True,
      )
      return

    embed = build_help_embed(chosen, interaction.user)
    await interaction.response.edit_message(embed=embed, view=self.view)


class HelpView(discord.ui.View):

  def __init__(self, is_staff: bool, timeout: float = 180):
    super().__init__(timeout=timeout)
    self.add_item(HelpSelect(is_staff=is_staff))


class HelpCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="help",
      description="Список доступных команд и разделов бота «На глубине»",
  )
  async def help_command(self, interaction: discord.Interaction):
    is_staff = is_gm_or_staff_member(interaction.user)
    embed = build_help_embed("characters", interaction.user)
    view = HelpView(is_staff=is_staff)
    await interaction.response.send_message(
        embed=embed, view=view, ephemeral=True
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(HelpCog(bot))