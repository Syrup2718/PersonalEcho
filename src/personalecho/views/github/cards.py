from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import discord

from ...services.messages import CARD_IDS
from ..actions import action_button, form_button
from ..cards import card_view, repo_link
from ..forms import GitHubAddModal

if TYPE_CHECKING:
    from ...bot import PersonalEcho

SUBSCRIPTIONS_PER_PAGE = 5


def subscriptions_view(repos: list[str], offset: int, bot: PersonalEcho) -> discord.ui.LayoutView:
    items = [
        discord.ui.TextDisplay("## 📌 GitHub 訂閱" if repos else "## GitHub · 尚未訂閱"),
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
            discord.ui.ActionRow(
                form_button(bot, "新增訂閱", GitHubAddModal, emoji="➕"),
                action_button(bot, "取消訂閱", group="github", name="remove", disabled=not repos),
            ),
            discord.ui.TextDisplay(
                f"-# 每 5 分鐘檢查新 Issue · 第 {offset // SUBSCRIPTIONS_PER_PAGE + 1} / "
                f"{max(1, (len(repos) + SUBSCRIPTIONS_PER_PAGE - 1) // SUBSCRIPTIONS_PER_PAGE)} 頁"
            ),
        ]
    )
    view = card_view(*items)
    view.timeout = 180
    return view


def issue_view(
    repo: str, issue: dict, assistant_name: str = "PersonalEcho"
) -> discord.ui.LayoutView:
    url = f"https://github.com/{repo}/issues/{int(issue['number'])}"
    created = int(datetime.fromisoformat(issue["created_at"]).timestamp())
    title = issue["title"].strip()
    if len(title) > 300:
        title = title[:299].rstrip() + "…"
    body = (issue.get("body") or "").strip()
    truncated = len(body) > 800
    if truncated:
        body = body[:799].rstrip() + "…"
    labels = issue.get("labels") or []
    label_text = " · ".join(
        f"**{discord.utils.escape_markdown(label['name'][:40])}**" for label in labels[:8]
    )
    if len(labels) > 8:
        label_text += f" · ＋{len(labels) - 8} 個"
    # fmt: off
    items = [
        discord.ui.TextDisplay(
            "-# 專案\n"
            f"## {repo_link(repo)}"
        ),
        discord.ui.TextDisplay(
            "-# 標籤\n"
            f"{label_text or '無標籤'}"
        ),
        discord.ui.Separator(),
        discord.ui.TextDisplay(
            f"-# 新 Issue · #{issue['number']}\n"
            f"## {discord.utils.escape_markdown(title)}"
        ),
        discord.ui.TextDisplay(
            f"作者 **{discord.utils.escape_markdown(issue['user']['login'])}** · <t:{created}:f>"
        ),
    ]
    # fmt: on
    items.extend(
        [
            discord.ui.Separator(),
            discord.ui.TextDisplay(
                discord.utils.escape_markdown(body) if body else "這則 Issue 沒有提供內文。"
            ),
        ]
    )
    if truncated:
        items.append(discord.ui.TextDisplay("-# 內文較長，點選「查看 Issue」閱讀完整內容。"))
    items.extend(
        [
            discord.ui.Separator(),
            discord.ui.ActionRow(
                discord.ui.Button(label="查看 Issue", emoji="🔎", url=url),
                discord.ui.Button(
                    label="專案 Issues", emoji="📁", url=f"https://github.com/{repo}/issues"
                ),
            ),
            discord.ui.TextDisplay(
                f"-# {discord.utils.escape_markdown(assistant_name)} 發現新 Issue"
            ),
        ]
    )
    view = card_view(*items)
    view.children[0].id = CARD_IDS["issue"]
    return view
