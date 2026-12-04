from __future__ import annotations

import asyncio
import logging
from contextlib import closing
from functools import partial
from io import BytesIO
from typing import TYPE_CHECKING

import discord

from ...charts.daily import render_progress
from ...services.daily import DailyProgress, DailyTasks
from ..cards import ACCENT_COLOUR, reply_view

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)


class DailyProgressView(discord.ui.LayoutView):
    def __init__(self, bot: PersonalEcho, store: DailyTasks, report: DailyProgress) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.store = store
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        summary = (
            f"完成 **{report.completed} / {report.total}** 次 · 完成率 **{report.rate:.0%}**"
            if report.total
            else "還沒有統計資料，先新增一件每日任務吧！"
        )
        card = discord.ui.Container(
            discord.ui.TextDisplay(
                f"## 📊 每日任務 · {'本週' if report.period == 'week' else '本月'}"
            ),
            discord.ui.TextDisplay(summary),
            discord.ui.MediaGallery(
                discord.MediaGalleryItem(
                    "attachment://daily-progress.png",
                    description=(
                        f"每日任務{'本週' if report.period == 'week' else '本月'}進度，"
                        f"{report.start} 至 {report.end}，完成 {report.completed} / {report.total} 次"
                    ),
                )
            ),
            accent_colour=ACCENT_COLOUR,
        )
        row = discord.ui.ActionRow()
        for period, name in (("week", "本週"), ("month", "本月")):
            button = discord.ui.Button(
                label=name,
                disabled=period == report.period,
                style=discord.ButtonStyle.primary
                if period == report.period
                else discord.ButtonStyle.secondary,
            )
            button.callback = partial(self.switch_period, period=period)
            row.add_item(button)
        refresh = discord.ui.Button(label="重新整理", emoji="🔄")
        refresh.callback = partial(self.switch_period, period=report.period)
        row.add_item(refresh)
        card.add_item(row)
        since = f"統計自 {report.tracked_from.isoformat()} · " if report.tracked_from else ""
        card.add_item(discord.ui.TextDisplay(f"-# {since}按鈕 3 分鐘內有效"))
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def switch_period(self, interaction: discord.Interaction, *, period: str) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("圖表已更新", "請點主畫面的「進度圖」取得最新進度。")
                )
                return
            report = self.store.progress(period)
            png = await asyncio.to_thread(render_progress, report)
            view = DailyProgressView(self.bot, self.store, report)
            view.message = interaction.message
            try:
                with closing(discord.File(BytesIO(png), filename="daily-progress.png")) as image:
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
                    logger.warning("無法更新逾時的每日任務圖表。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
