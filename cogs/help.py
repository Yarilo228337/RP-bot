import discord
from discord import app_commands
from discord.ext import commands

from config import (
    LEVEL_TOKEN_MILESTONE,
    LEVEL_TOKENS_PER_MILESTONE,
    MIN_RP_POST_CHARS,
    SEASON_MONTHS,
    SEASON_PASS_TOTAL_TIERS,
    SHARDS_EMOJI,
    TAVERN_THREAD_ID,
)
from database import is_gm_or_staff_member


HELP_SECTIONS: dict[str, dict] = {
    "characters": {
        "label": "Персонажи и инвентарь",
        "emoji": "👤",
        "description": "Профиль, слоты 1–3, редактирование, удаление и передачи",
        "staff_only": False,
        "commands": [
            (
                "/profile [игрок]",
                "Показывает профиль игрока, слоты персонажей (1–3), баланс люменов и осколков, число достижений и интерактивный просмотр карточек.",
            ),
            (
                "/edit_character",
                "Редактирует поле персонажа (`name`, `age`, `race`, `notes`) в слоте 1–3. Своих — сам игрок; чужих — ГМ/персонал.",
            ),
            (
                "/delete_character",
                "Удаляет персонажа из слота 1–3 (вместе с инвентарём и достижениями, а квесты возвращает на доску). Своего — сам игрок; чужого — администрация.",
            ),
            (
                "/pay • /pay_shards",
                "Переводит люмены или осколки со своего слота (1–3) на слот другого персонажа (или своего второго слота).",
            ),
            (
                "/item_transfer",
                "Передаёт предмет из инвентаря своего слота (1–3) в слот другого персонажа.",
            ),
        ],
    },
    "quests": {
        "label": "Квесты и контракты",
        "emoji": "📜",
        "description": "Доска поручений и личные задания персонажей",
        "staff_only": False,
        "commands": [
            (
                "Доска квестов и карточки",
                "Открытые контракты выставляются на доску через панель; взятие и сдача отслеживаются в карточках и логах.",
            ),
            (
                "Награды за задания",
                "За выполнение контрактов и личных квестов начисляются люмены и/или предметы в инвентарь слота.",
            ),
        ],
    },
    "levels": {
        "label": "Уровни, жетоны и пропуск",
        "emoji": "🎟️",
        "description": (
            f"Опыт за РП-посты, топ сервера, магазин жетонов и сезонный"
            f" пропуск ({SEASON_PASS_TOTAL_TIERS} ступеней, 350 осколков,"
            f" сброс раз в {SEASON_MONTHS} мес.)"
        ),
        "staff_only": False,
        "commands": [
            (
                "/rank [игрок]",
                "Показывает уровень, место в топе, баланс жетонов, прогресс XP, сезонный пропуск, уровневые роли и статистику РП-постов.",
            ),
            (
                "/leaderboard",
                "Топ-10 участников сервера по опыту за RolePlay и уровню.",
            ),
            (
                "/pass",
                f"Открывает виджет сезонного пропуска ({SEASON_PASS_TOTAL_TIERS} фиксированных наград по 3 страницам, {SHARDS_EMOJI} осколки, прогресс-бары, клейм и кнопка «📖 Предметы»).",
            ),
            (
                "/pass_claim [ступень] [слот]",
                "Забирает награду достигнутой ступени пропуска (1–30); слот 1–3 нужен для осколков и предметов.",
            ),
            (
                f"Начисление XP и жетонов (Таверна: <#{TAVERN_THREAD_ID}>)",
                f"РП-посты от {MIN_RP_POST_CHARS} символов дают XP (склеиваются при дописывании). Каждые {LEVEL_TOKEN_MILESTONE} LVL = +{LEVEL_TOKENS_PER_MILESTONE} жетона уровня.",
            ),
        ],
    },
    "gm_economy": {
        "label": "ГМ: экономика и квесты",
        "emoji": "⚔️",
        "description": "Выдача предметов, люменов, осколков, достижений и квесты",
        "staff_only": True,
        "commands": [
            (
                "/item_give • /item_take",
                "Выдать или забрать предмет в инвентаре персонажа (слоты 1–3).",
            ),
            (
                "/lumens_add • /lumens_remove",
                "Начислить или списать люмены у персонажа (слоты 1–3).",
            ),
            (
                "/shards_add • /shards_remove",
                "Начислить или списать осколки у персонажа (слоты 1–3).",
            ),
            (
                "/achievement_add • /achievement_remove",
                "Выдать сюжетное достижение слоту 1–3 или удалить его по `ид_достижения`.",
            ),
            (
                "/quest_add",
                "Добавить открытый контракт на общую доску заданий.",
            ),
            (
                "/quest_give",
                "Выдать личный/спонтанный квест напрямую в карточку персонажа (слоты 1–3).",
            ),
            (
                "/quest_complete",
                "Завершить активный квест по `ид_квеста` и выдать люмены/предмет.",
            ),
            (
                "/quest_cancel • /quest_delete",
                "Снять квест с персонажа (вернуть на доску или удалить) либо удалить квест по ID.",
            ),
        ],
    },
    "staff_admin": {
        "label": "ГМ и админ: уровни и панели",
        "emoji": "🛠️",
        "description": "Восстановление анкет, XP/жетоны, чёрный рынок и панели",
        "staff_only": True,
        "commands": [
            (
                "/character_restore",
                "Вручную создать или перезаписать персонажа в слоте 1–3 (имя, возраст, раса, люмены, осколки, заметки, опционально стартовый предмет).",
            ),
            (
                "/tokens_add • /tokens_remove",
                "Начислить или списать жетоны уровня участнику с указанием причины.",
            ),
            (
                "/xp_add • /xp_remove • /level_set",
                "Начислить/списать XP или задать уровень (0–200) с пересчётом вех и синхронизацией ролей.",
            ),
            (
                "/bm_add • /bm_toggle • /bm_remove",
                "Добавить, скрыть/включить или удалить товар на Чёрном рынке.",
            ),
            (
                "/news",
                "Опубликовать новость через модальное окно (с выбором канала, пинга и картинки).",
            ),
            (
                "/setup_rules • /setup_lore • /setup_faq",
                "Выставить интерактивные панели правил, лора и FAQ.",
            ),
            (
                "/setup_autoroles • /setup_shop • /setup_black_market",
                "Выставить панели авторолей, магазина жетонов уровня и Чёрного рынка.",
            ),
            (
                "/setup_tickets • /setup_board",
                "Выставить панель создания персонажей и доску квестов (с сохранением ID сообщений в `stats`).",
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
          discord.Color.orange()
          if section["staff_only"]
          else discord.Color.gold()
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