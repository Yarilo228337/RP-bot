from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DB_NAME
from database import ensure_gm_or_staff, format_lumens, format_shards, send_log


class AdminRestore(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="character_restore",
      description=(
          "Вручную создать или восстановить карточку персонажа (слоты 1–3)"
      ),
  )
  @app_commands.describe(
      user="Игрок, которому восстанавливается персонаж",
      slot="Слот персонажа (1, 2 или 3)",
      name="Имя персонажа",
      age="Возраст персонажа (например: 27 или Неизвестно)",
      race="Раса персонажа",
      lumens="Баланс в люменах (по умолчанию 0)",
      shards="Баланс в осколках (по умолчанию 0)",
      notes="Заметки / особенности (по умолчанию Отсутствуют)",
      start_item="Стартовый предмет в инвентарь (опционально)",
  )
  async def character_restore(
      self,
      interaction: discord.Interaction,
      user: discord.Member,
      slot: app_commands.Range[int, 1, 3],
      name: str,
      age: str,
      race: str,
      lumens: int = 0,
      shards: int = 0,
      notes: str = "Отсутствуют",
      start_item: Optional[str] = None,
  ):
    if not await ensure_gm_or_staff(interaction):
      return

    await interaction.response.defer(ephemeral=True)

    clean_notes = notes.strip() or "Отсутствуют"
    clean_lumens = max(0, lumens)
    clean_shards = max(0, shards)

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      await db.execute(
          """
                INSERT INTO characters (user_id, slot, name, age, race, lumens, shards, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, slot) DO UPDATE SET
                    name = excluded.name,
                    age = excluded.age,
                    race = excluded.race,
                    lumens = excluded.lumens,
                    shards = excluded.shards,
                    notes = excluded.notes
                """,
          (
              user.id,
              slot,
              name.strip(),
              age.strip(),
              race.strip(),
              clean_lumens,
              clean_shards,
              clean_notes,
          ),
      )

      if start_item and start_item.strip():
        await db.execute(
            """
                    INSERT INTO inventory (user_id, slot, item_name, quantity, description)
                    VALUES (?, ?, ?, 1, 'Восстановлено вручную')
                    """,
            (user.id, slot, start_item.strip()),
        )

      await db.commit()

    if interaction.guild:
      await send_log(
          guild=interaction.guild,
          title="🛠️ Ручное восстановление персонажа",
          description=(
              f"**ГМ/Админ:** {interaction.user.mention}\n"
              f"**Игрок:** {user.mention} (`{user.id}`)\n"
              f"**Слот:** `{slot}` | **Имя:** `{name.strip()}`\n"
              f"**Возраст:** `{age.strip()}` | **Раса:** `{race.strip()}`\n"
              f"**Баланс:** {format_lumens(clean_lumens)} •"
              f" {format_shards(clean_shards)}"
              + (
                  f"\n**Предмет:** `{start_item.strip()}`"
                  if start_item and start_item.strip()
                  else ""
              )
          ),
          color=discord.Color.orange(),
      )

    await interaction.followup.send(
        f"✅ Персонаж **{name.strip()}** (слот `{slot}`) для {user.mention}"
        f" записан в `{DB_NAME}`.",
        ephemeral=True,
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(AdminRestore(bot))