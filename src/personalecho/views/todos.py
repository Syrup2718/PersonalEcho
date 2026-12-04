from __future__ import annotations

import asyncio
import logging
from functools import partial
from typing import TYPE_CHECKING

import discord

from ..services.todos import Todo, Todos
from .cards import ACCENT_COLOUR, progress_meter, reply_view

if TYPE_CHECKING:
    from ..bot import PersonalEcho

logger = logging.getLogger(__name__)
TODOS_PER_PAGE = 5


class TodoListView(discord.ui.LayoutView):
    def __init__(self, bot: PersonalEcho, store: Todos, tasks: list[Todo], offset: int = 0) -> None:
        super().__init__(timeout=180)
        self.bot = bot
        self.store = store
        self.offset = offset
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        pending = sum(not task.done for task in tasks)
        card = discord.ui.Container(
            discord.ui.TextDisplay("## 📝 待辦清單"),
            discord.ui.TextDisplay(
                f"{progress_meter(len(tasks) - pending, len(tasks))} 已完成 · 待辦 **{pending}**"
            ),
            discord.ui.Separator(),
            accent_colour=ACCENT_COLOUR,
        )
        for task in tasks[offset : offset + TODOS_PER_PAGE]:
            text = discord.utils.escape_markdown(task.text)
            label = (
                f"✅ **#{task.id}** · ~~{text}~~" if task.done else f"⬜ **#{task.id}** · {text}"
            )
            complete = discord.ui.Button(
                label=f"完成 #{task.id}",
                style=discord.ButtonStyle.primary,
                disabled=task.done,
            )
            remove = discord.ui.Button(
                label=f"刪除 #{task.id}", style=discord.ButtonStyle.secondary
            )
            complete.callback = partial(self.update_task, task_id=task.id, remove=False)
            remove.callback = partial(self.update_task, task_id=task.id, remove=True)
            card.add_item(discord.ui.TextDisplay(label))
            card.add_item(discord.ui.ActionRow(complete, remove))
        card.add_item(discord.ui.Separator())
        card.add_item(discord.ui.TextDisplay("`/todo add`　再記一件事"))
        card.add_item(
            discord.ui.TextDisplay(
                f"-# 第 {offset // TODOS_PER_PAGE + 1} / {(len(tasks) + TODOS_PER_PAGE - 1) // TODOS_PER_PAGE} 頁 · 按鈕 3 分鐘內有效"
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def update_task(
        self, interaction: discord.Interaction, *, task_id: int, remove: bool
    ) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("清單已更新", "用 `/todo list` 看看最新待辦吧！")
                )
                return
            if remove:
                self.store.remove(task_id)
            else:
                self.store.complete(task_id)
            tasks = self.store.list_tasks()
            if tasks:
                offset = min(self.offset, (len(tasks) - 1) // TODOS_PER_PAGE * TODOS_PER_PAGE)
                view = TodoListView(self.bot, self.store, tasks, offset)
                view.message = interaction.message
            else:
                view = reply_view("待辦清單空空的！", "有新事情就用 `/todo add` 告訴我吧。")
            self.closed = True
            self.stop()
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise

    async def on_timeout(self) -> None:
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            for item in self.walk_children():
                if isinstance(item, discord.ui.Button):
                    item.disabled = True
            if self.message is not None:
                try:
                    await self.message.edit(view=self)
                except discord.HTTPException:
                    logger.warning("無法更新逾時的待辦清單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
