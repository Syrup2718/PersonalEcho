import discord


def card_view(
    *items: discord.ui.Item, colour: discord.Colour | None = None
) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*items, accent_colour=colour or discord.Colour.blurple()))
    return view


def reply_view(title: str, description: str) -> discord.ui.LayoutView:
    return card_view(
        discord.ui.TextDisplay(f"## {discord.utils.escape_markdown(title)}"),
        discord.ui.TextDisplay(description),
    )


def repo_link(repo: str) -> str:
    return f"[{discord.utils.escape_markdown(repo)}](https://github.com/{repo})"
