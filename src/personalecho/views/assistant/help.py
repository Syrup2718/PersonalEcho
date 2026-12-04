from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING

import discord

from ..actions import action_button, form_button
from ..cards import ACCENT_COLOUR, reply_view
from ..daily.records import open_records
from ..forms import DailyAddModal, GitHubAddModal, TodoAddModal

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)

# fmt: off
HELP_PAGES = {
    "home": ("功能總覽", "✨",
        "📝 待辦　記下、完成、刪除\n"
        "☀️ 每日任務　勾選、備註、進度圖\n"
        "📌 GitHub　新 Issue 訂閱\n"
        "🧹 整理　清理暫時訊息"
    ),
    "todo": ("待辦", "📝", "記下要做的事，在清單中完成、調整截止日或刪除。"),
    "daily": ("每日任務", "☀️", "每天勾選完成，也能寫備註、看紀錄與設定提醒。"),
    "github": ("GitHub", "📌", "選擇想追蹤的專案，新 Issue 出現時通知你。"),
    "assistant": ("整理", "🧹", "清除暫時訊息，保留主畫面、GitHub 通知與所有資料。"),
}
# fmt: on


class HelpView(discord.ui.LayoutView):
    def __init__(self, bot: PersonalEcho, category: str = "home") -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.message = None
        title, emoji, body = HELP_PAGES[category]
        self.select = discord.ui.Select(
            placeholder="選擇想看的功能",
            options=[
                discord.SelectOption(label=name, emoji=icon, value=key, default=key == category)
                for key, (name, icon, _) in HELP_PAGES.items()
            ],
        )
        self.select.callback = self.choose
        card = discord.ui.Container(
            discord.ui.TextDisplay(f"## {discord.utils.escape_markdown(bot.assistant_name)}"),
            discord.ui.TextDisplay(f"### {emoji} {title}"),
            discord.ui.TextDisplay(body),
            discord.ui.Separator(),
            discord.ui.ActionRow(self.select),
            discord.ui.TextDisplay("-# 選擇分類即可操作 · 3 分鐘後移除"),
            accent_colour=ACCENT_COLOUR,
        )
        actions = []
        if category == "todo":
            actions = [
                form_button(bot, "新增待辦", TodoAddModal),
                action_button(bot, "待辦清單", group="todo", name="list"),
            ]
        elif category == "daily":
            records = discord.ui.Button(label="歷史紀錄")
            records.callback = partial(open_records, bot)
            actions = [
                form_button(bot, "新增任務", DailyAddModal),
                action_button(bot, "每日清單", group="daily", name="list"),
                action_button(bot, "進度圖", group="daily", name="progress"),
                action_button(bot, "提醒設定", group="daily", name="reminder"),
                records,
            ]
        elif category == "github":
            actions = [
                form_button(bot, "新增訂閱", GitHubAddModal),
                action_button(bot, "訂閱清單", group="github", name="list"),
                action_button(bot, "取消訂閱", group="github", name="remove"),
            ]
        elif category == "assistant":
            ping = discord.ui.Button(label="測試連線")
            ping.callback = self.check_connection
            actions = [action_button(bot, "清理訊息", name="clear", emoji="🧹"), ping]
        if actions:
            card.add_item(discord.ui.ActionRow(*actions))
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def check_connection(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(view=reply_view("連線正常", "我在！連線一切正常。"))

    async def choose(self, interaction: discord.Interaction) -> None:
        category = self.select.values[0]
        if category not in HELP_PAGES:
            raise ValueError("請點歡迎卡片的「說明」重新選擇分類。")
        view = HelpView(self.bot, category)
        view.message = interaction.message
        try:
            await interaction.response.edit_message(view=view)
        except Exception:
            view.stop()
            raise
        self.stop()

    async def on_timeout(self) -> None:
        self.select.disabled = True
        if self.message is not None:
            try:
                await self.message.delete()
            except discord.NotFound:
                pass
            except discord.HTTPException:
                logger.warning("無法更新逾時的說明選單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
