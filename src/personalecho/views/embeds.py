from datetime import datetime

import discord


def reply_embed(title: str, description: str) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=discord.Colour.blurple())


def repo_link(repo: str) -> str:
    return f"[{discord.utils.escape_markdown(repo)}](https://github.com/{repo})"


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
