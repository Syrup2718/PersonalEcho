from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import discord

from ...services.messages import CARD_IDS
from ..actions import action_button, invoke
from ..cards import card_view

if TYPE_CHECKING:
    from ...bot import PersonalEcho

WELCOME_IMAGE = Path(__file__).resolve().parents[2] / "assets" / "images" / "welcome.png"


def welcome_view(
    assistant_name: str = "PersonalEcho", *, cleanup_incomplete: bool = False
) -> discord.ui.LayoutView:
    # fmt: off
    items = [
        discord.ui.MediaGallery(
            discord.MediaGalleryItem(
                "attachment://welcome.png",
                description="淡紫色背景中揮手的小助理",
            )
        ),
        discord.ui.Separator(),
        discord.ui.TextDisplay(
            f"## 嘟嘟嘟，這裡是你的小幫手{discord.utils.escape_markdown(assistant_name)}！"
        ),
        discord.ui.TextDisplay("### 有需要的話儘管說出來哦！"),
        discord.ui.Separator(),
    ]
    # fmt: on
    if cleanup_incomplete:
        items.append(discord.ui.TextDisplay("部分舊訊息未清除，可點「清理訊息」重試。"))
    return card_view(*items)


class WelcomeView(discord.ui.LayoutView):
    def __init__(self, bot: PersonalEcho, *, cleanup_incomplete: bool = False) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        base = welcome_view(bot.assistant_name, cleanup_incomplete=cleanup_incomplete)
        card = base.children[0]
        card.id = CARD_IDS["welcome"]
        base.remove_item(card)
        row = discord.ui.ActionRow()
        for label, emoji, group, name in (
            ("待辦", "📝", "todo", "list"),
            ("每日任務", "☀️", "daily", "list"),
            ("進度圖", "📊", "daily", "progress"),
            ("說明", "✨", None, "help"),
        ):
            button = discord.ui.Button(
                label=label,
                emoji=emoji,
                custom_id=f"welcome:{group or 'assistant'}:{name}",
                style=discord.ButtonStyle.secondary,
            )
            button.callback = partial(self.open_feature, group=group, name=name)
            row.add_item(button)
        card.add_item(row)
        card.add_item(
            discord.ui.ActionRow(
                action_button(
                    bot,
                    "GitHub 訂閱",
                    group="github",
                    name="list",
                    emoji="📌",
                    custom_id="welcome:github:list",
                ),
                action_button(
                    bot, "清理訊息", name="clear", emoji="🧹", custom_id="welcome:assistant:clear"
                ),
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def open_feature(
        self, interaction: discord.Interaction, *, group: str | None, name: str
    ) -> None:
        await invoke(self.bot, interaction, group=group, name=name)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
