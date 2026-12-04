import asyncio
import logging

import aiohttp
import discord
from discord import app_commands

from .github import GitHubError
from .chat import delete_bot_messages
from .ui import reply_embed, repo_link

logger = logging.getLogger(__name__)


class RemoveSubscriptionView(discord.ui.View):
    def __init__(self, client, repos: list[str]):
        super().__init__(timeout=180)
        self.client = client
        self.repos = repos
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        self.choose.options = [
            discord.SelectOption(label=repo.split("/", 1)[1], description=repo.split("/", 1)[0], value=str(index))
            for index, repo in enumerate(repos)
        ]

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.client.tree.interaction_check(interaction)

    @discord.ui.select(placeholder="選擇要取消的專案", min_values=1, max_values=1)
    async def choose(self, interaction: discord.Interaction, select: discord.ui.Select):
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(embed=reply_embed("選單已失效", "這張選單用過囉，再開一次 `/github remove` 吧！"))
                return
            index = int(select.values[0])
            if not 0 <= index < len(self.repos):
                raise ValueError("選項無效，請重新執行 /github remove。")
            name, removed = await self.client.subscriptions.remove(self.repos[index])
            self.closed = True
            self.stop()
            await interaction.edit_original_response(embed=reply_embed(
                "已取消訂閱" if removed else "此訂閱已被移除", f"{repo_link(name)}\n這個專案先不追蹤囉。",
            ), view=None)

    async def on_timeout(self):
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.message is not None:
                try:
                    await self.message.edit(
                        embed=reply_embed("選單已逾時", "再開一次 `/github remove`，我幫你找！"), view=None,
                    )
                except discord.HTTPException:
                    logger.warning("無法更新逾時的取消訂閱選單。")

    async def on_error(self, interaction, error, item):
        await self.client.tree.on_error(interaction, error)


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
        self.command(name="clear", description="清除目前私訊中 Bot 發出的歷史訊息")(self.clear)
        self.clear_lock = asyncio.Lock()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.client.owner_id or not isinstance(interaction.channel, discord.DMChannel):
            await interaction.response.send_message(
                embed=reply_embed("無法使用", "僅限指定帳號在 Bot 私訊使用。"),
            )
            return False
        return True

    async def clear(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        if self.clear_lock.locked():
            await interaction.edit_original_response(embed=reply_embed("正在清理", "我還在整理，等我一下！"))
            return

        async with self.clear_lock:
            original = await interaction.original_response()
            # 使用 Bot 權限更新進度，避免長時間清理超過 interaction token 的有效期。
            progress = interaction.channel.get_partial_message(original.id)
            await progress.edit(embed=reply_embed("🧹 我來整理一下", "正在清除舊訊息…\n你的訊息、橫幅和訂閱都會留下。"))
            deleted, error = await delete_bot_messages(
                interaction.channel, self.client.user.id,
                before=discord.Object(id=interaction.id), keep_id=self.client.welcome_message_id,
            )
            if error is not None:
                logger.warning("私訊清理中止（HTTP %s，Discord code %s）", error.status, error.code)
                await progress.edit(embed=reply_embed(
                    "清理尚未完成", f"已刪除 {deleted} 則 Bot 訊息。\nDiscord 暫時無法繼續，稍後執行 `/clear` 重試。",
                ))
                return
            await progress.edit(embed=reply_embed(
                "整理好囉！", f"已刪除 {deleted} 則 Bot 訊息。\n歡迎橫幅、你的訊息與訂閱都留著！",
            ))
            await progress.delete(delay=10)

    @app_commands.describe(repo="Repository 連結，例如 https://github.com/owner/repo")
    async def add(self, interaction: discord.Interaction, repo: str):
        await interaction.response.defer(thinking=True)
        name, added = await self.client.subscriptions.add(repo)
        await interaction.followup.send(embed=reply_embed(
            "已新增訂閱" if added else "已經訂閱",
            f"{repo_link(name)}\n交給我盯著！每 5 分鐘檢查新 Issue。",
        ))

    async def list_repos(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        repos = self.client.subscriptions.repos()
        if not repos:
            embed = reply_embed(
                "GitHub · 尚未訂閱",
                "想追蹤哪個專案？用 `/github add` 告訴我吧！\n連結格式：https://github.com/owner/repo",
            )
            await interaction.followup.send(embed=embed)
            return

        for offset in range(0, len(repos), 10):
            embed = reply_embed(
                "📌 GitHub 訂閱",
                f"我正幫你追蹤 **{len(repos)}** 個專案\n"
                "新增：`/github add`　取消：`/github remove`",
            )
            for index, repo in enumerate(repos[offset:offset + 10], start=offset + 1):
                url = f"https://github.com/{repo}"
                embed.add_field(
                    name=f"{index:02d} · {discord.utils.escape_markdown(repo)[:180]}",
                    value=f"[開啟專案]({url})\n[查看 Issues]({url}/issues)",
                    inline=False,
                )
            embed.set_footer(text=f"新 Issue 通知 · 每 5 分鐘 · 第 {offset // 10 + 1} / {(len(repos) + 9) // 10} 頁")
            await interaction.followup.send(embed=embed)

    @app_commands.describe(repo="owner/repo 或完整連結；留空則使用下拉選單")
    async def remove(self, interaction: discord.Interaction, repo: str | None = None):
        await interaction.response.defer(thinking=True)
        if repo is None:
            repos = self.client.subscriptions.repos()
            if not repos:
                await interaction.followup.send(embed=reply_embed("目前沒有訂閱", "清單還是空的！想追蹤專案就用 `/github add`。"))
                return
            for offset in range(0, len(repos), 25):
                view = RemoveSubscriptionView(self.client, repos[offset:offset + 25])
                try:
                    view.message = await interaction.followup.send(embed=reply_embed(
                        "取消 GitHub 訂閱",
                        "哪個專案先不追了？選取後立即取消。\n"
                        f"3 分鐘內有效 · 第 {offset // 25 + 1} / {(len(repos) + 24) // 25} 頁",
                    ), view=view, wait=True)
                except Exception:
                    view.stop()
                    raise
            return
        name, removed = await self.client.subscriptions.remove(repo)
        await interaction.followup.send(embed=reply_embed(
            "已取消訂閱" if removed else "尚未訂閱",
            f"{repo_link(name)}\n" + ("這個專案先不追蹤囉。" if removed else "這個專案還沒在清單裡喔。"),
        ))

    async def on_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, (ValueError, GitHubError)):
            message = str(original)
        elif isinstance(original, (aiohttp.ClientError, TimeoutError)):
            message = "這次沒連上 GitHub，等一下再試試！"
        else:
            logger.error("GitHub 指令失敗（%s）", type(original).__name__)
            message = "稍後重試；持續失敗時請查看 Bot 日誌。"
        embed = reply_embed("操作失敗", message)
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed)
        else:
            await interaction.response.send_message(embed=embed)
