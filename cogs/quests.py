import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DB_NAME
from database import (
    ensure_gm_or_staff,
    format_lumens,
    send_log,
)
from views import update_board_message


class QuestsCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="quest_add",
      description="Добавить открытый контракт на общую доску заданий (для ГМ)",
  )
  @app_commands.rename(
      title="название",
      description="описание",
      reward_lumens="люмены",
      reward_item="предмет",
  )
  @app_commands.describe(
      title="Название контракта",
      description="Суть задания и условия выполнения",
      reward_lumens="Награда в люменах (по умолчанию 0)",
      reward_item="Награда предметом (не обязательно)",
  )
  async def quest_add(
      self,
      interaction: discord.Interaction,
      title: str,
      description: str,
      reward_lumens: int = 0,
      reward_item: str = "",
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    if reward_lumens < 0:
      return await interaction.followup.send(
          "❌ Награда в люменах не может быть отрицательной.", ephemeral=True
      )

    clean_title = title.strip()
    clean_desc = description.strip()
    clean_item = reward_item.strip()
    if not clean_title or not clean_desc:
      return await interaction.followup.send(
          "❌ Название и описание контракта не могут быть пустыми.",
          ephemeral=True,
      )

    async with aiosqlite.connect(DB_NAME) as db:
      cur = await db.execute(
          """INSERT INTO quests (title, description, reward_lumens, reward_item, status, user_id, slot)
             VALUES (?, ?, ?, ?, 'open', 0, 0)""",
          (clean_title, clean_desc, reward_lumens, clean_item),
      )
      quest_id = cur.lastrowid
      await db.commit()

    await update_board_message(self.bot)

    rewards = []
    if reward_lumens > 0:
      rewards.append(format_lumens(reward_lumens))
    if clean_item:
      rewards.append(f"Предмет: `{clean_item}`")
    reward_text = ", ".join(rewards) if rewards else "Без награды"

    await interaction.followup.send(
        f"✅ Контракт `[{quest_id}]` **{clean_title}** добавлен на доску"
        f" заданий!\n• **Награда:** {reward_text}",
        ephemeral=True,
    )
    await send_log(
        guild=interaction.guild,
        title="📜 Добавлен контракт на доску",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n"
            f"**Контракт:** `[{quest_id}] {clean_title}`\n"
            f"**Описание:** {clean_desc}\n"
            f"**Награда:** `{reward_text}`"
        ),
        color=discord.Color.blue(),
    )

  @app_commands.command(
      name="quest_give",
      description=(
          "Выдать спонтанный или личный квест напрямую в карточку персонажа"
          " (для ГМ)"
      ),
  )
  @app_commands.rename(
      member="игрок",
      slot="слот",
      title="название",
      description="описание",
      reward_lumens="люмены",
      reward_item="предмет",
  )
  @app_commands.describe(
      member="Игрок, персонажу которого выдаётся квест",
      slot="Номер слота персонажа (1, 2 или 3)",
      title="Название задания",
      description="Суть задания или спонтанной задачи",
      reward_lumens="Награда в люменах (по умолчанию 0)",
      reward_item="Награда предметом (не обязательно)",
  )
  async def quest_give(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      title: str,
      description: str,
      reward_lumens: int = 0,
      reward_item: str = "",
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()

    if slot not in (1, 2, 3):
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )
    if reward_lumens < 0:
      return await interaction.followup.send(
          "❌ Награда в люменах не может быть отрицательной."
      )

    clean_title = title.strip()
    clean_desc = description.strip()
    clean_item = reward_item.strip()
    if not clean_title or not clean_desc:
      return await interaction.followup.send(
          "❌ Название и описание квеста не могут быть пустыми."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char_row = await cur.fetchone()

      if not char_row:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      char_name = char_row[0]
      cur = await db.execute(
          """INSERT INTO quests (title, description, reward_lumens, reward_item, status, user_id, slot)
             VALUES (?, ?, ?, ?, 'in_progress', ?, ?)""",
          (clean_title, clean_desc, reward_lumens, clean_item, member.id, slot),
      )
      quest_id = cur.lastrowid
      await db.commit()

    rewards = []
    if reward_lumens > 0:
      rewards.append(format_lumens(reward_lumens))
    if clean_item:
      rewards.append(f"Предмет: `{clean_item}`")
    reward_text = (
        ", ".join(rewards) if rewards else "На усмотрение ГМа / по сюжету"
    )

    embed = discord.Embed(
        title="🎯 Выдан личный квест",
        description=(
            f"**Игрок:** {member.mention}\n"
            f"**Персонаж:** **{char_name}** (Слот {slot})\n"
            f"**Задание:** `[{quest_id}]` **{clean_title}**\n"
            f"• {clean_desc}\n"
            f"• **Награда:** {reward_text}"
        ),
        color=discord.Color.gold(),
    )
    embed.set_footer(text=f"Выдал: {interaction.user.display_name}")
    await interaction.followup.send(content=member.mention, embed=embed)

    await send_log(
        guild=interaction.guild,
        title="🎯 Выдан личный квест персонажу",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n"
            f"**Игрок:** {member.mention} (`{member.id}`)\n"
            f"**Персонаж:** `{char_name}` (Слот {slot})\n"
            f"**Квест:** `[{quest_id}] {clean_title}`\n"
            f"**Награда:** `{reward_text}`"
        ),
        color=discord.Color.gold(),
    )

  @app_commands.command(
      name="quest_complete",
      description="Завершить квест по его ID и выдать награду персонажу (для ГМ)",
  )
  @app_commands.rename(quest_id="ид_квеста")
  @app_commands.describe(quest_id="ID квеста (указан в скобках [ID] в профиле или на доске)")
  async def quest_complete(
      self, interaction: discord.Interaction, quest_id: int
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT title, reward_lumens, reward_item, status, user_id, slot FROM"
          " quests WHERE id = ?",
          (quest_id,),
      ) as cur:
        q = await cur.fetchone()

      if not q:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Квест с ID `{quest_id}` не найден."
        )

      title, rew_lum, rew_item, status, user_id, slot = q
      if status == "completed":
        await db.rollback()
        return await interaction.followup.send(
            f"ℹ️ Квест `[{quest_id}]` **{title}** уже отмечен как выполненный."
        )
      if status != "in_progress" or not user_id or not slot:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Квест `[{quest_id}]` **{title}** сейчас не закреплён ни за одним"
            " персонажем."
        )

      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (user_id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Персонаж-исполнитель (Слот {slot} игрока <@{user_id}>) не"
            " найден в базе."
        )
      char_name = char[0]

      if rew_lum > 0:
        await db.execute(
            "UPDATE characters SET lumens = lumens + ? WHERE user_id = ? AND"
            " slot = ?",
            (rew_lum, user_id, slot),
        )

      if rew_item:
        async with db.execute(
            "SELECT id FROM inventory WHERE user_id = ? AND slot = ? AND"
            " item_name = ?",
            (user_id, slot, rew_item),
        ) as cur:
          existing_item = await cur.fetchone()
        if existing_item:
          await db.execute(
              "UPDATE inventory SET quantity = quantity + 1 WHERE id = ?",
              (existing_item[0],),
          )
        else:
          await db.execute(
              "INSERT INTO inventory (user_id, slot, item_name, quantity,"
              " description) VALUES (?, ?, ?, 1, ?)",
              (user_id, slot, rew_item, f"Награда за квест «{title}»"),
          )

      await db.execute(
          "UPDATE quests SET status = 'completed' WHERE id = ?", (quest_id,)
      )
      await db.commit()

    await update_board_message(self.bot)

    rewards = []
    if rew_lum > 0:
      rewards.append(format_lumens(rew_lum))
    if rew_item:
      rewards.append(f"Предмет: `{rew_item}`")
    reward_text = ", ".join(rewards) if rewards else "Без материальной награды"

    embed = discord.Embed(
        title="✅ Квест успешно завершён!",
        description=(
            f"**Исполнитель:** <@{user_id}> — **{char_name}** (Слот {slot})\n"
            f"**Задание:** `[{quest_id}]` **{title}**\n"
            f"**Выданная награда:** {reward_text}"
        ),
        color=discord.Color.green(),
    )
    embed.set_footer(text=f"Закрыл: {interaction.user.display_name}")
    await interaction.followup.send(content=f"<@{user_id}>", embed=embed)

    await send_log(
        guild=interaction.guild,
        title="✅ Квест завершён",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n"
            f"**Игрок:** <@{user_id}>\n"
            f"**Персонаж:** `{char_name}` (Слот {slot})\n"
            f"**Квест:** `[{quest_id}] {title}`\n"
            f"**Награда:** `{reward_text}`"
        ),
        color=discord.Color.green(),
    )

  @app_commands.command(
      name="quest_cancel",
      description=(
          "Снять активный квест с персонажа (вернуть на доску или снять личный)"
      ),
  )
  @app_commands.rename(quest_id="ид_квеста", remove_completely="удалить_совсем")
  @app_commands.describe(
      quest_id="ID квеста",
      remove_completely=(
          "Да — удалить квест совсем (для личных); Нет — вернуть на общую"
          " доску"
      ),
  )
  async def quest_cancel(
      self,
      interaction: discord.Interaction,
      quest_id: int,
      remove_completely: bool = False,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT title, user_id, slot, status FROM quests WHERE id = ?",
          (quest_id,),
      ) as cur:
        q = await cur.fetchone()

      if not q:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Квест с ID `{quest_id}` не найден.", ephemeral=True
        )

      title, user_id, slot, status = q
      if status == "completed":
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Квест `[{quest_id}]` **{title}** уже завершён. "
            "Завершённые квесты нельзя отменить или вернуть на доску.",
            ephemeral=True,
        )

      if remove_completely:
        await db.execute("DELETE FROM quests WHERE id = ?", (quest_id,))
        action_msg = f"🗑️ Квест `[{quest_id}]` **{title}** снят и удалён."
      else:
        await db.execute(
            "UPDATE quests SET status = 'open', user_id = 0, slot = 0 WHERE id"
            " = ?",
            (quest_id,),
        )
        action_msg = (
            f"🔄 Квест `[{quest_id}]` **{title}** снят с персонажа и возвращён"
            " на общую доску."
        )
      await db.commit()

    await update_board_message(self.bot)
    await interaction.followup.send(action_msg, ephemeral=True)

    await send_log(
        guild=interaction.guild,
        title="🔄 Снят квест с персонажа",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n"
            f"**Квест:** `[{quest_id}] {title}`\n"
            f"**Прежний исполнитель:** <@{user_id}> (Слот {slot})\n"
            f"**Удалён совсем:** `{'Да' if remove_completely else 'Нет (возвращён на доску)'}`"
        ),
        color=discord.Color.orange(),
    )

  @app_commands.command(
      name="quest_delete",
      description="Удалить квест по его ID (для ГМ)",
  )
  @app_commands.rename(quest_id="ид_квеста")
  @app_commands.describe(quest_id="ID квеста для удаления")
  async def quest_delete(self, interaction: discord.Interaction, quest_id: int):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer(ephemeral=True)

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT title FROM quests WHERE id = ?", (quest_id,)
      ) as cur:
        q = await cur.fetchone()
      if not q:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Квест с ID `{quest_id}` не найден.", ephemeral=True
        )

      await db.execute("DELETE FROM quests WHERE id = ?", (quest_id,))
      await db.commit()

    await update_board_message(self.bot)
    await interaction.followup.send(
        f"🗑️ Квест `[{quest_id}]` **{q[0]}** успешно удалён.", ephemeral=True
    )

    await send_log(
        guild=interaction.guild,
        title="🗑️ Удалён квест",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n"
            f"**Квест:** `[{quest_id}] {q[0]}`"
        ),
        color=discord.Color.red(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(QuestsCog(bot))