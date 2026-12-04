import discord

ACCENT_COLOUR = discord.Colour(0xC6AFE9)


def card_view(*items: discord.ui.Item) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*items, accent_colour=ACCENT_COLOUR))
    return view


def reply_view(title: str, description: str) -> discord.ui.LayoutView:
    return card_view(
        discord.ui.TextDisplay(f"## {discord.utils.escape_markdown(title)}"),
        discord.ui.TextDisplay(description),
    )


def progress_meter(completed: int, total: int) -> str:
    filled = completed * 10 // total if total else 0
    return f"{'▰' * filled}{'▱' * (10 - filled)}　**{completed} / {total}**"


def repo_link(repo: str) -> str:
    return f"[{discord.utils.escape_markdown(repo)}](https://github.com/{repo})"
