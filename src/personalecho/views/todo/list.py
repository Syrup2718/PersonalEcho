from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from functools import partial
from typing import TYPE_CHECKING

import discord

from ...services.daily import TAIPEI
from ...services.messages import CARD_IDS
from ...services.todos import Todo, Todos
from ..actions import form_button
from ..cards import ACCENT_COLOUR, progress_meter, reply_view
from ..forms import TodoAddModal
from .deadline import DeadlineView

if TYPE_CHECKING:
    from ...bot import PersonalEcho

logger = logging.getLogger(__name__)
TODOS_PER_PAGE = 5


def due_label(task: Todo, today: date) -> str:
    if task.due is None:
        return ""
    days = (task.due - today).days
    status = "📅 截止"
    if not task.done:
        if days < 0:
            status = f"⚠️ 已逾期 {-days} 天"
        elif days == 0:
            status = "⏰ 今天到期"
        elif days == 1:
            status = "🔔 明天到期"
    return f"{status} · {task.due.isoformat()}"


class TodoListView(discord.ui.LayoutView):
    def __init__(
        self,
        bot: PersonalEcho,
        store: Todos,
        tasks: list[Todo],
        offset: int = 0,
        *,
        reminder: str | None = None,
        today: date | None = None,
        permanent: bool = False,
    ) -> None:
        super().__init__(timeout=None if permanent else 180)
        self.permanent = permanent
        self.bot = bot
        self.store = store
        self.offset = offset
        self.today = today or datetime.now(TAIPEI).date()
        self.message = None
        self.closed = False
        self.lock = asyncio.Lock()
        pending = sum(not task.done for task in tasks)
        images = []
        if permanent:
            images.append(
                discord.ui.MediaGallery(
                    discord.MediaGalleryItem(
                        "attachment://todo.png",
                        description="淡紫色小助理、待辦清單與筆",
                    )
                )
            )
        card = discord.ui.Container(
            *images,
            discord.ui.TextDisplay(f"## {reminder or '📝 待辦清單'}"),
            discord.ui.TextDisplay(
                f"{progress_meter(len(tasks) - pending, len(tasks))} 已完成 · 還有 **{pending}** 件"
                if reminder is None
                else f"{self.today.isoformat()} · 未完成 **{pending}** 件"
            ),
            discord.ui.Separator(),
            accent_colour=ACCENT_COLOUR,
        )
        if not tasks:
            card.add_item(discord.ui.TextDisplay("還沒有待辦，記下一件事吧。"))
        for index, task in enumerate(tasks[offset : offset + TODOS_PER_PAGE]):
            if index:
                card.add_item(discord.ui.Separator())
            text = discord.utils.escape_markdown(task.text)
            label = (
                f"### ✅ **#{task.id}** · ~~{text}~~"
                if task.done
                else f"### ⬜ **#{task.id}** · {text}"
            )
            complete = discord.ui.Button(
                label="已完成" if task.done else "完成",
                style=discord.ButtonStyle.primary,
                disabled=task.done,
            )
            remove = discord.ui.Button(label="刪除", style=discord.ButtonStyle.secondary)
            deadline_button = discord.ui.Button(
                label="截止日",
                emoji="📅",
                style=discord.ButtonStyle.secondary,
            )
            deadline_button.callback = partial(self.open_deadline, task_id=task.id)
            complete.callback = partial(self.update_task, task_id=task.id, remove=False)
            remove.callback = partial(self.update_task, task_id=task.id, remove=True)
            deadline = due_label(task, self.today)
            if deadline:
                label += f"\n-# {deadline}"
            card.add_item(discord.ui.TextDisplay(label))
            card.add_item(discord.ui.ActionRow(complete, deadline_button, remove))
        card.add_item(discord.ui.Separator())
        if permanent:
            card.id = CARD_IDS["todo"]
        row = discord.ui.ActionRow(form_button(bot, "新增待辦", TodoAddModal, emoji="➕"))
        if permanent and len(tasks) > TODOS_PER_PAGE:
            for label, page, disabled in (
                ("上一頁", max(0, offset - TODOS_PER_PAGE), offset == 0),
                ("下一頁", offset + TODOS_PER_PAGE, offset + TODOS_PER_PAGE >= len(tasks)),
            ):
                button = discord.ui.Button(label=label, disabled=disabled)
                button.callback = partial(self.change_page, offset=page)
                row.add_item(button)
        card.add_item(row)
        card.add_item(
            discord.ui.TextDisplay(
                (
                    f"-# 第 {offset // TODOS_PER_PAGE + 1} / {(len(tasks) + TODOS_PER_PAGE - 1) // TODOS_PER_PAGE} 頁 · "
                    if len(tasks) > TODOS_PER_PAGE
                    else "-# "
                )
                + ("常駐清單 · 自動更新" if permanent else "3 分鐘後自動移除")
            )
        )
        self.add_item(card)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.bot.tree.interaction_check(interaction)

    async def change_page(self, interaction: discord.Interaction, *, offset: int) -> None:
        await interaction.response.defer()
        await self.bot.refresh_dashboard(kind="todo", offset=offset)

    async def open_deadline(self, interaction: discord.Interaction, *, task_id: int) -> None:
        task = next((task for task in self.store.list_tasks() if task.id == task_id), None)
        if task is None:
            raise ValueError("這件待辦已被刪除，請回到待辦清單查看。")
        view = DeadlineView(self.bot, self.store, task)
        try:
            await interaction.response.send_message(view=view)
            view.message = await interaction.original_response()
        except Exception:
            view.stop()
            raise

    async def update_task(
        self, interaction: discord.Interaction, *, task_id: int, remove: bool
    ) -> None:
        await interaction.response.defer()
        async with self.lock:
            if self.closed:
                await interaction.followup.send(
                    view=reply_view("清單已更新", "請回到主畫面查看最新待辦。")
                )
                return
            if remove:
                self.store.remove(task_id)
            else:
                self.store.complete(task_id)
            if self.permanent:
                await self.bot.refresh_dashboard(kind="todo")
                return
            await self.bot.refresh_dashboard()
            tasks = self.store.list_tasks()
            if tasks:
                offset = min(self.offset, (len(tasks) - 1) // TODOS_PER_PAGE * TODOS_PER_PAGE)
                view = TodoListView(self.bot, self.store, tasks, offset)
                view.message = interaction.message
            else:
                view = reply_view("待辦清單空空的！", "有新事情可按主畫面的「新增待辦」。")
            self.closed = True
            self.stop()
            try:
                await interaction.edit_original_response(view=view)
            except Exception:
                view.stop()
                raise

    async def on_timeout(self) -> None:
        if self.permanent:
            return
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            for item in self.walk_children():
                if isinstance(item, discord.ui.Button):
                    item.disabled = True
            if self.message is not None:
                try:
                    await self.message.delete()
                except discord.NotFound:
                    pass
                except discord.HTTPException:
                    logger.warning("無法更新逾時的待辦清單。")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await self.bot.tree.on_error(interaction, error)
