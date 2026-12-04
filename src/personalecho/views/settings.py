from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import discord

from .cards import reply_view

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)


class SettingsView(discord.ui.LayoutView):
    def __init__(self, bot: PersonalEcho) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.message = None
        self.lock = asyncio.Lock()
        self.closed = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await self.bot.tree.interaction_check(interaction):
            return False
        if self.closed:
            await interaction.response.send_message(
                view=reply_view("設定卡片已失效", "請重新開啟設定再試一次。")
            )
            return False
        return True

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
                    logger.warning("無法更新逾時的設定卡片。")

    async def finish(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        async with self.lock:
            self.closed = True
            self.stop()
            await interaction.delete_original_response()

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
