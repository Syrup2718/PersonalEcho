from datetime import datetime

import discord

from ...services.messages import CARD_IDS
from ..cards import card_view, repo_link

SUBSCRIPTIONS_PER_PAGE = 5


def subscriptions_view(repos: list[str], offset: int) -> discord.ui.LayoutView:
    items = [
        discord.ui.TextDisplay("## 📌 GitHub 訂閱"),
        discord.ui.TextDisplay(f"我正幫你追蹤 **{len(repos)}** 個專案"),
        discord.ui.Separator(),
    ]
    for index, repo in enumerate(repos[offset : offset + SUBSCRIPTIONS_PER_PAGE], start=offset + 1):
        items.append(discord.ui.TextDisplay(f"## {index:02d} · {repo_link(repo)}"))
        items.append(
            discord.ui.ActionRow(
                discord.ui.Button(label="專案", emoji="📁", url=f"https://github.com/{repo}"),
                discord.ui.Button(
                    label="Issues", emoji="🔎", url=f"https://github.com/{repo}/issues"
                ),
            )
        )
    items.extend(
        [
            discord.ui.Separator(),
            discord.ui.TextDisplay("新增：`/github add`　取消：`/github remove`"),
            discord.ui.TextDisplay(
                f"-# 每 5 分鐘檢查新 Issue · 第 {offset // SUBSCRIPTIONS_PER_PAGE + 1} / "
                f"{(len(repos) + SUBSCRIPTIONS_PER_PAGE - 1) // SUBSCRIPTIONS_PER_PAGE} 頁"
            ),
        ]
    )
    return card_view(*items)


def issue_view(
    repo: str, issue: dict, assistant_name: str = "PersonalEcho"
) -> discord.ui.LayoutView:
    url = f"https://github.com/{repo}/issues/{int(issue['number'])}"
    items = [
        discord.ui.TextDisplay(f"### {discord.utils.escape_markdown(repo)} · #{issue['number']}"),
        discord.ui.TextDisplay(f"## {discord.utils.escape_markdown(issue['title'])[:500]}"),
    ]
    if issue.get("body"):
        items.append(discord.ui.TextDisplay(discord.utils.escape_markdown(issue["body"])[:800]))
    created = int(datetime.fromisoformat(issue["created_at"]).timestamp())
    items.extend(
        [
            discord.ui.Separator(),
            discord.ui.ActionRow(discord.ui.Button(label="查看 Issue", emoji="🔎", url=url)),
            discord.ui.TextDisplay(
                f"-# {discord.utils.escape_markdown(assistant_name)} 發現新 Issue · "
                f"{discord.utils.escape_markdown(issue['user']['login'])} · <t:{created}:R>"
            ),
        ]
    )
    view = card_view(*items)
    view.children[0].id = CARD_IDS["issue"]
    return view
