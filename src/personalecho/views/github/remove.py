from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import discord

from ...services.subscriptions import Subscriptions
from ..cards import ACCENT_COLOUR, reply_view, repo_link

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)


class RemoveSubscriptionView(discord.ui.LayoutView):
    def __init__(
        self,
        bot: PersonalEcho,
        subscriptions: Subscriptions,
        repos: list[str],
        *,
        page: int = 1,
        pages: int = 1,
    ) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.subscriptions = subscriptions
        self.repos = repos
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        self.select = discord.ui.Select(
            placeholder="選擇要取消的專案",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=repo.split("/", 1)[1], description=repo.split("/", 1)[0], value=str(index)
                )
                for index, repo in enumerate(repos)
            ],
        )
        self.select.callback = self.choose
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("## 取消 GitHub 訂閱"),
                discord.ui.TextDisplay("哪個專案先不追了？選取後立即取消。"),
                discord.ui.Separator(),
                discord.ui.ActionRow(self.select),
                discord.ui.TextDisplay(f"-# 3 分鐘內有效 · 第 {page} / {pages} 頁"),
                accent_colour=ACCENT_COLOUR,
            )
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def choose(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("選單已失效", "這張選單用過囉，再開一次 `/github remove` 吧！")
                )
                return
            index = int(self.select.values[0])
            if not 0 <= index < len(self.repos):
                raise ValueError("選項無效，請重新執行 /github remove。")
            name, removed = await self.subscriptions.remove(self.repos[index])
            self.closed = True
            self.stop()
            await interaction.edit_original_response(
                view=reply_view(
                    "已取消訂閱" if removed else "此訂閱已被移除",
                    f"{repo_link(name)}\n這個專案先不追蹤囉。",
                ),
            )

    async def on_timeout(self) -> None:
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.message is not None:
                try:
                    await self.message.edit(
                        view=reply_view("選單已逾時", "再開一次 `/github remove`，我幫你找！"),
                    )
                except discord.HTTPException:
                    logger.warning("無法更新逾時的取消訂閱選單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
