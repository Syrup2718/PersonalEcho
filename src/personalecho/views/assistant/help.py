from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from ..cards import ACCENT_COLOUR

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)

# fmt: off
HELP_PAGES = {
    "home": ("功能總覽", "✨",
        "📝 待辦　記下、完成、刪除\n"
        "☀️ 每日任務　勾選、備註、進度圖\n"
        "📌 GitHub　新 Issue 訂閱\n"
        "🧹 整理　清理訊息、檢查連線"
    ),
    "todo": ("待辦", "📝",
        "`/todo add`　新增\n"
        "`/todo deadline`　設定或清除截止日\n"
        "`/todo list`　查看與操作\n"
        "`/todo done`　標記完成\n"
        "`/todo remove`　刪除"
    ),
    "daily": ("每日任務", "☀️",
        "`/daily add`　新增\n"
        "`/daily list`　勾選今天的任務\n"
        "`/daily note`　寫下今日備註\n"
        "`/daily history`　歷史月曆與備註\n"
        "`/daily progress`　週月進度圖\n"
        "`/daily reminder`　設定提醒時間（預設 20:00）\n"
        "`/daily done`　標記今天完成\n"
        "`/daily remove`　停止每日重複"
    ),
    "github": ("GitHub", "📌",
        "`/github add`　訂閱專案\n"
        "`/github list`　查看訂閱\n"
        "`/github remove`　取消訂閱"
    ),
    "assistant": ("整理", "🧹",
        "`/clear`　清除 Bot 訊息（無法復原）\n"
        "`!ping`　檢查連線\n"
        "`/help`　功能說明"
    ),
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
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"## {discord.utils.escape_markdown(bot.assistant_name)}"),
                discord.ui.TextDisplay(f"### {emoji} {title}"),
                discord.ui.TextDisplay(body),
                discord.ui.Separator(),
                discord.ui.ActionRow(self.select),
                discord.ui.TextDisplay("-# 選單 3 分鐘內有效 · `/help` 重新開啟"),
                accent_colour=ACCENT_COLOUR,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def choose(self, interaction: discord.Interaction) -> None:
        category = self.select.values[0]
        if category not in HELP_PAGES:
            raise ValueError("請重新開啟 `/help` 選擇分類。")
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
