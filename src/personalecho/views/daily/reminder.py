from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import discord

from ...services.reminders import Reminders
from ..cards import ACCENT_COLOUR
from ..settings import SettingsView

if TYPE_CHECKING:
    from ...bot import PersonalEcho


class DailyReminderView(SettingsView):
    def __init__(self, bot: PersonalEcho, store: Reminders) -> None:
        super().__init__(bot)
        self.store = store
        at, enabled = store.daily_settings()
        custom = discord.ui.Button(label="修改時間", emoji="🕗", style=discord.ButtonStyle.primary)
        custom.callback = self.custom_time
        toggle = discord.ui.Button(label="暫停提醒" if enabled else "啟用提醒")
        toggle.callback = partial(self.apply, enabled=not enabled)
        reset = discord.ui.Button(label="預設 20:00", disabled=at == "20:00")
        reset.callback = partial(self.apply, time="20:00")
        finish = discord.ui.Button(label="完成", emoji="✓")
        finish.callback = self.finish
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## 🔔 每日任務提醒"),
                discord.ui.TextDisplay(f"### {at} · {'啟用中' if enabled else '已暫停'}"),
                discord.ui.TextDisplay("台灣時間 · 只提醒當天未完成的任務"),
                discord.ui.Separator(),
                discord.ui.ActionRow(custom, toggle, reset, finish),
                discord.ui.TextDisplay("-# 按鈕 3 分鐘內有效 · `/daily reminder` 重新開啟"),
                accent_colour=ACCENT_COLOUR,
            )
        )

    async def custom_time(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(ReminderTimeModal(self))

    async def apply(
        self,
        interaction: discord.Interaction,
        *,
        time: str | None = None,
        enabled: bool | None = None,
    ) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                raise ValueError("設定卡片已失效，請重新開啟 `/daily reminder`。")
            self.store.set_daily(time, enabled)
            view = DailyReminderView(self.bot, self.store)
            view.message = interaction.message
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise
            self.closed = True
            self.stop()


class ReminderTimeModal(discord.ui.Modal):
    def __init__(self, panel: DailyReminderView) -> None:
        super().__init__(title="每日提醒時間", timeout=180)
        self.panel = panel
        self.input = discord.ui.TextInput(
            placeholder="20:00",
            default=panel.store.daily_settings()[0],
            min_length=5,
            max_length=5,
        )
        self.add_item(
            discord.ui.Label(
                text="台灣時間",
                description="24 小時制 HH:mm，例如 21:30",
                component=self.input,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.panel.interaction_check(interaction)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.panel.apply(interaction, time=self.input.value.strip())

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await self.panel.bot.tree.on_error(interaction, error)
