import logging
from datetime import datetime

import aiohttp
import discord
from discord import app_commands

from .github import GitHubError

logger = logging.getLogger(__name__)


def reply_embed(title: str, description: str) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=discord.Colour.blurple())


def issue_embed(repo: str, issue: dict) -> discord.Embed:
    embed = discord.Embed(
        title=f"新 Issue · {repo} #{issue['number']}"[:256],
        url=f"https://github.com/{repo}/issues/{int(issue['number'])}",
        description=discord.utils.escape_markdown(issue["title"])[:500],
        colour=discord.Colour.green(),
        timestamp=datetime.fromisoformat(issue["created_at"]),
    )
    embed.add_field(name="作者", value=discord.utils.escape_markdown(issue["user"]["login"]), inline=True)
    embed.add_field(name="摘要", value=discord.utils.escape_markdown(issue.get("body") or "（沒有內容）")[:1000], inline=False)
    embed.set_footer(text="GitHub · 新建立的 Issue")
    return embed


class GitHubCommandTree(app_commands.CommandTree):
    def __init__(self, client):
        super().__init__(
            client,
            allowed_contexts=app_commands.AppCommandContext(guild=False, dm_channel=True, private_channel=False),
            allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
        )
        group = app_commands.Group(name="github", description="管理 GitHub 新 Issue 訂閱")
        group.command(name="add", description="訂閱 Repository 的新 Issue")(self.add)
        group.command(name="list", description="查看目前訂閱的 Repository")(self.list_repos)
        group.command(name="remove", description="取消 Repository 訂閱")(self.remove)
        self.add_command(group)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.client.owner_id or not isinstance(interaction.channel, discord.DMChannel):
            await interaction.response.send_message(
                embed=reply_embed("無法使用", "此指令只開放指定使用者在 Bot 私訊中使用。"), ephemeral=True,
            )
            return False
        return True

    @app_commands.describe(repo="Repository 連結，例如 https://github.com/owner/repo")
    async def add(self, interaction: discord.Interaction, repo: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        name, added = await self.client.subscriptions.add(repo)
        await interaction.followup.send(embed=reply_embed(
            "訂閱成功" if added else "已經訂閱",
            f"https://github.com/{name}\n只通知訂閱後新建立的 Issue；每 5 分鐘檢查一次。",
        ), ephemeral=True)

    async def list_repos(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        repos = self.client.subscriptions.repos()
        if not repos:
            await interaction.followup.send(embed=reply_embed("目前沒有訂閱", "使用 /github add 加入 Repository。"), ephemeral=True)
        for offset in range(0, len(repos), 10):
            await interaction.followup.send(embed=reply_embed(
                f"GitHub 訂閱（共 {len(repos)} 個）",
                "\n".join(f"https://github.com/{repo}" for repo in repos[offset:offset + 10]),
            ), ephemeral=True)

    @app_commands.describe(repo="要取消訂閱的 Repository 連結")
    async def remove(self, interaction: discord.Interaction, repo: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        name, removed = await self.client.subscriptions.remove(repo)
        await interaction.followup.send(embed=reply_embed(
            "已取消訂閱" if removed else "尚未訂閱", f"https://github.com/{name}",
        ), ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, (ValueError, GitHubError)):
            message = str(original)
        elif isinstance(original, (aiohttp.ClientError, TimeoutError)):
            message = "GitHub 連線失敗，請稍後重試。"
        else:
            logger.error("GitHub 指令失敗（%s）", type(original).__name__)
            message = "指令執行失敗，請稍後重試或檢查 Bot 日誌。"
        embed = reply_embed("操作失敗", message)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
