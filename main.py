import asyncio
import aiosqlite
import discord
from discord.ext import commands

from config import (
    DB_NAME,
    MIN_RP_POST_CHARS,
    POST_MERGE_TIMEOUT,
    PROXY_URL,
    TOKEN,
    XP_ALLOWED_CATEGORY_IDS,
)
from database import (
    calculate_post_xp,
    grant_xp_to_member,
    init_db,
    send_log,
    sync_season_if_needed,
)
from views import (
    AutoRoleControlView,
    BlackMarketView,
    FAQControlView,
    LoreControlView,
    OpenTicketView,
    QuestBoardView,
    RulesControlView,
    ShopControlView,
    TicketControlView,
)

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

COGS_TO_LOAD = [
    "cogs.admin_panels",
    "cogs.characters",
    "cogs.economy",
    "cogs.quests",
    "cogs.levels",
    "cogs.admin_restore",
    "cogs.help",
]


class RPBot(commands.Bot):

    def __init__(self, proxy=None):
        super().__init__(command_prefix="!", intents=intents, proxy=proxy)
        self.pending_posts: dict[tuple[int, int], dict] = {}
        self.synced_guild_ids: set[int] = set()
        self.command_sync_lock = asyncio.Lock()
        self.season_watcher_task: asyncio.Task | None = None

    async def setup_hook(self):
        await init_db()

        for ext in COGS_TO_LOAD:
            await self.load_extension(ext)

        async with aiosqlite.connect(DB_NAME) as db:
            async with db.execute(
                "SELECT id, name, description, price_shards, quantity, stock"
                " FROM black_market_items WHERE active = 1 ORDER BY id ASC"
            ) as cur:
                bm_items = await cur.fetchall()

        self.add_view(OpenTicketView())
        self.add_view(TicketControlView())
        self.add_view(QuestBoardView())
        self.add_view(RulesControlView())
        self.add_view(LoreControlView())
        self.add_view(FAQControlView())
        self.add_view(AutoRoleControlView())
        self.add_view(ShopControlView())
        self.add_view(BlackMarketView(bm_items))

        self.season_watcher_task = asyncio.create_task(self._season_watcher())

    async def _season_watcher(self):
        while True:
            try:
                await asyncio.sleep(3600)
                season_id, reset_happened = await sync_season_if_needed()
                if reset_happened:
                    for guild in self.guilds:
                        await send_log(
                            guild=guild,
                            title="🗓️ Новый сезон пропуска",
                            description=(
                                f"Сезонный счётчик XP и отметки наград"
                                f" сброшены под сезон **`{season_id}`**."
                            ),
                            color=discord.Color.gold(),
                        )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                print(f"[SEASON WARN] {exc}")

    async def sync_guild_commands(self, guild: discord.Guild):
        async with self.command_sync_lock:
            if guild.id in self.synced_guild_ids:
                return

            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)

            self.synced_guild_ids.add(guild.id)

            print(
                f"Зарегистрировано {len(synced)} команд "
                f"на сервере: {guild.name}"
            )

    async def flush_post_buffer(self, key: tuple[int, int]):
        data = self.pending_posts.pop(key, None)
        if not data:
            return

        total_chars = data["total_chars"]
        member: discord.Member = data["member"]
        channel = data["channel"]

        xp_earned = calculate_post_xp(total_chars)
        if xp_earned > 0:
            await grant_xp_to_member(
                member=member,
                xp_delta=xp_earned,
                channel=channel,
                post_chars=total_chars,
                is_rp_post=True,
            )

    async def _delayed_flush(self, key: tuple[int, int]):
        try:
            await asyncio.sleep(POST_MERGE_TIMEOUT)
            await self.flush_post_buffer(key)
        except asyncio.CancelledError:
            pass

    async def on_ready(self):
        for guild in self.guilds:
            await self.sync_guild_commands(guild)

        print(f"Бот успешно запущен как {self.user}")

    async def on_guild_join(self, guild: discord.Guild):
        await self.sync_guild_commands(guild)


bot = RPBot(proxy=PROXY_URL)


@bot.listen("on_message")
async def handle_rp_xp_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return

    if not isinstance(message.author, discord.Member):
        return

    channel = message.channel
    category_id = None

    if isinstance(channel, discord.Thread):
        if channel.parent:
            category_id = channel.parent.category_id
    else:
        category_id = getattr(channel, "category_id", None)

    if category_id not in XP_ALLOWED_CATEGORY_IDS:
        return

    for key in list(bot.pending_posts.keys()):
        ch_id, uid = key

        if ch_id == channel.id and uid != message.author.id:
            old_task = bot.pending_posts[key].get("task")

            if old_task and not old_task.done():
                old_task.cancel()

            await bot.flush_post_buffer(key)

    content_len = len(message.content.strip())

    if content_len == 0:
        return

    key = (channel.id, message.author.id)
    existing = bot.pending_posts.get(key)

    if existing:
        if existing["first_chars"] >= MIN_RP_POST_CHARS:
            old_task = existing.get("task")

            if old_task and not old_task.done():
                old_task.cancel()

            existing["total_chars"] += content_len
            existing["member"] = message.author
            existing["channel"] = channel
            existing["task"] = asyncio.create_task(
                bot._delayed_flush(key)
            )
            return
        else:
            old_task = existing.get("task")

            if old_task and not old_task.done():
                old_task.cancel()

            await bot.flush_post_buffer(key)

    if content_len < MIN_RP_POST_CHARS:
        return

    bot.pending_posts[key] = {
        "first_chars": content_len,
        "total_chars": content_len,
        "member": message.author,
        "channel": channel,
        "task": asyncio.create_task(bot._delayed_flush(key)),
    }


if __name__ == "__main__":
    bot.run(TOKEN)