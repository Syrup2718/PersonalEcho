from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..services.github import GitHub
from ..services.subscriptions import Subscriptions
from ..views.cards import reply_view, repo_link
from ..views.github.cards import SUBSCRIPTIONS_PER_PAGE, issue_view, subscriptions_view
from ..views.github.remove import RemoveSubscriptionView

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)


class GitHubSubscriptions(
    commands.GroupCog, group_name="github", group_description="管理 GitHub 新 Issue 訂閱"
):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.session = None
        self.subscriptions = None

    async def cog_load(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        try:
            self.subscriptions = Subscriptions(
                Path.cwd() / "data" / "subscriptions.sqlite3",
                GitHub(self.session, self.bot.github_token),
            )
            self.check_issues.start()
        except Exception:
            await self.session.close()
            raise

    async def cog_unload(self) -> None:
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

    @app_commands.describe(repo="Repository 連結，例如 https://github.com/owner/repo")
    @app_commands.command(name="add", description="訂閱 Repository 的新 Issue")
    async def add(self, interaction: discord.Interaction, repo: str) -> None:
        await interaction.response.defer(thinking=True)
        name, added = await self.subscriptions.add(repo)
        await interaction.followup.send(
            view=reply_view(
                "已新增訂閱" if added else "已經訂閱",
                f"{repo_link(name)}\n交給我盯著！每 5 分鐘檢查新 Issue。",
            )
        )

    @app_commands.command(name="list", description="查看目前訂閱的 Repository")
    async def list_repos(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        repos = self.subscriptions.repos()
        if not repos:
            view = reply_view(
                "GitHub · 尚未訂閱",
                "想追蹤哪個專案？用 `/github add` 告訴我吧！\n連結格式：https://github.com/owner/repo",
            )
            await interaction.followup.send(view=view)
            return

        for offset in range(0, len(repos), SUBSCRIPTIONS_PER_PAGE):
            await interaction.followup.send(view=subscriptions_view(repos, offset))

    @app_commands.describe(repo="owner/repo 或完整連結；留空則使用下拉選單")
    @app_commands.command(name="remove", description="取消 Repository 訂閱")
    async def remove(self, interaction: discord.Interaction, repo: str | None = None) -> None:
        await interaction.response.defer(thinking=True)
        if repo is None:
            repos = self.subscriptions.repos()
            if not repos:
                await interaction.followup.send(
                    view=reply_view("目前沒有訂閱", "清單還是空的！想追蹤專案就用 `/github add`。")
                )
                return
            for offset in range(0, len(repos), 25):
                view = RemoveSubscriptionView(
                    self.bot,
                    self.subscriptions,
                    repos[offset : offset + 25],
                    page=offset // 25 + 1,
                    pages=(len(repos) + 24) // 25,
                )
                try:
                    view.message = await interaction.followup.send(view=view, wait=True)
                except Exception:
                    view.stop()
                    raise
            return
        name, removed = await self.subscriptions.remove(repo)
        await interaction.followup.send(
            view=reply_view(
                "已取消訂閱" if removed else "尚未訂閱",
                f"{repo_link(name)}\n"
                + ("這個專案先不追蹤囉。" if removed else "這個專案還沒在清單裡喔。"),
            )
        )

    @tasks.loop(minutes=5)
    async def check_issues(self) -> None:
        for repo in self.subscriptions.repos():
            try:
                await self.subscriptions.poll_repo(repo, self.notify_issue)
            except Exception as error:
                logger.warning(
                    "Issue 檢查或通知失敗：%s（%s），下次重試。", repo, type(error).__name__
                )

    @check_issues.before_loop
    async def before_check_issues(self) -> None:
        await self.bot.wait_until_ready()
        await self.bot.chat_ready.wait()

    async def notify_issue(self, repo: str, issue: dict) -> None:
        user = self.bot.get_user(self.bot.owner_id) or await self.bot.fetch_user(self.bot.owner_id)
        await user.send(
            view=issue_view(repo, issue, self.bot.assistant_name),
            allowed_mentions=discord.AllowedMentions.none(),
        )


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(GitHubSubscriptions(bot))
