from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import discord

from .actions import invoke
from .cards import reply_view

if TYPE_CHECKING:
    from ..bot import PersonalEcho


class SecureModal(discord.ui.Modal):
    def __init__(self, bot: PersonalEcho, title: str) -> None:
        super().__init__(title=title, timeout=180)
        self.bot = bot

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await self.bot.tree.on_error(interaction, error)


class TodoAddModal(SecureModal):
    def __init__(self, bot: PersonalEcho) -> None:
        super().__init__(bot, "新增待辦")
        self.text = discord.ui.TextInput(max_length=200, placeholder="想記下什麼事？")
        self.due = discord.ui.TextInput(max_length=10, required=False, placeholder="YYYY-MM-DD")
        self.add_item(discord.ui.Label(text="待辦內容", component=self.text))
        self.add_item(
            discord.ui.Label(
                text="截止日", description="選填，留空代表沒有期限", component=self.due
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await invoke(
            self.bot,
            interaction,
            group="todo",
            name="add",
            text=self.text.value,
            due=self.due.value.strip() or None,
        )


class DailyAddModal(SecureModal):
    def __init__(self, bot: PersonalEcho) -> None:
        super().__init__(bot, "新增每日任務")
        self.text = discord.ui.TextInput(max_length=200, placeholder="每天想完成的一件事")
        self.add_item(discord.ui.Label(text="每日任務", component=self.text))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await invoke(self.bot, interaction, group="daily", name="add", text=self.text.value)


class GitHubAddModal(SecureModal):
    def __init__(self, bot: PersonalEcho) -> None:
        super().__init__(bot, "新增 GitHub 訂閱")
        self.repo = discord.ui.TextInput(
            max_length=200, placeholder="https://github.com/owner/repo"
        )
        self.add_item(discord.ui.Label(text="專案連結", component=self.repo))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await invoke(
            self.bot, interaction, group="github", name="add", repo=self.repo.value.strip()
        )


class DailyNoteModal(SecureModal):
    def __init__(self, bot: PersonalEcho, task_id: int, day: date, note: str) -> None:
        super().__init__(bot, "今日進度備註")
        self.task_id = task_id
        self.day = day
        self.note = discord.ui.TextInput(
            style=discord.TextStyle.paragraph, max_length=300, required=False, default=note
        )
        self.add_item(
            discord.ui.Label(
                text="今天的進度", description="留空清除今天的備註", component=self.note
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        cog = self.bot.get_cog("DailyCog")
        if cog is None or cog.store is None:
            raise ValueError("功能暫時無法使用，請稍後再試。")
        if not cog.store.set_note(self.task_id, self.day, self.note.value):
            raise ValueError("這件每日任務已停止，請回主畫面查看。")
        await self.bot.refresh_dashboard()
        await interaction.followup.send(view=reply_view("備註已儲存", "今天的進度記好囉！"))
