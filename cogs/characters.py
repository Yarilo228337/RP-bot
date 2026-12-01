from typing import Optional
import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DB_NAME
from database import is_admin_member, is_gm_or_staff_member, send_log
from views import ProfileView, update_board_message


class CharactersCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="profile",
      description="Посмотреть профиль игрока и его слоты персонажей",
  )
  @app_commands.rename(member="игрок")
  @app_commands.describe(
      member="Выберите участника, чей профиль вы хотите посмотреть"
  )
  async def profile(
      self,
      interaction: discord.Interaction,
      member: Optional[discord.Member] = None,
  ):
    await interaction.response.defer()
    target = member or interaction.user

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT slot, name, age, race, lumens, notes FROM characters WHERE"
          " user_id = ? ORDER BY slot ASC",
          (target.id,),
      ) as cur:
        chars = await cur.fetchall()

    embed = discord.Embed(
        title=f"📜 Профиль игрока: {target.display_name}",
        description=f"Активных персонажей: **{len(chars)} / 3**",
        color=0x2B2D31,
    )
    embed.set_thumbnail(url=target.display_avatar.url)

    if not chars:
      embed.add_field(
          name="Персонажи отсутствуют",
          value="У этого участника пока нет зарегистрированных персонажей.",
          inline=False,
      )
      return await interaction.followup.send(embed=embed)

    for c in chars:
      embed.add_field(
          name=f"Слот {c[0]}: {c[1]}",
          value=(
              f"• Раса: {c[3]} | Возраст: {c[2]}\n• Баланс: `{c[4]}` люменов\n•"
              f" Особенности: {c[5][:40]}"
          ),
          inline=False,
      )

    view = ProfileView(chars, target)
    await interaction.followup.send(embed=embed, view=view)

  @app_commands.command(
      name="edit_character",
      description=(
          "Редактировать персонажа в указанном слоте (name, age, race, notes)"
      ),
  )
  @app_commands.rename(
      member="игрок",
      slot="слот",
      field="поле",
      new_value="значение",
  )
  @app_commands.describe(
      member="Участник, чьего персонажа нужно изменить",
      slot="Номер слота персонажа (1, 2 или 3)",
      field="Какое поле изменить (name, age, race или notes)",
      new_value="Новое значение для выбранного поля",
  )
  async def edit_character(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      field: str,
      new_value: str,
  ):
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )

    if member.id != interaction.user.id and not is_gm_or_staff_member(
        interaction.user
    ):
      return await interaction.followup.send(
          "❌ У вас нет прав редактировать персонажа другого участника."
      )

    field = field.lower().strip()
    valid_fields = {
        "name": ("Имя", "name"),
        "age": ("Возраст", "age"),
        "race": ("Раса", "race"),
        "notes": ("Заметки/Особенности", "notes"),
    }

    if field not in valid_fields:
      return await interaction.followup.send(
          "❌ Неверное поле. Допустимо указывать: `name`, `age`, `race`, `notes`."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      async with db.execute(
          "SELECT name, "
          + valid_fields[field][1]
          + " FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      field_title, db_col = valid_fields[field]
      old_val = char[1]
      await db.execute(
          f"UPDATE characters SET {db_col} = ? WHERE user_id = ? AND slot = ?",
          (new_value.strip(), member.id, slot),
      )
      await db.commit()

    await interaction.followup.send(
        f"✏️ Персонаж **{char[0]}** (Участник: {member.mention}, Слот {slot})"
        f" обновлён!\nПоле **{field_title}** теперь: `{new_value.strip()}`"
    )

    await send_log(
        guild=interaction.guild,
        title="✏️ Чарлист изменён",
        description=(
            f"**Модератор / Автор:** {interaction.user.mention}\n**Персонаж:**"
            f" `{char[0]}` (Слот {slot} игрока {member.mention})\n**Поле:**"
            f" `{field_title}`\n**Было:** `{old_val}`\n**Стало:**"
            f" `{new_value.strip()}`"
        ),
        color=discord.Color.light_grey(),
    )

  @app_commands.command(
      name="delete_character",
      description="Удалить персонажа из выбранного слота",
  )
  @app_commands.rename(member="игрок", slot="слот")
  @app_commands.describe(
      member="Участник, персонажа которого нужно удалить",
      slot="Номер слота персонажа (1, 2 или 3)",
  )
  async def delete_character(
      self, interaction: discord.Interaction, member: discord.Member, slot: int
  ):
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )

    if member.id != interaction.user.id and not is_admin_member(interaction.user):
      return await interaction.followup.send(
          "❌ Вы не можете удалить персонажа другого участника."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ В слоте {slot} у {member.mention} нет персонажа."
        )

      await db.execute(
          "DELETE FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      )
      await db.execute(
          "DELETE FROM inventory WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      )
      await db.execute(
          "UPDATE quests SET status = 'open', user_id = 0, slot = 0 WHERE"
          " user_id = ? AND slot = ?",
          (member.id, slot),
      )
      await db.commit()

    await update_board_message(self.bot)
    await interaction.followup.send(
        f"🗑️ Персонаж **{char[0]}** (Слот {slot} участника {member.mention})"
        " успешно удалён."
    )

    await send_log(
        guild=interaction.guild,
        title="🗑️ Персонаж удалён",
        description=(
            f"**Инициатор:** {interaction.user.mention}"
            f" (`{interaction.user.id}`)\n**Владелец:** {member.mention}"
            f" (`{member.id}`)\n**Персонаж:** `{char[0]}` (Слот {slot})"
        ),
        color=discord.Color.dark_red(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(CharactersCog(bot))