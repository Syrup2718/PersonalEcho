import asyncio
import logging
from contextlib import closing
from pathlib import Path

import aiohttp
import discord
from discord.ext import tasks

from .github import GitHub, Subscriptions
from .chat import delete_bot_messages
from .github_commands import GitHubCommandTree
from .ui import WELCOME_IMAGE, issue_embed, reply_embed, welcome_embed

logger = logging.getLogger(__name__)


def get_response(content: str) -> str:
    command = content.strip().lower()
    if command == "!ping":
        return "我在！連線一切正常。"
    if command == "!help":
        return (
            "想做什麼？交給我吧！\n\n"
            "**追蹤 GitHub**\n"
            "`/github add`　幫你追蹤專案\n"
            "`/github list`　看看目前的訂閱\n"
            "`/github remove`　不追蹤了\n\n"
            "**整理一下**\n"
            "`/clear`　清除 Bot 訊息（無法復原）\n"
            "`!ping`　檢查連線"
        )
    return "我在這裡！不過尚未接入 AI，還不能自由聊天。\n輸入 `!help`，看看我能幫什麼忙！"


class PersonalEcho(discord.Client):
    def __init__(self, owner_id: int, github_token: str = "", *, assistant_name: str = "PersonalEcho"):
        intents = discord.Intents.none()
        intents.dm_messages = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.owner_id = owner_id
        self.github_token = github_token
        self.assistant_name = assistant_name
        self.tree = GitHubCommandTree(self)
        self.session = None
        self.subscriptions = None
        self.welcome_message_id = None
        self.startup_task = None
        self.chat_ready = asyncio.Event()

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
        await self.chat_ready.wait()

    async def prepare_chat(self):
        try:
            async with self.tree.clear_lock:
                user = self.get_user(self.owner_id) or await self.fetch_user(self.owner_id)
                channel = await user.create_dm()
                deleted, error = await delete_bot_messages(channel, self.user.id, before=discord.utils.utcnow())
                banner = welcome_embed(self.assistant_name)
                if error is not None:
                    logger.warning("啟動清理中止：已刪除 %s 則（HTTP %s）", deleted, error.status)
                    banner.set_footer(text="部分舊訊息未清除，可用 /clear 重試。")
                with closing(discord.File(WELCOME_IMAGE, filename="welcome.png")) as image:
                    header = discord.Embed(colour=banner.colour).set_image(url="attachment://welcome.png")
                    message = await channel.send(embeds=[header, banner], file=image, allowed_mentions=discord.AllowedMentions.none())
                self.welcome_message_id = message.id
        except Exception as error:
            logger.error("歡迎橫幅初始化失敗（%s）", type(error).__name__)
        finally:
            self.chat_ready.set()

    async def notify_issue(self, repo: str, issue: dict):
        user = self.get_user(self.owner_id) or await self.fetch_user(self.owner_id)
        await user.send(embed=issue_embed(repo, issue, self.assistant_name), allowed_mentions=discord.AllowedMentions.none())

    async def close(self):
        if self.startup_task is not None:
            self.startup_task.cancel()
            await asyncio.gather(self.startup_task, return_exceptions=True)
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
        if self.startup_task is None:
            self.startup_task = asyncio.create_task(self.prepare_chat())

    async def on_message(self, message: discord.Message):
        if (
            message.author.bot
            or not isinstance(message.channel, discord.DMChannel)
            or message.author.id != self.owner_id
        ):
            return

        try:
            if self.startup_task is not None:
                await self.chat_ready.wait()
            await message.channel.send(embed=reply_embed(self.assistant_name, get_response(message.content)))
        except discord.HTTPException as error:
            # 不記錄訊息內容或完整 HTTP 錯誤，避免私訊進入日誌。
            logger.warning("私訊回覆失敗（HTTP %s，Discord code %s）", error.status, error.code)

    async def on_error(self, event_method, *args, **kwargs):
        # discord.py 預設 traceback 可能包含事件資料。
        logger.error("事件 %s 處理失敗，請檢查處理邏輯。", event_method)
