import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from config import DB_NAME
from database import ensure_gm_or_staff, format_lumens, format_shards, send_log


class EconomyCog(commands.Cog):

  def __init__(self, bot: commands.Bot):
    self.bot = bot

  @app_commands.command(
      name="item_give",
      description="Выдать предмет в инвентарь персонажа (для ГМ)",
  )
  @app_commands.rename(
      member="игрок",
      slot="слот",
      item_name="название",
      quantity="количество",
      description="описание",
  )
  @app_commands.describe(
      member="Участник, персонажу которого выдаётся предмет",
      slot="Слот персонажа (1, 2 или 3)",
      item_name="Название предмета",
      quantity="Количество предметов",
      description="Краткое описание предмета (не обязательно)",
  )
  async def item_give(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      item_name: str,
      quantity: int = 1,
      description: str = "",
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )
    if quantity <= 0:
      return await interaction.followup.send(
          "❌ Количество должно быть положительным числом."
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
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      async with db.execute(
          "SELECT id, quantity FROM inventory WHERE user_id = ? AND slot = ? AND"
          " item_name = ?",
          (member.id, slot, item_name.strip()),
      ) as cur:
        existing = await cur.fetchone()

      if existing:
        await db.execute(
            "UPDATE inventory SET quantity = quantity + ? WHERE id = ?",
            (quantity, existing[0]),
        )
      else:
        await db.execute(
            "INSERT INTO inventory (user_id, slot, item_name, quantity,"
            " description) VALUES (?, ?, ?, ?, ?)",
            (
                member.id,
                slot,
                item_name.strip(),
                quantity,
                description.strip(),
            ),
        )
      await db.commit()

    desc_note = f" (*{description.strip()}*)" if description.strip() else ""
    await interaction.followup.send(
        f"🎒 Персонажу **{char[0]}** (Слот {slot} игрока {member.mention}) выдан"
        f" предмет: **{item_name.strip()}** x{quantity}{desc_note}."
    )

    await send_log(
        guild=interaction.guild,
        title="🎒 Предмет выдан администрацией",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Получатель:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Предмет:** `{item_name.strip()}` x{quantity}{desc_note}"
        ),
        color=discord.Color.teal(),
    )

  @app_commands.command(
      name="item_take",
      description="Забрать предмет из инвентаря персонажа (для ГМ)",
  )
  @app_commands.rename(
      member="игрок",
      slot="слот",
      item_name="название",
      quantity="количество",
  )
  @app_commands.describe(
      member="Участник, у чьего персонажа изымается предмет",
      slot="Слот персонажа (1, 2 или 3)",
      item_name="Название предмета",
      quantity="Количество изымаемых предметов",
  )
  async def item_take(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      item_name: str,
      quantity: int = 1,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )
    if quantity <= 0:
      return await interaction.followup.send(
          "❌ Количество должно быть больше нуля."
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
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      async with db.execute(
          "SELECT id, quantity FROM inventory WHERE user_id = ? AND slot = ? AND"
          " item_name = ?",
          (member.id, slot, item_name.strip()),
      ) as cur:
        existing = await cur.fetchone()

      if not existing:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У персонажа нет предмета «{item_name}»."
        )

      item_id, cur_qty = existing
      if cur_qty <= quantity:
        await db.execute("DELETE FROM inventory WHERE id = ?", (item_id,))
        rem_text = "предмет полностью изъят"
      else:
        await db.execute(
            "UPDATE inventory SET quantity = quantity - ? WHERE id = ?",
            (quantity, item_id),
        )
        rem_text = f"осталось: x{cur_qty - quantity}"
      await db.commit()

    await interaction.followup.send(
        f"🎒 У персонажа **{char[0]}** (Слот {slot}) изъято:"
        f" **{item_name.strip()}** x{quantity} ({rem_text})."
    )

    await send_log(
        guild=interaction.guild,
        title="🎒 Предмет изъят администрацией",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Игрок:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Предмет:** `{item_name.strip()}` x{quantity}"
            f" ({rem_text})"
        ),
        color=discord.Color.orange(),
    )

  @app_commands.command(
      name="item_transfer",
      description="Передать предмет от одного персонажа другому",
  )
  @app_commands.rename(
      my_slot="мой_слот",
      target_member="получатель",
      target_slot="слот_получателя",
      item_name="название",
      quantity="количество",
  )
  @app_commands.describe(
      my_slot="Номер вашего слота, откуда передаётся предмет",
      target_member="Игрок, которому передаётся предмет",
      target_slot="Номер слота персонажа получателя",
      item_name="Название предмета",
      quantity="Количество предметов для передачи",
  )
  async def item_transfer(
      self,
      interaction: discord.Interaction,
      my_slot: int,
      target_member: discord.Member,
      target_slot: int,
      item_name: str,
      quantity: int = 1,
  ):
    await interaction.response.defer()
    if my_slot not in [1, 2, 3] or target_slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Номера слотов могут быть только 1, 2 или 3."
      )
    if quantity <= 0:
      return await interaction.followup.send(
          "❌ Количество должно быть больше нуля."
      )
    if interaction.user.id == target_member.id and my_slot == target_slot:
      return await interaction.followup.send(
          "❌ Нельзя передавать предметы в один и тот же слот."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (interaction.user.id, my_slot),
      ) as cur:
        sender = await cur.fetchone()
      if not sender:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У вас нет персонажа в слоте {my_slot}."
        )

      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (target_member.id, target_slot),
      ) as cur:
        receiver = await cur.fetchone()
      if not receiver:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {target_member.mention} нет персонажа в слоте {target_slot}."
        )

      async with db.execute(
          "SELECT id, quantity, description FROM inventory WHERE user_id = ? AND"
          " slot = ? AND item_name = ?",
          (interaction.user.id, my_slot, item_name.strip()),
      ) as cur:
        it = await cur.fetchone()

      if not it or it[1] < quantity:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Недостаточно предметов «{item_name}» для передачи."
        )

      it_id, cur_qty, it_desc = it
      if cur_qty == quantity:
        await db.execute("DELETE FROM inventory WHERE id = ?", (it_id,))
      else:
        await db.execute(
            "UPDATE inventory SET quantity = quantity - ? WHERE id = ?",
            (quantity, it_id),
        )

      async with db.execute(
          "SELECT id FROM inventory WHERE user_id = ? AND slot = ? AND item_name"
          " = ?",
          (target_member.id, target_slot, item_name.strip()),
      ) as cur:
        rec_it = await cur.fetchone()

      if rec_it:
        await db.execute(
            "UPDATE inventory SET quantity = quantity + ? WHERE id = ?",
            (quantity, rec_it[0]),
        )
      else:
        await db.execute(
            "INSERT INTO inventory (user_id, slot, item_name, quantity,"
            " description) VALUES (?, ?, ?, ?, ?)",
            (
                target_member.id,
                target_slot,
                item_name.strip(),
                quantity,
                it_desc,
            ),
        )
      await db.commit()

    await interaction.followup.send(
        f"📦 Персонаж **{sender[0]}** (Слот {my_slot}) передал"
        f" **{item_name.strip()}** x{quantity} персонажу **{receiver[0]}** (Слот"
        f" {target_slot} игрока {target_member.mention})!"
    )

    await send_log(
        guild=interaction.guild,
        title="📦 Передача предмета",
        description=(
            f"**Отправитель:** {interaction.user.mention} (Персонаж:"
            f" `{sender[0]}`, Слот {my_slot})\n**Получатель:**"
            f" {target_member.mention} (Персонаж: `{receiver[0]}`, Слот"
            f" {target_slot})\n**Предмет:** `{item_name.strip()}` x{quantity}"
        ),
        color=discord.Color.blurple(),
    )

  @app_commands.command(
      name="lumens_add", description="Начислить люмены персонажу (для ГМ)"
  )
  @app_commands.rename(member="игрок", slot="слот", amount="сумма")
  @app_commands.describe(
      member="Участник, персонажу которого начисляется валюта",
      slot="Номер слота (1, 2 или 3)",
      amount="Количество люменов",
  )
  async def lumens_add(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество должно быть больше нуля."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, lumens FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      new_bal = char[1] + amount
      await db.execute(
          "UPDATE characters SET lumens = ? WHERE user_id = ? AND slot = ?",
          (new_bal, member.id, slot),
      )
      await db.commit()

    await interaction.followup.send(
        f"✨ Персонажу **{char[0]}** (Слот {slot} участника {member.mention})"
        f" начислено {format_lumens(amount)}. Новый баланс:"
        f" {format_lumens(new_bal)}."
    )

    await send_log(
        guild=interaction.guild,
        title="✨ Люмены начислены",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Игрок:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Начислено:** +{format_lumens(amount)}\n**Новый"
            f" баланс:** {format_lumens(new_bal)}"
        ),
        color=discord.Color.green(),
    )

  @app_commands.command(
      name="lumens_remove", description="Списать люмены у персонажа (для ГМ)"
  )
  @app_commands.rename(member="игрок", slot="слот", amount="сумма")
  @app_commands.describe(
      member="Участник, у чьего персонажа списывается валюта",
      slot="Номер слота (1, 2 или 3)",
      amount="Количество люменов для списания",
  )
  async def lumens_remove(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Допустимы только слоты 1, 2 или 3."
      )
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Количество должно быть больше нуля."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, lumens FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()

      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )

      new_bal = max(0, char[1] - amount)
      await db.execute(
          "UPDATE characters SET lumens = ? WHERE user_id = ? AND slot = ?",
          (new_bal, member.id, slot),
      )
      await db.commit()

    await interaction.followup.send(
        f"💸 У персонажа **{char[0]}** (Слот {slot} участника {member.mention})"
        f" списано {format_lumens(amount)}. Новый баланс:"
        f" {format_lumens(new_bal)}."
    )

    await send_log(
        guild=interaction.guild,
        title="💸 Люмены списаны",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Игрок:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Списано:** -{format_lumens(amount)}\n**Новый"
            f" баланс:** {format_lumens(new_bal)}"
        ),
        color=discord.Color.red(),
    )

  @app_commands.command(
      name="pay", description="Перевести люмены с одного персонажа другому"
  )
  @app_commands.rename(
      my_slot="мой_слот",
      target_member="получатель",
      target_slot="слот_получателя",
      amount="сумма",
  )
  @app_commands.describe(
      my_slot="Номер вашего слота (1, 2 или 3)",
      target_member="Игрок, чьему персонажу делается перевод",
      target_slot="Номер слота персонажа получателя (1, 2 или 3)",
      amount="Сумма люменов для перевода",
  )
  async def pay(
      self,
      interaction: discord.Interaction,
      my_slot: int,
      target_member: discord.Member,
      target_slot: int,
      amount: int,
  ):
    await interaction.response.defer()
    if my_slot not in [1, 2, 3] or target_slot not in [1, 2, 3]:
      return await interaction.followup.send(
          "❌ Номера слотов могут быть только 1, 2 или 3."
      )
    if amount <= 0:
      return await interaction.followup.send(
          "❌ Сумма перевода должна быть больше нуля."
      )
    if interaction.user.id == target_member.id and my_slot == target_slot:
      return await interaction.followup.send(
          "❌ Нельзя переводить валюту в один и тот же слот."
      )

    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, lumens FROM characters WHERE user_id = ? AND slot = ?",
          (interaction.user.id, my_slot),
      ) as cur:
        sender = await cur.fetchone()

      if not sender:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У вас нет персонажа в слоте {my_slot}."
        )
      if sender[1] < amount:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ Недостаточно средств на балансе **{sender[0]}** (Баланс:"
            f" {format_lumens(sender[1])})."
        )

      async with db.execute(
          "SELECT name, lumens FROM characters WHERE user_id = ? AND slot = ?",
          (target_member.id, target_slot),
      ) as cur:
        receiver = await cur.fetchone()

      if not receiver:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {target_member.mention} нет персонажа в слоте {target_slot}."
        )

      await db.execute(
          "UPDATE characters SET lumens = lumens - ? WHERE user_id = ? AND slot ="
          " ?",
          (amount, interaction.user.id, my_slot),
      )
      await db.execute(
          "UPDATE characters SET lumens = lumens + ? WHERE user_id = ? AND slot ="
          " ?",
          (amount, target_member.id, target_slot),
      )
      await db.commit()

    await interaction.followup.send(
        f"💳 Перевод выполнен! Персонаж **{sender[0]}** (Слот {my_slot}) передал"
        f" {format_lumens(amount)} персонажу **{receiver[0]}** (Слот"
        f" {target_slot} игрока {target_member.mention})."
    )

    await send_log(
        guild=interaction.guild,
        title="💳 Перевод валюты между персонажами",
        description=(
            f"**Отправитель:** {interaction.user.mention} (Персонаж:"
            f" `{sender[0]}`, Слот {my_slot})\n**Получатель:**"
            f" {target_member.mention} (Персонаж: `{receiver[0]}`, Слот"
            f" {target_slot})\n**Сумма перевода:** {format_lumens(amount)}"
        ),
        color=discord.Color.purple(),
    )

  @app_commands.command(
      name="shards_add", description="Начислить осколки персонажу (для ГМ)"
  )
  @app_commands.rename(member="игрок", slot="слот", amount="сумма")
  async def shards_add(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3] or amount <= 0:
      return await interaction.followup.send(
          "❌ Проверьте слот (1-3) и сумму (> 0)."
      )
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, shards FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()
      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )
      new_bal = char[1] + amount
      await db.execute(
          "UPDATE characters SET shards = ? WHERE user_id = ? AND slot = ?",
          (new_bal, member.id, slot),
      )
      await db.commit()
    await interaction.followup.send(
        f"🪨 Персонажу **{char[0]}** (Слот {slot}) начислено"
        f" {format_shards(amount)}. Новый баланс: {format_shards(new_bal)}."
    )
    await send_log(
        guild=interaction.guild,
        title="🪨 Осколки начислены",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Игрок:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Начислено:** +{format_shards(amount)}\n**Новый"
            f" баланс:** {format_shards(new_bal)}"
        ),
        color=discord.Color.dark_purple(),
    )

  @app_commands.command(
      name="shards_remove", description="Списать осколки у персонажа (для ГМ)"
  )
  @app_commands.rename(member="игрок", slot="слот", amount="сумма")
  async def shards_remove(
      self,
      interaction: discord.Interaction,
      member: discord.Member,
      slot: int,
      amount: int,
  ):
    if not await ensure_gm_or_staff(interaction):
      return
    await interaction.response.defer()
    if slot not in [1, 2, 3] or amount <= 0:
      return await interaction.followup.send(
          "❌ Проверьте слот (1-3) и сумму (> 0)."
      )
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, shards FROM characters WHERE user_id = ? AND slot = ?",
          (member.id, slot),
      ) as cur:
        char = await cur.fetchone()
      if not char:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {member.mention} нет персонажа в слоте {slot}."
        )
      new_bal = max(0, char[1] - amount)
      await db.execute(
          "UPDATE characters SET shards = ? WHERE user_id = ? AND slot = ?",
          (new_bal, member.id, slot),
      )
      await db.commit()
    await interaction.followup.send(
        f"🪨 У персонажа **{char[0]}** (Слот {slot}) списано"
        f" {format_shards(amount)}. Новый баланс: {format_shards(new_bal)}."
    )
    await send_log(
        guild=interaction.guild,
        title="🪨 Осколки списаны",
        description=(
            f"**ГМ / Администратор:** {interaction.user.mention}\n**Игрок:**"
            f" {member.mention}\n**Персонаж:** `{char[0]}` (Слот"
            f" {slot})\n**Списано:** -{format_shards(amount)}\n**Новый"
            f" баланс:** {format_shards(new_bal)}"
        ),
        color=discord.Color.orange(),
    )

  @app_commands.command(
      name="pay_shards",
      description="Перевести осколки с одного персонажа другому",
  )
  @app_commands.rename(
      my_slot="мой_слот",
      target_member="получатель",
      target_slot="слот_получателя",
      amount="сумма",
  )
  async def pay_shards(
      self,
      interaction: discord.Interaction,
      my_slot: int,
      target_member: discord.Member,
      target_slot: int,
      amount: int,
  ):
    await interaction.response.defer()
    if my_slot not in [1, 2, 3] or target_slot not in [1, 2, 3] or amount <= 0:
      return await interaction.followup.send(
          "❌ Проверьте слоты (1-3) и сумму (> 0)."
      )
    if interaction.user.id == target_member.id and my_slot == target_slot:
      return await interaction.followup.send(
          "❌ Нельзя переводить осколки в один и тот же слот."
      )
    async with aiosqlite.connect(DB_NAME) as db:
      await db.execute("BEGIN IMMEDIATE")
      async with db.execute(
          "SELECT name, shards FROM characters WHERE user_id = ? AND slot = ?",
          (interaction.user.id, my_slot),
      ) as cur:
        sender = await cur.fetchone()
      if not sender or sender[1] < amount:
        await db.rollback()
        return await interaction.followup.send(
            "❌ Недостаточно осколков для перевода."
        )
      async with db.execute(
          "SELECT name FROM characters WHERE user_id = ? AND slot = ?",
          (target_member.id, target_slot),
      ) as cur:
        receiver = await cur.fetchone()
      if not receiver:
        await db.rollback()
        return await interaction.followup.send(
            f"❌ У {target_member.mention} нет персонажа в слоте {target_slot}."
        )
      await db.execute(
          "UPDATE characters SET shards = shards - ? WHERE user_id = ? AND"
          " slot = ?",
          (amount, interaction.user.id, my_slot),
      )
      await db.execute(
          "UPDATE characters SET shards = shards + ? WHERE user_id = ? AND"
          " slot = ?",
          (amount, target_member.id, target_slot),
      )
      await db.commit()
    await interaction.followup.send(
        f"🪨 Перевод выполнен! **{sender[0]}** (Слот {my_slot}) передал"
        f" {format_shards(amount)} персонажу **{receiver[0]}** (Слот"
        f" {target_slot} игрока {target_member.mention})."
    )
    await send_log(
        guild=interaction.guild,
        title="🪨 Перевод осколков",
        description=(
            f"**Отправитель:** {interaction.user.mention} (`{sender[0]}`, Слот"
            f" {my_slot})\n**Получатель:** {target_member.mention}"
            f" (`{receiver[0]}`, Слот {target_slot})\n**Сумма:**"
            f" {format_shards(amount)}"
        ),
        color=discord.Color.dark_purple(),
    )


async def setup(bot: commands.Bot):
  await bot.add_cog(EconomyCog(bot))