from __future__ import annotations

from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from ..bot import PersonalEcho


async def invoke(
    bot: PersonalEcho,
    interaction: discord.Interaction,
    *,
    group: str | None = None,
    name: str,
    **parameters: object,
) -> None:
    if not await bot.tree.interaction_check(interaction):
        return
    command = bot.tree.get_command(group or name)
    if command is not None and group is not None:
        command = command.get_command(name)
    if command is None:
        raise ValueError("功能暫時無法使用，請稍後再試。")
    await command.callback(command.binding, interaction, **parameters)


def action_button(
    bot: PersonalEcho,
    label: str,
    *,
    name: str,
    group: str | None = None,
    emoji: str | None = None,
    parameters: dict[str, object] | None = None,
    custom_id: str | None = None,
    disabled: bool = False,
) -> discord.ui.Button:
    button = discord.ui.Button(label=label, emoji=emoji, disabled=disabled)
    if custom_id is not None:
        button.custom_id = custom_id

    async def execute(interaction: discord.Interaction) -> None:
        try:
            await invoke(bot, interaction, group=group, name=name, **(parameters or {}))
        except Exception as error:
            await bot.tree.on_error(interaction, error)

    button.callback = execute
    return button


def form_button(
    bot: PersonalEcho,
    label: str,
    modal: type[discord.ui.Modal],
    *,
    emoji: str | None = None,
) -> discord.ui.Button:
    button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.primary)

    async def open_form(interaction: discord.Interaction) -> None:
        try:
            if await bot.tree.interaction_check(interaction):
                await interaction.response.send_modal(modal(bot))
        except Exception as error:
            await bot.tree.on_error(interaction, error)

    button.callback = open_form
    return button
