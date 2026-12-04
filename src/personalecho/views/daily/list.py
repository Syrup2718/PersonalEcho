from __future__ import annotations

import asyncio
import logging
from datetime import date
from functools import partial
from typing import TYPE_CHECKING

import discord

from ...services.daily import DailyTask, DailyTasks
from ...services.messages import CARD_IDS
from ..actions import action_button, form_button
from ..cards import ACCENT_COLOUR, progress_meter, reply_view
from ..forms import DailyAddModal, DailyNoteModal
from .records import open_records

if TYPE_CHECKING:
    from ...bot import PersonalEcho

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
        *,
        reminder: bool = False,
        permanent: bool = False,
    ) -> None:
        super().__init__(timeout=None if permanent else 180)
        self.permanent = permanent
        self.bot = bot
        self.store = store
        self.day = day
        self.offset = offset
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        images = []
        if permanent:
            images.append(
                discord.ui.MediaGallery(
                    discord.MediaGalleryItem(
                        "attachment://daily.png",
                        description="淡紫色小助理、日曆與小芽",
                    )
                )
            )
        card = discord.ui.Container(
            *images,
            discord.ui.TextDisplay("## 🌙 每日任務提醒" if reminder else "## ☀️ 每日任務"),
            discord.ui.TextDisplay(
                f"{progress_meter(sum(task.done for task in tasks), len(tasks))} 已完成\n"
                f"-# {day.isoformat()} · 台灣時間"
                if not reminder
                else f"{day.isoformat()} · 還有 **{len(tasks)}** 件未完成"
            ),
            discord.ui.Separator(),
            accent_colour=ACCENT_COLOUR,
        )
        if not tasks:
            card.add_item(discord.ui.TextDisplay("還沒有每日任務，先加一件小習慣吧。"))
        for index, task in enumerate(tasks[offset : offset + DAILY_PER_PAGE]):
            if index:
                card.add_item(discord.ui.Separator())
            status = "✅" if task.done else "⬜"
            text = f"### {status} #{task.id} · {discord.utils.escape_markdown(task.text)}"
            if task.note:
                text += f"\n備註：{discord.utils.escape_markdown(task.note)}"
            card.add_item(discord.ui.TextDisplay(text))
            check = discord.ui.Button(
                label="取消勾選" if task.done else "完成",
                style=discord.ButtonStyle.secondary if task.done else discord.ButtonStyle.primary,
            )
            check.callback = partial(self.check_task, task_id=task.id, done=not task.done)
            note = discord.ui.Button(label="備註")
            note.callback = partial(self.open_note, task_id=task.id)
            record = action_button(
                bot, "紀錄", group="daily", name="history", parameters={"task_id": task.id}
            )
            stop = action_button(
                bot, "停止", group="daily", name="remove", parameters={"task_id": task.id}
            )
            card.add_item(discord.ui.ActionRow(check, note, record, stop))
        card.add_item(discord.ui.Separator())
        reminder_button = discord.ui.Button(label="提醒設定", emoji="🔔")
        reminder_button.callback = self.open_reminder
        progress_button = discord.ui.Button(label="進度圖", emoji="📊")
        progress_button.callback = self.open_progress
        records = discord.ui.Button(label="歷史紀錄", emoji="📒")
        records.callback = partial(open_records, bot)
        card.add_item(
            discord.ui.ActionRow(
                form_button(bot, "新增任務", DailyAddModal, emoji="➕"),
                progress_button,
                reminder_button,
                records,
            )
        )
        if permanent:
            card.id = CARD_IDS["daily"]
        if permanent and len(tasks) > DAILY_PER_PAGE:
            row = discord.ui.ActionRow()
            for label, page, disabled in (
                ("上一頁", max(0, offset - DAILY_PER_PAGE), offset == 0),
                ("下一頁", offset + DAILY_PER_PAGE, offset + DAILY_PER_PAGE >= len(tasks)),
            ):
                button = discord.ui.Button(label=label, disabled=disabled)
                button.callback = partial(self.change_page, offset=page)
                row.add_item(button)
            card.add_item(row)
        card.add_item(
            discord.ui.TextDisplay(
                (
                    f"-# 第 {offset // DAILY_PER_PAGE + 1} / {(len(tasks) + DAILY_PER_PAGE - 1) // DAILY_PER_PAGE} 頁 · "
                    if len(tasks) > DAILY_PER_PAGE
                    else "-# "
                )
                + ("常駐清單 · 自動更新" if permanent else "3 分鐘後自動移除")
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await self.bot.tree.interaction_check(interaction):
            return False
        if self.day != self.store.today():
            if self.permanent:
                await interaction.response.defer()
                await self.bot.refresh_dashboard(kind="daily")
                return False
            await interaction.response.send_message(
                view=reply_view("新的一天開始囉！", "請回到主畫面，再記錄今天的進度吧。")
            )
            return False
        return True

    async def change_page(self, interaction: discord.Interaction, *, offset: int) -> None:
        await interaction.response.defer()
        await self.bot.refresh_dashboard(kind="daily", offset=offset)

    async def open_note(self, interaction: discord.Interaction, *, task_id: int) -> None:
        task = next((task for task in self.store.list_tasks(self.day) if task.id == task_id), None)
        if task is None:
            raise ValueError("這件每日任務已停止，請回主畫面查看。")
        await interaction.response.send_modal(
            DailyNoteModal(self.bot, task_id, self.day, task.note)
        )

    async def open_reminder(self, interaction: discord.Interaction) -> None:
        cog = self.bot.get_cog("DailyCog")
        if cog is None:
            raise ValueError("功能暫時無法使用，請稍後再試。")
        await cog.reminder.callback(cog, interaction)

    async def open_progress(self, interaction: discord.Interaction) -> None:
        cog = self.bot.get_cog("DailyCog")
        if cog is None:
            raise ValueError("功能暫時無法使用，請稍後再試。")
        await cog.progress.callback(cog, interaction)

    async def check_task(
        self, interaction: discord.Interaction, *, task_id: int, done: bool
    ) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("清單已更新", "請回到主畫面查看最新進度。")
                )
                return
            self.store.set_done(task_id, self.day, done)
            if self.permanent:
                await self.bot.refresh_dashboard(kind="daily")
                return
            await self.bot.refresh_dashboard()
            tasks = self.store.list_tasks(self.day)
            if tasks:
                offset = min(self.offset, (len(tasks) - 1) // DAILY_PER_PAGE * DAILY_PER_PAGE)
                view = DailyListView(self.bot, self.store, tasks, self.day, offset)
                view.message = interaction.message
            else:
                view = reply_view("還沒有每日任務", "按主畫面的「新增任務」，一起養成小習慣吧！")
            self.closed = True
            self.stop()
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise

    async def on_timeout(self) -> None:
        if self.permanent:
            return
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
                    logger.warning("無法更新逾時的每日任務清單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
