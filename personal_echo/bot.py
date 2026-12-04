import logging

import discord

logger = logging.getLogger(__name__)


def get_response(content: str) -> str:
    command = content.strip().lower()
    if command == "!ping":
        return "Pong! 🏓"
    if command == "!help":
        return "我是 PersonalEcho。\n!ping：確認連線\n!help：顯示說明\n目前尚未接入 AI。"
    return "已收到你的私訊，目前尚未接入 AI。輸入 !help 查看可用指令。"


class PersonalEcho(discord.Client):
    def __init__(self, owner_id: int):
        intents = discord.Intents.none()
        intents.dm_messages = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.owner_id = owner_id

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
            await message.channel.send(get_response(message.content))
        except discord.HTTPException as error:
            # 不記錄訊息內容或完整 HTTP 錯誤，避免私訊進入日誌。
            logger.warning("私訊回覆失敗（HTTP %s，Discord code %s）", error.status, error.code)

    async def on_error(self, event_method, *args, **kwargs):
        # discord.py 預設 traceback 可能包含事件資料。
        logger.error("事件 %s 處理失敗，請檢查處理邏輯。", event_method)
