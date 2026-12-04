from __future__ import annotations

import asyncio
import logging
from contextlib import closing
from datetime import date
from functools import partial
from io import BytesIO
from typing import TYPE_CHECKING

import discord

from ...charts.daily import render_history
from ...services.daily import DailyEntry
from ..cards import ACCENT_COLOUR, reply_view

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)
NOTES_PER_PAGE = 3


class DailyHistoryView(discord.ui.LayoutView):
    def __init__(
        self,
        bot: PersonalEcho,
        task_id: int,
        text: str,
        entries: list[DailyEntry],
        today: date,
        month: date | None = None,
        offset: int = 0,
    ) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.task_id = task_id
        self.text = text
        self.entries = entries
        self.today = today
        self.month = (month or today).replace(day=1)
        self.offset = offset
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        self.months = sorted(
            {today.replace(day=1)}
            | {date.fromisoformat(entry.day).replace(day=1) for entry in entries}
        )
        monthly = [entry for entry in entries if entry.day[:7] == self.month.isoformat()[:7]]
        notes = sorted(
            (entry for entry in monthly if entry.note), key=lambda entry: entry.day, reverse=True
        )
        card = discord.ui.Container(
            discord.ui.TextDisplay("## 📒 每日任務紀錄"),
            discord.ui.TextDisplay(f"**#{task_id}** · {discord.utils.escape_markdown(text)}"),
            discord.ui.TextDisplay(
                f"{self.month:%Y/%m} · 完成 **{sum(e.done for e in monthly)}** 天"
            ),
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(
                    "attachment://daily-history.png",
                    description=f"{self.month:%Y年%m月}任務完成月曆；— 代表無操作紀錄。",
                )
            ),
            accent_colour=ACCENT_COLOUR,
        )
        for entry in notes[offset : offset + NOTES_PER_PAGE]:
            card.add_item(
                discord.ui.TextDisplay(
                    f"**{entry.day}** · {'已完成' if entry.done else '未完成'}\n"
                    f"{discord.utils.escape_markdown(entry.note)}"
                )
            )
        if not notes:
            card.add_item(discord.ui.TextDisplay("-# 本月沒有備註"))
        index = self.months.index(self.month)
        row = discord.ui.ActionRow()
        for label, target, disabled, page in (
            ("較早月份", self.months[max(0, index - 1)], index == 0, 0),
            (
                "較新月份",
                self.months[min(len(self.months) - 1, index + 1)],
                index == len(self.months) - 1,
                0,
            ),
            ("上一頁備註", self.month, offset == 0, max(0, offset - NOTES_PER_PAGE)),
            (
                "下一頁備註",
                self.month,
                offset + NOTES_PER_PAGE >= len(notes),
                offset + NOTES_PER_PAGE,
            ),
        ):
            button = discord.ui.Button(
                label=label, disabled=disabled, style=discord.ButtonStyle.secondary
            )
            button.callback = partial(self.navigate, month=target, offset=page)
            row.add_item(button)
        card.add_item(row)
        card.add_item(
            discord.ui.TextDisplay(
                f"-# — 無操作紀錄 · 備註 {offset // NOTES_PER_PAGE + 1}/{max(1, (len(notes) + NOTES_PER_PAGE - 1) // NOTES_PER_PAGE)} 頁 · 按鈕 3 分鐘內有效"
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def image(self) -> bytes:
        states = {entry.day: entry.done for entry in self.entries}
        return await asyncio.to_thread(render_history, states, self.month, self.today)

    async def navigate(self, interaction: discord.Interaction, *, month: date, offset: int) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("紀錄已更新", "用 `/daily history` 重新開啟吧。")
                )
                return
            view = DailyHistoryView(
                self.bot, self.task_id, self.text, self.entries, self.today, month, offset
            )
            view.message = interaction.message
            try:
                png = await view.image()
                with closing(discord.File(BytesIO(png), filename="daily-history.png")) as image:
                    await interaction.edit_original_response(view=view, attachments=[image])
            except Exception:
                view.stop()
                raise
            self.closed = True
            self.stop()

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
                    await self.message.delete()
                except discord.NotFound:
                    pass
                except discord.HTTPException:
                    logger.warning("無法更新逾時的歷史月曆。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
