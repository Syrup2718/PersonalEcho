from __future__ import annotations

import asyncio
import logging
from datetime import date
from functools import partial
from typing import TYPE_CHECKING

import discord

from ..services.daily import DailyEntry, DailyTask, DailyTasks
from .cards import card_view, reply_view

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)
DAILY_PER_PAGE = 3


class DailyListView(discord.ui.LayoutView):
    def __init__(
        self,
        bot: PersonalEcho,
        store: DailyTasks,
        tasks: list[DailyTask],
        day: date,
        offset: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.store = store
        self.day = day
        self.offset = offset
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        card = discord.ui.Container(
            discord.ui.TextDisplay("## ☀️ 每日任務"),
            discord.ui.TextDisplay(
                f"{day.isoformat()} · 台灣時間 · 已完成 **{sum(task.done for task in tasks)} / {len(tasks)}**"
            ),
            discord.ui.Separator(),
            accent_colour=discord.Colour.blurple(),
        )
        for task in tasks[offset : offset + DAILY_PER_PAGE]:
            status = "✅" if task.done else "⬜"
            card.add_item(
                discord.ui.TextDisplay(
                    f"### {status} #{task.id} · {discord.utils.escape_markdown(task.text)}"
                )
            )
            if task.note:
                card.add_item(
                    discord.ui.TextDisplay(f"備註：{discord.utils.escape_markdown(task.note)}")
                )
            check = discord.ui.Button(
                label=f"取消勾選 #{task.id}" if task.done else f"完成 #{task.id}",
                style=discord.ButtonStyle.secondary if task.done else discord.ButtonStyle.success,
            )
            check.callback = partial(self.check_task, task_id=task.id, done=not task.done)
            card.add_item(discord.ui.ActionRow(check))
        card.add_item(discord.ui.Separator())
        # fmt: off
        card.add_item(discord.ui.TextDisplay(
            "`/daily add`　新增每天要做的事\n"
            "`/daily note`　寫下今天的進度\n"
            "`/daily progress`　看看週月圖表\n"
            "`/daily history`　看看過去的紀錄"
        ))
        # fmt: on
        card.add_item(
            discord.ui.TextDisplay(
                f"-# 每天午夜換日 · 第 {offset // DAILY_PER_PAGE + 1} / {(len(tasks) + DAILY_PER_PAGE - 1) // DAILY_PER_PAGE} 頁 · 按鈕 3 分鐘內有效"
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await self.bot.tree.interaction_check(interaction):
            return False
        if self.day != self.store.today():
            await interaction.response.send_message(
                view=reply_view("新的一天開始囉！", "重新開啟 `/daily list`，再記錄今天的進度吧。")
            )
            return False
        return True

    async def check_task(
        self, interaction: discord.Interaction, *, task_id: int, done: bool
    ) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("清單已更新", "用 `/daily list` 看看最新進度吧！")
                )
                return
            self.store.set_done(task_id, self.day, done)
            tasks = self.store.list_tasks(self.day)
            if tasks:
                offset = min(self.offset, (len(tasks) - 1) // DAILY_PER_PAGE * DAILY_PER_PAGE)
                view = DailyListView(self.bot, self.store, tasks, self.day, offset)
                view.message = interaction.message
            else:
                view = reply_view("還沒有每日任務", "用 `/daily add`，一起養成一個小習慣吧！")
            self.closed = True
            self.stop()
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise

    async def on_timeout(self) -> None:
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            for item in self.walk_children():
                if isinstance(item, discord.ui.Button):
                    item.disabled = True
            if self.message is not None:
                try:
                    await self.message.edit(view=self)
                except discord.HTTPException:
                    logger.warning("無法更新逾時的每日任務清單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)


def history_view(
    task_id: int, text: str, entries: list[DailyEntry], offset: int
) -> discord.ui.LayoutView:
    items = [
        discord.ui.TextDisplay("## 📒 每日任務紀錄"),
        discord.ui.TextDisplay(f"**#{task_id}** · {discord.utils.escape_markdown(text)}"),
        discord.ui.Separator(),
    ]
    for entry in entries[offset : offset + DAILY_PER_PAGE]:
        status = "✅ 已完成" if entry.done else "⬜ 未完成"
        items.append(discord.ui.TextDisplay(f"### {entry.day} · {status}"))
        if entry.note:
            items.append(discord.ui.TextDisplay(discord.utils.escape_markdown(entry.note)))
    items.append(
        discord.ui.TextDisplay(
            f"-# 台灣時間 · 僅列有操作的日期 · 第 {offset // DAILY_PER_PAGE + 1} / {(len(entries) + DAILY_PER_PAGE - 1) // DAILY_PER_PAGE} 頁"
        )
    )
    return card_view(*items)
