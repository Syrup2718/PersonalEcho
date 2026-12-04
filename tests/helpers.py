import discord
from discord.http import handle_message_parameters


def text_blocks(view: discord.ui.LayoutView) -> list[str]:
    return [
        item.content for item in view.walk_children() if isinstance(item, discord.ui.TextDisplay)
    ]


def card_text(view: discord.ui.LayoutView) -> str:
    return "\n".join(text_blocks(view))


def card_title(view: discord.ui.LayoutView) -> str:
    return text_blocks(view)[0].removeprefix("## ")


def assert_card(test, view: discord.ui.LayoutView) -> None:
    test.assertIsInstance(view, discord.ui.LayoutView)
    test.assertTrue(view.has_components_v2())
    test.assertEqual(len(view.children), 1)
    test.assertIsInstance(view.children[0], discord.ui.Container)
    test.assertLessEqual(len(list(view.walk_children())), 40)
    test.assertLessEqual(sum(map(len, text_blocks(view))), 4000)
    with handle_message_parameters(view=view) as params:
        test.assertTrue(params.payload["flags"] & (1 << 15))
        test.assertNotIn("embeds", params.payload)
