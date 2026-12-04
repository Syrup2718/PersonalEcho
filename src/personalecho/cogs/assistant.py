from __future__ import annotations

import asyncio
import logging
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..services.daily import TAIPEI
from ..services.messages import delete_bot_messages, temporary_lifetime
from ..views.assistant.help import HelpView
from ..views.assistant.welcome import WELCOME_IMAGE, WelcomeView
from ..views.cards import reply_view
from ..views.daily.list import DAILY_PER_PAGE, DailyListView
from ..views.todo.list import TODOS_PER_PAGE, TodoListView

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)
IMAGE_DIR = Path(__file__).resolve().parents[1] / "assets" / "images"


def get_response(content: str) -> str:
    command = content.strip().lower()
    if command == "!ping":
        return "我在！連線一切正常。"
    return "我在這裡！不過尚未接入 AI，還不能自由聊天。\n點選歡迎卡片的「說明」，看看我能幫什麼忙！"


class Assistant(commands.Cog):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.clear_lock = asyncio.Lock()
        self.welcome_message_id = None
        self.startup_task = None
        self.welcome = None
        self.dashboard_messages = {}
        self.dashboard_views = {}
        self.dashboard_signatures = {}
        self.dashboard_lock = asyncio.Lock()
        self.cleanup_tasks = {}

    async def cog_load(self) -> None:
        self.startup_task = asyncio.create_task(self.prepare_chat())
        self.update_dashboard.start()

    async def cog_unload(self) -> None:
        self.update_dashboard.cancel()
        updater = self.update_dashboard.get_task()
        if updater is not None:
            await asyncio.gather(updater, return_exceptions=True)
        for view in self.dashboard_views.values():
            view.stop()
        cleanups = list(self.cleanup_tasks.values())
        for task in cleanups:
            task.cancel()
        await asyncio.gather(*cleanups, return_exceptions=True)
        if self.welcome is not None:
            self.welcome.stop()
        if self.startup_task is not None:
            self.startup_task.cancel()
            await asyncio.gather(self.startup_task, return_exceptions=True)

    async def prepare_chat(self) -> None:
        await self.bot.wait_until_ready()
        try:
            async with self.clear_lock:
                user = self.bot.get_user(self.bot.owner_id) or await self.bot.fetch_user(
                    self.bot.owner_id
                )
                channel = await user.create_dm()
                deleted, error = await delete_bot_messages(
                    channel, self.bot.user.id, before=discord.utils.utcnow()
                )
                if error is not None:
                    logger.warning("啟動清理中止：已刪除 %s 則（HTTP %s）", deleted, error.status)
                banner = WelcomeView(self.bot, cleanup_incomplete=error is not None)
                self.welcome = banner
                with closing(discord.File(WELCOME_IMAGE, filename="welcome.png")) as image:
                    message = await channel.send(
                        view=banner, file=image, allowed_mentions=discord.AllowedMentions.none()
                    )
                self.welcome_message_id = message.id
                for kind in ("todo", "daily"):
                    cog = self.bot.get_cog("TodoCog" if kind == "todo" else "DailyCog")
                    if cog is None or cog.store is None:
                        continue
                    view = self.dashboard_view(kind)
                    with closing(
                        discord.File(IMAGE_DIR / f"{kind}.png", filename=f"{kind}.png")
                    ) as image:
                        view.message = await channel.send(view=view, file=image)
                    self.dashboard_messages[kind] = view.message
                    self.dashboard_views[kind] = view
        except Exception as error:
            logger.error("歡迎橫幅初始化失敗（%s）", type(error).__name__)
        finally:
            self.bot.chat_ready.set()

    def dashboard_view(self, kind: str, offset: int = 0) -> discord.ui.LayoutView:
        if kind == "todo":
            store = self.bot.get_cog("TodoCog").store
            tasks = store.list_tasks()
            offset = min(offset, max(0, (len(tasks) - 1) // TODOS_PER_PAGE * TODOS_PER_PAGE))
            return TodoListView(self.bot, store, tasks, offset, permanent=True)
        store = self.bot.get_cog("DailyCog").store
        day = store.today()
        tasks = store.list_tasks(day)
        offset = min(offset, max(0, (len(tasks) - 1) // DAILY_PER_PAGE * DAILY_PER_PAGE))
        return DailyListView(self.bot, store, tasks, day, offset, permanent=True)

    async def refresh_dashboard(
        self, *, kind: str | None = None, offset: int | None = None
    ) -> None:
        async with self.dashboard_lock:
            for name in (kind,) if kind else ("todo", "daily"):
                if name not in self.dashboard_messages:
                    continue
                cog = self.bot.get_cog("TodoCog" if name == "todo" else "DailyCog")
                if cog is None or cog.store is None:
                    continue
                old = self.dashboard_views[name]
                page = old.offset if offset is None else offset
                store = cog.store
                day = store.today() if name == "daily" else datetime.now(TAIPEI).date()
                tasks = store.list_tasks(day) if name == "daily" else store.list_tasks()
                signature = (day, tuple(tasks), page)
                if self.dashboard_signatures.get(name) == signature:
                    continue
                view = self.dashboard_view(name, page)
                view.message = self.dashboard_messages[name]
                try:
                    await view.message.edit(view=view)
                except Exception:
                    view.stop()
                    raise
                old.closed = True
                old.stop()
                self.dashboard_views[name] = view
                self.dashboard_signatures[name] = (day, tuple(tasks), view.offset)

    @tasks.loop(minutes=1)
    async def update_dashboard(self) -> None:
        try:
            await self.bot.refresh_dashboard()
        except Exception as error:
            logger.warning("主畫面更新失敗（%s）。", type(error).__name__)

    @update_dashboard.before_loop
    async def before_dashboard(self) -> None:
        await self.bot.wait_until_ready()
        await self.bot.chat_ready.wait()

    async def expire_message(self, message: discord.Message, delay: int) -> None:
        try:
            await asyncio.sleep(delay)
            await message.delete()
        except discord.NotFound:
            pass
        except discord.HTTPException as error:
            logger.warning("暫存訊息清理失敗（HTTP %s）。", error.status)
        finally:
            if self.cleanup_tasks.get(message.id) is asyncio.current_task():
                self.cleanup_tasks.pop(message.id, None)

    def schedule_cleanup(self, message: discord.Message) -> None:
        old = self.cleanup_tasks.pop(message.id, None)
        if old is not None:
            old.cancel()
        delay = temporary_lifetime(message)
        if delay is not None:
            self.cleanup_tasks[message.id] = asyncio.create_task(
                self.expire_message(message, delay)
            )

    @app_commands.command(name="help", description="看看助理能幫什麼忙，以及所有可用指令")
    async def help(self, interaction: discord.Interaction) -> None:
        view = HelpView(self.bot)
        try:
            await interaction.response.send_message(view=view)
            view.message = await interaction.original_response()
        except Exception:
            view.stop()
            raise

    @app_commands.command(name="clear", description="清除目前私訊中 Bot 發出的歷史訊息")
    async def clear(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        if self.clear_lock.locked():
            await interaction.edit_original_response(
                view=reply_view("正在清理", "我還在整理，等我一下！")
            )
            return

        async with self.clear_lock:
            original = await interaction.original_response()
            # 使用 Bot 權限更新進度，避免長時間清理超過 interaction token 的有效期。
            progress = interaction.channel.get_partial_message(original.id)
            await progress.edit(view=reply_view("🧹 清理中", "◌ 正在清除 Bot 舊訊息…"))
            deleted, error = await delete_bot_messages(
                interaction.channel,
                self.bot.user.id,
                before=discord.Object(id=interaction.id),
                keep_id=self.welcome_message_id,
                keep_ids={message.id for message in self.dashboard_messages.values()},
            )
            if error is not None:
                logger.warning("私訊清理中止（HTTP %s，Discord code %s）", error.status, error.code)
                await progress.edit(
                    view=reply_view(
                        "清理尚未完成",
                        f"⚠️ 已刪除 {deleted} 則 Bot 訊息。\n請點歡迎卡片的「清理訊息」重試。",
                    )
                )
                return
            await progress.edit(
                view=reply_view(
                    "✨ 整理好囉！",
                    f"✓ 已刪除 {deleted} 則 Bot 訊息。",
                )
            )
            await progress.delete(delay=10)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if self.bot.user is not None and message.author.id == self.bot.user.id:
            if (
                isinstance(message.channel, discord.DMChannel)
                and getattr(message.channel.recipient, "id", None) == self.bot.owner_id
            ):
                self.schedule_cleanup(message)
            return
        if (
            message.author.bot
            or not isinstance(message.channel, discord.DMChannel)
            or message.author.id != self.bot.owner_id
        ):
            return

        try:
            if self.startup_task is not None:
                await self.bot.chat_ready.wait()
            await message.channel.send(
                view=reply_view(self.bot.assistant_name, get_response(message.content))
            )
        except discord.HTTPException as error:
            # 不記錄訊息內容或完整 HTTP 錯誤，避免私訊進入日誌。
            logger.warning("私訊回覆失敗（HTTP %s，Discord code %s）", error.status, error.code)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if (
            self.bot.user is not None
            and after.author.id == self.bot.user.id
            and isinstance(after.channel, discord.DMChannel)
            and getattr(after.channel.recipient, "id", None) == self.bot.owner_id
        ):
            self.schedule_cleanup(after)


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(Assistant(bot))
