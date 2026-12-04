from __future__ import annotations

import asyncio
from contextlib import closing
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ..charts.daily import render_progress
from ..services.daily import DailyTasks
from ..views.cards import reply_view
from ..views.daily.history import DailyHistoryView
from ..views.daily.list import DAILY_PER_PAGE, DailyListView
from ..views.daily.progress import DailyProgressView
from ..views.daily.reminder import DailyReminderView

if TYPE_CHECKING:
    from ..bot import PersonalEcho


class DailyCog(
    commands.GroupCog, group_name="daily", group_description="每天重複的小任務與進度紀錄"
):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.store = None

    async def cog_load(self) -> None:
        self.store = DailyTasks(Path.cwd() / "data" / "daily.sqlite3")

    async def cog_unload(self) -> None:
        if self.store is not None:
            self.store.db.close()
            self.store = None

    @app_commands.command(name="reminder", description="查看或設定每日任務提醒，預設晚上 20:00")
    @app_commands.describe(time="台灣時間 HH:mm，例如 20:00", enabled="是否啟用每日提醒")
    async def reminder(
        self,
        interaction: discord.Interaction,
        time: str | None = None,
        enabled: bool | None = None,
    ) -> None:
        await interaction.response.defer(thinking=True)
        reminders = self.bot.get_cog("RemindersCog")
        if reminders is None:
            raise ValueError("提醒功能尚未就緒，稍後再試。")
        reminders.store.set_daily(time, enabled)
        view = DailyReminderView(self.bot, reminders.store)
        try:
            view.message = await interaction.followup.send(view=view, wait=True)
        except Exception:
            view.stop()
            raise

    @app_commands.command(name="add", description="新增一件每天都要做的事")
    @app_commands.describe(text="每日任務內容，最多 200 個字元")
    async def add(self, interaction: discord.Interaction, text: str) -> None:
        await interaction.response.defer(thinking=True)
        task = self.store.add(text)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "每天都幫你記著！", f"**#{task.id}** · {discord.utils.escape_markdown(task.text)}"
            )
        )

    @app_commands.command(name="list", description="查看今天的每日任務，直接勾選完成")
    async def list_tasks(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        if await self.bot.refresh_dashboard(kind="daily"):
            message = self.bot.get_cog("Assistant").dashboard_messages["daily"]
            await interaction.followup.send(
                view=reply_view("☀️ 每日任務", f"[回到常駐清單]({message.jump_url})")
            )
            return
        day = self.store.today()
        tasks = self.store.list_tasks(day)
        if not tasks:
            await interaction.followup.send(
                view=reply_view("還沒有每日任務", "用 `/daily add`，一起養成一個小習慣吧！")
            )
            return
        for offset in range(0, len(tasks), DAILY_PER_PAGE):
            view = DailyListView(self.bot, self.store, tasks, day, offset)
            try:
                view.message = await interaction.followup.send(view=view, wait=True)
            except Exception:
                view.stop()
                raise

    @app_commands.command(name="done", description="將每日任務標記為今天完成")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="每日任務編號")
    async def done(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1]
    ) -> None:
        await interaction.response.defer(thinking=True)
        found = self.store.set_done(task_id, self.store.today(), True)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "今天又完成一件事！" if found else "找不到這件每日任務",
                f"**#{task_id}** 已勾選，明天繼續！"
                if found
                else "用 `/daily list` 看看任務編號吧。",
            )
        )

    @app_commands.command(name="note", description="寫下今天的進度備註；不填 text 則清除今天備註")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="每日任務編號", text="今日進度，最多 300 個字元；留空清除")
    async def note(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1], text: str = ""
    ) -> None:
        await interaction.response.defer(thinking=True)
        found = self.store.set_note(task_id, self.store.today(), text)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                ("今天的進度記好囉！" if text.strip() else "今天的備註已清除")
                if found
                else "找不到這件每日任務",
                f"**#{task_id}** · {discord.utils.escape_markdown(text.strip())}"
                if found and text.strip()
                else "用 `/daily list` 查看今天的任務。",
            )
        )

    @app_commands.command(name="remove", description="停止每日重複，保留過去的進度紀錄")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="要停止的每日任務編號")
    async def remove(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1]
    ) -> None:
        await interaction.response.defer(thinking=True)
        found = self.store.remove(task_id)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "這件事先不重複囉！" if found else "找不到這件每日任務",
                f"**#{task_id}** 已停止，過去的備註仍可用 `/daily history` 查看。"
                if found
                else "用 `/daily list` 看看任務編號吧。",
            )
        )

    @app_commands.command(name="progress", description="以圖表查看本週或本月的每日任務完成進度")
    @app_commands.describe(period="統計期間，預設本週")
    @app_commands.choices(
        period=[
            app_commands.Choice(name="本週", value="week"),
            app_commands.Choice(name="本月", value="month"),
        ]
    )
    async def progress(self, interaction: discord.Interaction, period: str = "week") -> None:
        await interaction.response.defer(thinking=True)
        report = self.store.progress(period)
        png = await asyncio.to_thread(render_progress, report)
        view = DailyProgressView(self.bot, self.store, report)
        try:
            with closing(discord.File(BytesIO(png), filename="daily-progress.png")) as image:
                view.message = await interaction.followup.send(view=view, file=image, wait=True)
        except Exception:
            view.stop()
            raise

    @app_commands.command(name="history", description="查看指定每日任務過去的完成與備註紀錄")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="每日任務編號，已停止的任務也能查詢")
    async def history(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1]
    ) -> None:
        await interaction.response.defer(thinking=True)
        result = self.store.history(task_id)
        if result is None:
            await interaction.followup.send(
                view=reply_view("找不到這件每日任務", "確認一下任務編號吧。")
            )
            return
        text, entries = result
        if not entries:
            await interaction.followup.send(
                view=reply_view(
                    "還沒有進度紀錄", f"**#{task_id}** · {discord.utils.escape_markdown(text)}"
                )
            )
            return
        view = DailyHistoryView(self.bot, task_id, text, entries, self.store.today())
        try:
            png = await view.image()
            with closing(discord.File(BytesIO(png), filename="daily-history.png")) as image:
                view.message = await interaction.followup.send(view=view, file=image, wait=True)
        except Exception:
            view.stop()
            raise


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(DailyCog(bot))
