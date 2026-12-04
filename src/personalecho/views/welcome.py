from pathlib import Path

import discord

from .cards import card_view

WELCOME_IMAGE = Path(__file__).parent.parent / "assets" / "welcome.png"


def welcome_view(
    assistant_name: str = "PersonalEcho", *, cleanup_incomplete: bool = False
) -> discord.ui.LayoutView:
    # fmt: off
    items = [
        discord.ui.MediaGallery(
            discord.MediaGalleryItem(
                "attachment://welcome.png",
                description="藍紫色背景中揮手的小助理",
            )
        ),
        discord.ui.Separator(),
        discord.ui.TextDisplay(
            f"## 嘟嘟嘟，這裡是你的小幫手{discord.utils.escape_markdown(assistant_name)}！"
        ),
        discord.ui.TextDisplay("### 有需要的話儘管說出來哦！"),
        discord.ui.Separator(),
        discord.ui.TextDisplay(
            "`/github add`　開始追蹤\n"
            "`/github list`　看看訂閱\n"
            "`/todo list`　整理待辦\n"
            "`/daily list`　每天的小任務\n"
            "`/daily progress`　看看週月進度\n"
            "`/help`　我能幫什麼忙？"
        ),
    ]
    # fmt: on
    if cleanup_incomplete:
        items.append(discord.ui.TextDisplay("部分舊訊息未清除，可用 `/clear` 重試。"))
    return card_view(*items)
