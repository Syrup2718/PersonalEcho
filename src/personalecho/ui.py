from datetime import datetime
from pathlib import Path

import discord

WELCOME_IMAGE = Path(__file__).parent / "assets" / "welcome.png"


def reply_embed(title: str, description: str) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=discord.Colour.blurple())


def repo_link(repo: str) -> str:
    return f"[{discord.utils.escape_markdown(repo)}](https://github.com/{repo})"


def welcome_embed() -> discord.Embed:
    embed = reply_embed(
        "👋 我是你的私人小助理",
        "追蹤 GitHub Issue，把重要消息送到這裡。\n\n"
        "`/github add`　新增訂閱\n"
        "`/github list`　查看訂閱\n"
        "`!help`　所有指令",
    )
    embed.set_image(url="attachment://welcome.png")
    return embed


def issue_embed(repo: str, issue: dict) -> discord.Embed:
    embed = discord.Embed(
        title=issue["title"][:256],
        url=f"https://github.com/{repo}/issues/{int(issue['number'])}",
        description=discord.utils.escape_markdown(issue.get("body") or "")[:800] or None,
        colour=discord.Colour.green(),
        timestamp=datetime.fromisoformat(issue["created_at"]),
    )
    embed.set_author(name=f"{repo} · #{issue['number']}")
    embed.set_footer(text=f"新 Issue · {issue['user']['login']}")
    return embed
