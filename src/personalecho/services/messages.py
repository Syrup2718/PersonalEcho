from datetime import datetime

import discord

CARD_IDS = {"welcome": 10001, "todo": 10002, "daily": 10003, "issue": 10004}


def message_kind(message: discord.Message) -> str | None:
    for component in getattr(message, "components", []):
        for kind, card_id in CARD_IDS.items():
            if component.id == card_id:
                return kind
        # 舊版 Issue 沒有元件標記，保守保留其通知頁尾。
        if "發現新 Issue" in str(component.to_dict()):
            return "issue"
    for embed in getattr(message, "embeds", []):
        if "發現新 Issue" in (embed.footer.text or ""):
            return "issue"
    return None


def temporary_lifetime(message: discord.Message) -> int | None:
    if message_kind(message) is not None or message.flags.loading:
        return None

    def interactive(value: object) -> bool:
        if isinstance(value, dict):
            return value.get("type") in (2, 3, 12) or any(interactive(v) for v in value.values())
        if isinstance(value, list):
            return any(interactive(v) for v in value)
        return False

    return 180 if any(interactive(c.to_dict()) for c in message.components) else 10


async def delete_bot_messages(
    channel: discord.DMChannel,
    bot_id: int,
    *,
    before: discord.abc.Snowflake | datetime,
    keep_id: int | None = None,
    keep_ids: set[int] | None = None,
) -> tuple[int, discord.HTTPException | None]:
    deleted = 0
    try:
        async for message in channel.history(limit=None, before=before):
            if (
                message.author.id != bot_id
                or message.id == keep_id
                or message.id in (keep_ids or set())
                or message_kind(message) == "issue"
            ):
                continue
            try:
                await message.delete()
                deleted += 1
            except discord.NotFound:
                continue
    except discord.HTTPException as error:
        return deleted, error
    return deleted, None
