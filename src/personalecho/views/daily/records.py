from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import discord

from ..actions import invoke
from ..cards import ACCENT_COLOUR, reply_view
from ..settings import SettingsView

if TYPE_CHECKING:
    from ...bot import PersonalEcho


class DailyRecordsView(SettingsView):
    def __init__(
        self, bot: PersonalEcho, tasks: list[tuple[int, str, bool]], offset: int = 0
    ) -> None:
        super().__init__(bot)
        self.tasks = tasks
        self.select = discord.ui.Select(
            placeholder="選擇要看的任務",
            options=[
                discord.SelectOption(
                    label=f"#{task_id} · {text}"[:100],
                    value=str(task_id),
                    description="每天進行中" if active else "已停止，紀錄保留",
                )
                for task_id, text, active in tasks[offset : offset + 25]
            ],
        )
        self.select.callback = self.choose
        card = discord.ui.Container(
            discord.ui.TextDisplay("## 📒 每日任務紀錄"),
            discord.ui.ActionRow(self.select),
            accent_colour=ACCENT_COLOUR,
        )
        if len(tasks) > 25:
            row = discord.ui.ActionRow()
            for label, page, disabled in (
                ("上一頁", max(0, offset - 25), offset == 0),
                ("下一頁", offset + 25, offset + 25 >= len(tasks)),
            ):
                button = discord.ui.Button(label=label, disabled=disabled)
                button.callback = partial(self.change_page, offset=page)
                row.add_item(button)
            card.add_item(row)
        card.add_item(discord.ui.TextDisplay("-# 可查看已停止任務的紀錄 · 3 分鐘後移除"))
        self.add_item(card)

    async def choose(self, interaction: discord.Interaction) -> None:
        task_id = int(self.select.values[0])
        if task_id not in {task_id for task_id, _, _ in self.tasks}:
            raise ValueError("這個選項已失效，請重新開啟紀錄。")
        await invoke(self.bot, interaction, group="daily", name="history", task_id=task_id)

    async def change_page(self, interaction: discord.Interaction, *, offset: int) -> None:
        view = DailyRecordsView(self.bot, self.tasks, offset)
        view.message = interaction.message
        try:
            await interaction.response.edit_message(view=view)
        except Exception:
            view.stop()
            raise
        self.closed = True
        self.stop()


async def open_records(bot: PersonalEcho, interaction: discord.Interaction) -> None:
    if not await bot.tree.interaction_check(interaction):
        return
    cog = bot.get_cog("DailyCog")
    if cog is None or cog.store is None:
        raise ValueError("功能暫時無法使用，請稍後再試。")
    tasks = cog.store.history_tasks()
    if not tasks:
        await interaction.response.send_message(
            view=reply_view("還沒有紀錄", "新增每日任務後，就會出現在這裡。")
        )
        return
    view = DailyRecordsView(bot, tasks)
    try:
        await interaction.response.send_message(view=view)
        view.message = await interaction.original_response()
    except Exception:
        view.stop()
        raise
