import asyncio
import logging

import discord

from .embeds import reply_embed, repo_link

logger = logging.getLogger(__name__)


class RemoveSubscriptionView(discord.ui.View):
    def __init__(self, client, subscriptions, repos: list[str]):
        super().__init__(timeout=180)
        self.client = client
        self.subscriptions = subscriptions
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
            name, removed = await self.subscriptions.remove(self.repos[index])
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


