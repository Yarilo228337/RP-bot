import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DB_NAME
from database import ensure_gm_or_staff, send_log
from views import update_board_message


class QuestsCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="quest_create", description="Создать новый квест на доске (для ГМ)"
  )
  @app_commands.rename(
      title="название",
      description="описание",
      reward_lumens="люмены",
      reward_item="предмет",
  )
  @app_commands.describe(
      title="Заголовок контракта / задания",
      description="Подробности задания",
      reward_lumens="Количество люменов в награду",
      reward_item="Предмет в награду (если есть)",
  )
  async def quest_create(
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
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute(
          """INSERT INTO quests (title, description, reward_lumens, reward_item, status, user_id, slot)
                 VALUES (?, ?, ?, ?, 'open', 0, 0)""",
          (
              title.strip(),
              description.strip(),
              max(0, reward_lumens),
              reward_item.strip(),
          ),
      )
      await db.commit()

    await interaction.followup.send(
        f"📜 Квест **«{title.strip()}»** добавлен на доску объявлений!",
        ephemeral=True,
    )
    await update_board_message(self.bot)

    await send_log(
        guild=interaction.guild,
        title="📜 Создан новый контракт",
        description=(
            f"**ГМ:** {interaction.user.mention}\n**Название:**"
            f" `{title.strip()}`\n**Описание:** {description.strip()}\n**Награда:**"
            f" `{reward_lumens}` люменов, предмет: `{reward_item or 'нет'}`"
        ),
        color=discord.Color.gold(),
    )

  @app_commands.command(
      name="quest_complete",
      description=(
          "Отметить квест выполненным и выдать награду персонажу (для ГМ)"
      ),
  )
  @app_commands.rename(quest_id="ид_квеста")
  @app_commands.describe(
      quest_id="ID квеста (указан в скобках на доске, например: [1])"
  )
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
        return await interaction.followup.send("❌ Квест с таким ID не найден.")
      if q[3] == "completed":
        await db.rollback()
        return await interaction.followup.send("❌ Этот квест уже завершён.")
      if q[4] == 0:
        await db.rollback()
        return await interaction.followup.send(
            "❌ Этот квест ещё никто не брал в работу."
        )

      user_id = q[4]
      slot = q[5]

      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (user_id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        await db.rollback()
        return await interaction.followup.send(
            "❌ Персонаж, которому был назначен квест, не найден."
        )

      reward_lum = q[1]
      reward_it = q[2]

      if reward_lum > 0:
        await db.execute(
            "UPDATE characters SET lumens = lumens + ? WHERE user_id = ? AND slot"
            " = ?",
            (reward_lum, user_id, slot),
        )

      if reward_it:
        async with db.execute(
            "SELECT id FROM inventory WHERE user_id = ? AND slot = ? AND"
            " item_name = ?",
            (user_id, slot, reward_it),
        ) as cur:
          exist_it = await cur.fetchone()
        if exist_it:
          await db.execute(
              "UPDATE inventory SET quantity = quantity + 1 WHERE id = ?",
              (exist_it[0],),
          )
        else:
          await db.execute(
              "INSERT INTO inventory (user_id, slot, item_name, quantity,"
              " description) VALUES (?, ?, ?, 1, 'Награда за контракт')",
              (user_id, slot, reward_it),
          )

      await db.execute(
          "UPDATE quests SET status = 'completed', user_id = 0, slot = 0 WHERE"
          " id = ?",
          (quest_id,),
      )
      await db.commit()

    rewards_list = []
    if reward_lum > 0:
      rewards_list.append(f"`{reward_lum}` люменов")
    if reward_it:
      rewards_list.append(f"Предмет: `{reward_it}`")
    rew_text = (
        ", ".join(rewards_list) if rewards_list else "без материальной награды"
    )

    await interaction.followup.send(
        f"🏆 Контракт **«{q[0]}»** выполнен персонажем **{char[0]}** (Слот"
        f" {slot})!\n🎁 Награда автоматически начислена в чарлист: {rew_text}."
    )
    await update_board_message(self.bot)

    await send_log(
        guild=interaction.guild,
        title="🏆 Контракт завершён",
        description=(
            f"**ГМ:** {interaction.user.mention}\n**Контракт:** `[{quest_id}]"
            f" {q[0]}`\n**Выполнил:** <@{user_id}> (Персонаж: `{char[0]}`, Слот"
            f" {slot})\n**Начислена награда:** {rew_text}"
        ),
        color=discord.Color.brand_green(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(QuestsCog(bot))