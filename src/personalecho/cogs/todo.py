from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from ..services.todos import Todos
from ..views.cards import reply_view
from ..views.todo.deadline import DeadlineView
from ..views.todo.list import TODOS_PER_PAGE, TodoListView

if TYPE_CHECKING:
    from ..bot import PersonalEcho


class TodoCog(commands.GroupCog, group_name="todo", group_description="幫你記住要做的事"):
    def __init__(self, bot: PersonalEcho) -> None:
        self.bot = bot
        self.store = None

    async def cog_load(self) -> None:
        self.store = Todos(Path.cwd() / "data" / "todos.sqlite3")

    async def cog_unload(self) -> None:
        if self.store is not None:
            self.store.db.close()
            self.store = None

    @app_commands.command(name="add", description="記下一件要做的事")
    @app_commands.describe(text="待辦內容，最多 200 個字元", due="截止日期 YYYY-MM-DD，可留空")
    async def add(
        self, interaction: discord.Interaction, text: str, due: str | None = None
    ) -> None:
        await interaction.response.defer(thinking=True)
        task = self.store.add(text, due)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "記下來囉！",
                f"**#{task.id}** · {discord.utils.escape_markdown(task.text)}"
                + (f"\n📅 {task.due.isoformat()}" if task.due else ""),
            )
        )

    @app_commands.command(name="deadline", description="開啟截止日設定卡片，也能直接指定日期")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="待辦編號", due="截止日期 YYYY-MM-DD；留空開啟設定介面")
    async def deadline(
        self,
        interaction: discord.Interaction,
        task_id: app_commands.Range[int, 1],
        due: str | None = None,
    ) -> None:
        await interaction.response.defer(thinking=True)
        if due is not None:
            self.store.set_due(task_id, due)
            await self.bot.refresh_dashboard()
        task = next((task for task in self.store.list_tasks() if task.id == task_id), None)
        if task is None:
            await interaction.followup.send(
                view=reply_view("找不到這件待辦", "用 `/todo list` 看看目前的編號吧！")
            )
            return
        view = DeadlineView(self.bot, self.store, task)
        try:
            view.message = await interaction.followup.send(view=view, wait=True)
        except Exception:
            view.stop()
            raise

    @app_commands.command(name="list", description="看看待辦清單，也能直接點按鈕完成或刪除")
    async def list_tasks(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        if await self.bot.refresh_dashboard(kind="todo"):
            message = self.bot.get_cog("Assistant").dashboard_messages["todo"]
            await interaction.followup.send(
                view=reply_view("📝 待辦清單", f"[回到常駐清單]({message.jump_url})")
            )
            return
        tasks = self.store.list_tasks()
        if not tasks:
            await interaction.followup.send(
                view=reply_view(
                    "待辦清單空空的！",
                    "有新事情就用 `/todo add` 告訴我吧。",
                )
            )
            return
        for offset in range(0, len(tasks), TODOS_PER_PAGE):
            view = TodoListView(self.bot, self.store, tasks, offset)
            try:
                view.message = await interaction.followup.send(view=view, wait=True)
            except Exception:
                view.stop()
                raise

    @app_commands.command(name="done", description="完成一件待辦")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="待辦編號，例如 1")
    async def done(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1]
    ) -> None:
        await interaction.response.defer(thinking=True)
        found = self.store.complete(task_id)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "又完成一件事！" if found else "找不到這件待辦",
                f"**#{task_id}** 已完成。" if found else "用 `/todo list` 看看目前的編號吧！",
            )
        )

    @app_commands.command(name="remove", description="刪除一件待辦")
    @app_commands.rename(task_id="id")
    @app_commands.describe(task_id="要刪除的待辦編號")
    async def remove(
        self, interaction: discord.Interaction, task_id: app_commands.Range[int, 1]
    ) -> None:
        await interaction.response.defer(thinking=True)
        found = self.store.remove(task_id)
        await self.bot.refresh_dashboard()
        await interaction.followup.send(
            view=reply_view(
                "幫你移除囉！" if found else "找不到這件待辦",
                f"**#{task_id}** 已刪除。" if found else "用 `/todo list` 看看目前的編號吧！",
            )
        )


async def setup(bot: PersonalEcho) -> None:
    await bot.add_cog(TodoCog(bot))
