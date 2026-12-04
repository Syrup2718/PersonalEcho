from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord.ext import commands, tasks

from ..services.daily import TAIPEI
from ..services.reminders import Reminders
from ..views.cards import reply_view
from ..views.daily.list import DAILY_PER_PAGE, DailyListView
from ..views.todo.list import TODOS_PER_PAGE, TodoListView

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)


class RemindersCog(commands.Cog):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.store = None

    async def cog_load(self) -> None:
        self.store = Reminders(Path.cwd() / "data" / "reminders.sqlite3")
        self.check_reminders.start()

    async def cog_unload(self) -> None:
        self.check_reminders.cancel()
        task = self.check_reminders.get_task()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if self.store is not None:
            self.store.db.close()
            self.store = None

    async def send(self, view: discord.ui.LayoutView) -> None:
        try:
            user = self.bot.get_user(self.bot.owner_id) or await self.bot.fetch_user(
                self.bot.owner_id
            )
            view.message = await user.send(
                view=view, allowed_mentions=discord.AllowedMentions.none()
            )
        except Exception:
            view.stop()
            raise

    async def remind_todos(self, now: datetime, *, due_only: bool = False) -> None:
        day = now.date()
        kind = "due" if due_only else "todo"
        if now.hour < 8 or (not due_only and self.store.sent(kind, day)):
            return
        cog = self.bot.get_cog("TodoCog")
        if cog is None or cog.store is None:
            return
        pending = [task for task in cog.store.list_tasks() if not task.done]
        tomorrow = day + timedelta(days=1)
        if due_only:
            pending = [task for task in pending if task.due == tomorrow]
        remaining = [
            task
            for task in pending
            if not self.store.sent(kind, day, f"{task.id}:{task.due}" if due_only else str(task.id))
        ]
        if not pending and not due_only:
            await self.send(reply_view("☀️ 早安！", "今天沒有未完成的待辦。"))
        for offset in range(0, len(remaining), TODOS_PER_PAGE):
            view = TodoListView(
                self.bot,
                cog.store,
                remaining,
                offset,
                reminder="🔔 明天到期" if due_only else "☀️ 早安 · 今日待辦",
                today=day,
            )
            await self.send(view)
            batch = remaining[offset : offset + TODOS_PER_PAGE]
            self.store.mark_sent(
                kind, day, [f"{task.id}:{task.due}" if due_only else str(task.id) for task in batch]
            )
            self.store.mark_sent(
                "due", day, [f"{task.id}:{task.due}" for task in batch if task.due == tomorrow]
            )
        if not due_only:
            self.store.mark_sent(kind, day, ["digest"])

    async def remind_daily(self, now: datetime) -> None:
        at, enabled = self.store.daily_settings()
        day = now.date()
        if not enabled or now.strftime("%H:%M") < at or self.store.sent("daily", day):
            return
        cog = self.bot.get_cog("DailyCog")
        if cog is None or cog.store is None:
            return
        pending = [task for task in cog.store.list_tasks(day) if not task.done]
        remaining = [task for task in pending if not self.store.sent("daily", day, str(task.id))]
        for offset in range(0, len(remaining), DAILY_PER_PAGE):
            view = DailyListView(self.bot, cog.store, remaining, day, offset, reminder=True)
            await self.send(view)
            self.store.mark_sent(
                "daily", day, [str(task.id) for task in remaining[offset : offset + DAILY_PER_PAGE]]
            )
        self.store.mark_sent("daily", day, ["digest"])

    @tasks.loop(minutes=1)
    async def check_reminders(self) -> None:
        now = datetime.now(TAIPEI)
        for kind in ("todo", "due", "daily"):
            try:
                if kind == "daily":
                    await self.remind_daily(now)
                else:
                    await self.remind_todos(now, due_only=kind == "due")
            except Exception as error:
                logger.warning("提醒發送失敗：%s（%s），下次重試。", kind, type(error).__name__)

    @check_reminders.before_loop
    async def before_reminders(self) -> None:
        await self.bot.wait_until_ready()
        await self.bot.chat_ready.wait()


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(RemindersCog(bot))
