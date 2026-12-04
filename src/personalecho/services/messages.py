from datetime import datetime

import discord


async def delete_bot_messages(
    channel: discord.DMChannel,
    bot_id: int,
    *,
    before: discord.abc.Snowflake | datetime,
    keep_id: int | None = None,
) -> tuple[int, discord.HTTPException | None]:
    deleted = 0
    try:
        async for message in channel.history(limit=None, before=before):
            if message.author.id != bot_id or message.id == keep_id:
                continue
            try:
                await message.delete()
                deleted += 1
            except discord.NotFound:
                continue
    except discord.HTTPException as error:
        return deleted, error
    return deleted, None
