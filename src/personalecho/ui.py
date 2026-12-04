from datetime import datetime
from pathlib import Path

import discord

WELCOME_IMAGE = Path(__file__).parent / "assets" / "welcome.png"


def reply_embed(title: str, description: str) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=discord.Colour.blurple())


def repo_link(repo: str) -> str:
    return f"[{discord.utils.escape_markdown(repo)}](https://github.com/{repo})"


def welcome_embed(assistant_name: str = "PersonalEcho") -> discord.Embed:
    return reply_embed(
        f"👋 嗨，我是{assistant_name}，你的私人小助理！",
        "GitHub 動態交給我，有新 Issue 就來通知你！\n\n"
        "`/github add`　開始追蹤\n"
        "`/github list`　看看訂閱\n"
        "`!help`　我能幫什麼忙？",
    )


def issue_embed(repo: str, issue: dict, assistant_name: str = "PersonalEcho") -> discord.Embed:
    embed = discord.Embed(
        title=issue["title"][:256],
        url=f"https://github.com/{repo}/issues/{int(issue['number'])}",
        description=discord.utils.escape_markdown(issue.get("body") or "")[:800] or None,
        colour=discord.Colour.green(),
        timestamp=datetime.fromisoformat(issue["created_at"]),
    )
    embed.set_author(name=f"{repo} · #{issue['number']}")
    embed.set_footer(text=f"{assistant_name} 發現新 Issue · {issue['user']['login']}")
    return embed
