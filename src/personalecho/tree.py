import logging

import aiohttp
import discord
from discord import app_commands

from .services.github import GitHubError
from .views.embeds import reply_embed

logger = logging.getLogger(__name__)


class AssistantCommandTree(app_commands.CommandTree):
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.client.owner_id or not isinstance(interaction.channel, discord.DMChannel):
            await interaction.response.send_message(
                embed=reply_embed("無法使用", "僅限指定帳號在 Bot 私訊使用。"),
            )
            return False
        return True

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, (ValueError, GitHubError)):
            message = str(original)
        elif isinstance(original, (aiohttp.ClientError, TimeoutError)):
            message = "這次沒連上 GitHub，等一下再試試！"
        else:
            logger.error("指令失敗（%s）", type(original).__name__)
            message = "稍後重試；持續失敗時請查看 Bot 日誌。"
        embed = reply_embed("操作失敗", message)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed)
        else:
            await interaction.response.send_message(embed=embed)
