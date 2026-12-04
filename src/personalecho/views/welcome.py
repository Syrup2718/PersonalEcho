from pathlib import Path

import discord

WELCOME_IMAGE = Path(__file__).parent.parent / "assets" / "welcome.png"


def welcome_view(assistant_name: str = "PersonalEcho", *, cleanup_incomplete: bool = False) -> discord.ui.LayoutView:
    card = discord.ui.Container(
        discord.ui.MediaGallery(discord.MediaGalleryItem(
            "attachment://welcome.png", description="藍紫色背景中揮手的小助理",
        )),
        discord.ui.Separator(),
        discord.ui.TextDisplay(f"## 👋 嗨，我是{discord.utils.escape_markdown(assistant_name)}，你的私人小助理！"),
        discord.ui.TextDisplay("GitHub 動態交給我，有新 Issue 就來通知你！"),
        discord.ui.Separator(),
        discord.ui.TextDisplay(
            "`/github add`　開始追蹤\n"
            "`/github list`　看看訂閱\n"
            "`!help`　我能幫什麼忙？"
        ),
        accent_colour=discord.Colour.blurple(),
    )
    if cleanup_incomplete:
        card.add_item(discord.ui.TextDisplay("部分舊訊息未清除，可用 `/clear` 重試。"))
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(card)
    return view


