import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from .tree import AssistantCommandTree

logger = logging.getLogger(__name__)


class PersonalEcho(commands.Bot):
    def __init__(
        self, owner_id: int, github_token: str = "", *, assistant_name: str = "PersonalEcho"
    ) -> None:
        intents = discord.Intents.none()
        intents.dm_messages = True
        super().__init__(
            command_prefix=(),
            help_command=None,
            owner_id=owner_id,
            intents=intents,
            tree_cls=AssistantCommandTree,
            allowed_contexts=app_commands.AppCommandContext(
                guild=False, dm_channel=True, private_channel=False
            ),
            allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.github_token = github_token
        self.assistant_name = assistant_name
        self.chat_ready = asyncio.Event()

    async def setup_hook(self) -> None:
        await self.load_extension("personalecho.cogs.assistant")
        await self.load_extension("personalecho.cogs.github")
        await self.load_extension("personalecho.cogs.todo")
        await self.load_extension("personalecho.cogs.daily")
        await self.load_extension("personalecho.cogs.reminders")
        await self.tree.sync()

    async def on_ready(self) -> None:
        logger.info("PersonalEcho 已上線：%s（ID: %s）", self.user, self.user.id)

    async def on_error(self, event_method: str, *args: object, **kwargs: object) -> None:
        # 避免完整事件資料和私訊內容進入日誌。
        logger.error("事件 %s 處理失敗，請檢查處理邏輯。", event_method)
