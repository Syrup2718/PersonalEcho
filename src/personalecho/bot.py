import asyncio
import logging
from pathlib import Path

import aiohttp
import discord
from discord.ext import tasks

from .github import GitHub, Subscriptions
from .github_commands import GitHubCommandTree
from .ui import issue_embed, reply_embed

logger = logging.getLogger(__name__)


def get_response(content: str) -> str:
    command = content.strip().lower()
    if command == "!ping":
        return "連線正常。"
    if command == "!help":
        return (
            "**GitHub 訂閱**\n"
            "`/github add`　新增專案\n"
            "`/github list`　查看訂閱\n"
            "`/github remove`　取消訂閱\n\n"
            "**其他操作**\n"
            "`/clear`　清除 Bot 訊息（無法復原）\n"
            "`!ping`　檢查連線"
        )
    return "尚未接入 AI。\n輸入 `!help` 查看可用指令。"


class PersonalEcho(discord.Client):
    def __init__(self, owner_id: int, github_token: str = ""):
        intents = discord.Intents.none()
        intents.dm_messages = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.owner_id = owner_id
        self.github_token = github_token
        self.tree = GitHubCommandTree(self)
        self.session = None
        self.subscriptions = None

    async def setup_hook(self):
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        self.subscriptions = Subscriptions(
            Path.cwd() / "data" / "subscriptions.sqlite3",
            GitHub(self.session, self.github_token),
        )
        await self.tree.sync()
        self.check_issues.start()

    @tasks.loop(minutes=5)
    async def check_issues(self):
        for repo in self.subscriptions.repos():
            try:
                await self.subscriptions.poll_repo(repo, self.notify_issue)
            except Exception as error:
                logger.warning("Issue 檢查或通知失敗：%s（%s），下次重試。", repo, type(error).__name__)

    @check_issues.before_loop
    async def before_check_issues(self):
        await self.wait_until_ready()

    async def notify_issue(self, repo: str, issue: dict):
        user = self.get_user(self.owner_id) or await self.fetch_user(self.owner_id)
        await user.send(embed=issue_embed(repo, issue), allowed_mentions=discord.AllowedMentions.none())

    async def close(self):
        self.check_issues.cancel()
        task = self.check_issues.get_task()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if self.subscriptions is not None:
            self.subscriptions.db.close()
            self.subscriptions = None
        if self.session is not None:
            await self.session.close()
            self.session = None
        await super().close()

    async def on_ready(self):
        logger.info("PersonalEcho 已上線：%s（ID: %s）", self.user, self.user.id)

    async def on_message(self, message: discord.Message):
        if (
            message.author.bot
            or not isinstance(message.channel, discord.DMChannel)
            or message.author.id != self.owner_id
        ):
            return

        try:
            await message.channel.send(embed=reply_embed("PersonalEcho", get_response(message.content)))
        except discord.HTTPException as error:
            # 不記錄訊息內容或完整 HTTP 錯誤，避免私訊進入日誌。
            logger.warning("私訊回覆失敗（HTTP %s，Discord code %s）", error.status, error.code)

    async def on_error(self, event_method, *args, **kwargs):
        # discord.py 預設 traceback 可能包含事件資料。
        logger.error("事件 %s 處理失敗，請檢查處理邏輯。", event_method)
