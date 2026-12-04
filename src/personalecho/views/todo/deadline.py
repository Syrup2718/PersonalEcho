from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING

import discord

from ...services.daily import TAIPEI
from ...services.todos import Todo, Todos
from ..cards import ACCENT_COLOUR
from ..settings import SettingsView

if TYPE_CHECKING:
    from ...bot import PersonalEcho


class DeadlineView(SettingsView):
    def __init__(self, bot: PersonalEcho, store: Todos, task: Todo) -> None:
        super().__init__(bot)
        self.store = store
        self.task = task
        row = discord.ui.ActionRow()
        for label, offset in (("今天", 0), ("明天", 1), ("一週後", 7)):
            button = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary)
            button.callback = partial(self.choose_day, offset=offset)
            row.add_item(button)
        custom = discord.ui.Button(label="自訂日期", emoji="📅", style=discord.ButtonStyle.primary)
        custom.callback = self.custom_date
        clear = discord.ui.Button(label="清除", disabled=task.due is None)
        clear.callback = partial(self.apply, due=None)
        row.add_item(custom)
        row.add_item(clear)
        finish = discord.ui.Button(label="完成", emoji="✓")
        finish.callback = self.finish
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## 📅 待辦截止日"),
                discord.ui.TextDisplay(
                    f"**#{task.id}** · {discord.utils.escape_markdown(task.text)}"
                ),
                discord.ui.TextDisplay(f"### {task.due.isoformat() if task.due else '未設定'}"),
                discord.ui.Separator(),
                row,
                discord.ui.ActionRow(finish),
                discord.ui.TextDisplay("-# 台灣日期 · 點選立即儲存 · 按鈕 3 分鐘內有效"),
                accent_colour=ACCENT_COLOUR,
            )
        )

    async def choose_day(self, interaction: discord.Interaction, *, offset: int) -> None:
        due = (datetime.now(TAIPEI).date() + timedelta(days=offset)).isoformat()
        await self.apply(interaction, due=due)

    async def custom_date(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(DeadlineModal(self))

    async def apply(self, interaction: discord.Interaction, *, due: str | None) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                raise ValueError("設定卡片已失效，請重新開啟 `/todo deadline`。")
            if not self.store.set_due(self.task.id, due):
                raise ValueError("這件待辦已被刪除，請重新開啟 `/todo list`。")
            await self.bot.refresh_dashboard()
            task = next(task for task in self.store.list_tasks() if task.id == self.task.id)
            view = DeadlineView(self.bot, self.store, task)
            view.message = interaction.message
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise
            self.closed = True
            self.stop()


class DeadlineModal(discord.ui.Modal):
    def __init__(self, panel: DeadlineView) -> None:
        super().__init__(title="設定截止日", timeout=180)
        self.panel = panel
        self.input = discord.ui.TextInput(
            placeholder="YYYY-MM-DD",
            default=panel.task.due.isoformat() if panel.task.due else None,
            max_length=10,
            required=False,
        )
        self.add_item(
            discord.ui.Label(
                text="截止日期",
                description="例如 2026-12-10；留空清除",
                component=self.input,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.panel.interaction_check(interaction)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.panel.apply(interaction, due=self.input.value.strip() or None)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await self.panel.bot.tree.on_error(interaction, error)
