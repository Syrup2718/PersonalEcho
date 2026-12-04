from __future__ import annotations

import asyncio
import logging
from contextlib import closing
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ..services.messages import delete_bot_messages
from ..views.cards import reply_view
from ..views.welcome import WELCOME_IMAGE, welcome_view

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)

HELP_TEXT = (
    "想做什麼？交給我吧！\n\n"
    "**追蹤 GitHub**\n"
    "`/github add`　幫你追蹤專案\n"
    "`/github list`　看看目前的訂閱\n"
    "`/github remove`　不追蹤了\n\n"
    "**記住要做的事**\n"
    "`/todo add`　新增待辦\n"
    "`/todo list`　查看、完成或刪除\n"
    "`/todo done`　標記完成\n"
    "`/todo remove`　移除待辦\n\n"
    "**每天的小習慣**\n"
    "`/daily add`　新增每日任務\n"
    "`/daily list`　勾選今天的任務\n"
    "`/daily note`　記錄今日進度\n"
    "`/daily history`　查看過去紀錄\n"
    "`/daily progress`　看看本週或本月圖表\n"
    "`/daily done`　標記今天完成\n"
    "`/daily remove`　停止每日重複\n\n"
    "**整理一下**\n"
    "`/clear`　清除 Bot 訊息（無法復原）\n"
    "`!ping`　檢查連線"
)


def get_response(content: str) -> str:
    command = content.strip().lower()
    if command == "!ping":
        return "我在！連線一切正常。"
    return "我在這裡！不過尚未接入 AI，還不能自由聊天。\n輸入 `/help`，看看我能幫什麼忙！"


class Assistant(commands.Cog):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.clear_lock = asyncio.Lock()
        self.welcome_message_id = None
        self.startup_task = None

    async def cog_load(self) -> None:
        self.startup_task = asyncio.create_task(self.prepare_chat())

    async def cog_unload(self) -> None:
        if self.startup_task is not None:
            self.startup_task.cancel()
            await asyncio.gather(self.startup_task, return_exceptions=True)

    async def prepare_chat(self) -> None:
        await self.bot.wait_until_ready()
        try:
            async with self.clear_lock:
                user = self.bot.get_user(self.bot.owner_id) or await self.bot.fetch_user(
                    self.bot.owner_id
                )
                channel = await user.create_dm()
                deleted, error = await delete_bot_messages(
                    channel, self.bot.user.id, before=discord.utils.utcnow()
                )
                if error is not None:
                    logger.warning("啟動清理中止：已刪除 %s 則（HTTP %s）", deleted, error.status)
                banner = welcome_view(self.bot.assistant_name, cleanup_incomplete=error is not None)
                with closing(discord.File(WELCOME_IMAGE, filename="welcome.png")) as image:
                    message = await channel.send(
                        view=banner, file=image, allowed_mentions=discord.AllowedMentions.none()
                    )
                self.welcome_message_id = message.id
        except Exception as error:
            logger.error("歡迎橫幅初始化失敗（%s）", type(error).__name__)
        finally:
            self.bot.chat_ready.set()

    @app_commands.command(name="help", description="看看助理能幫什麼忙，以及所有可用指令")
    async def help(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(view=reply_view(self.bot.assistant_name, HELP_TEXT))

    @app_commands.command(name="clear", description="清除目前私訊中 Bot 發出的歷史訊息")
    async def clear(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        if self.clear_lock.locked():
            await interaction.edit_original_response(
                view=reply_view("正在清理", "我還在整理，等我一下！")
            )
            return

        async with self.clear_lock:
            original = await interaction.original_response()
            # 使用 Bot 權限更新進度，避免長時間清理超過 interaction token 的有效期。
            progress = interaction.channel.get_partial_message(original.id)
            await progress.edit(
                view=reply_view(
                    "🧹 我來整理一下", "正在清除舊訊息…\n你的訊息、橫幅和訂閱都會留下。"
                )
            )
            deleted, error = await delete_bot_messages(
                interaction.channel,
                self.bot.user.id,
                before=discord.Object(id=interaction.id),
                keep_id=self.welcome_message_id,
            )
            if error is not None:
                logger.warning("私訊清理中止（HTTP %s，Discord code %s）", error.status, error.code)
                await progress.edit(
                    view=reply_view(
                        "清理尚未完成",
                        f"已刪除 {deleted} 則 Bot 訊息。\nDiscord 暫時無法繼續，稍後執行 `/clear` 重試。",
                    )
                )
                return
            await progress.edit(
                view=reply_view(
                    "整理好囉！",
                    f"已刪除 {deleted} 則 Bot 訊息。\n歡迎橫幅、你的訊息與訂閱都留著！",
                )
            )
            await progress.delete(delay=10)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if (
            message.author.bot
            or not isinstance(message.channel, discord.DMChannel)
            or message.author.id != self.bot.owner_id
        ):
            return

        try:
            if self.startup_task is not None:
                await self.bot.chat_ready.wait()
            await message.channel.send(
                view=reply_view(self.bot.assistant_name, get_response(message.content))
            )
        except discord.HTTPException as error:
            # 不記錄訊息內容或完整 HTTP 錯誤，避免私訊進入日誌。
            logger.warning("私訊回覆失敗（HTTP %s，Discord code %s）", error.status, error.code)


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(Assistant(bot))
