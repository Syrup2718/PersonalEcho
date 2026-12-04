import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.assistant import Assistant
from personalecho.cogs.todo import TodoCog
from personalecho.services.todos import Todo, Todos
from personalecho.views.cards import progress_meter
from personalecho.views.todo.list import TodoListView
from tests.helpers import assert_card, card_text, card_title


class TodoStoreTests(unittest.TestCase):
    def test_progress_meter_handles_empty_partial_and_complete(self):
        for done, total, filled in ((0, 0, 0), (0, 4, 0), (1, 4, 2), (4, 4, 10)):
            with self.subTest(done=done, total=total):
                meter = progress_meter(done, total)
                self.assertEqual(meter.count("▰"), filled)
                self.assertEqual(meter.count("▱"), 10 - filled)
                self.assertIn(f"{done} / {total}", meter)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "todos.sqlite3"
        self.store = Todos(self.path)

    def tearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    def test_add_complete_and_reopen_preserve_tasks(self):
        first = self.store.add("  寫文件  ")
        second = self.store.add("回覆 Issue")
        self.assertEqual(first, Todo(1, "寫文件", False))
        self.assertTrue(self.store.complete(first.id))
        self.assertTrue(self.store.complete(first.id))
        self.store.db.close()
        self.store = Todos(self.path)
        self.assertEqual(self.store.list_tasks(), [second, Todo(first.id, first.text, True)])

    def test_remove_missing_ids_and_ids_are_not_reused(self):
        first = self.store.add("第一件事")
        self.assertTrue(self.store.remove(first.id))
        self.assertFalse(self.store.remove(first.id))
        self.assertFalse(self.store.complete(first.id))
        self.assertGreater(self.store.add("第二件事").id, first.id)

    def test_validation_and_sql_content(self):
        for text in ("", "  ", "x" * 201, "一\n二", "一\x00二"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.store.add(text)
        self.assertEqual(self.store.list_tasks(), [])
        text = "完成文件'); DROP TABLE todos; --"
        self.assertEqual(self.store.add(text).text, text)
        self.assertEqual(len(self.store.list_tasks()), 1)


class TodoCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = PersonalEcho(123)
        self.cog = TodoCog(self.bot)
        self.cog.store = Todos(Path(self.temp.name) / "todos.sqlite3")
        with patch.object(self.cog, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(self.cog)
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123),
            channel=Mock(spec=discord.DMChannel),
            message=SimpleNamespace(edit=AsyncMock(), delete=AsyncMock()),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
        )

    async def asyncTearDown(self):
        await self.bot.close()
        self.temp.cleanup()

    async def test_group_registration_and_access(self):
        group = self.bot.tree.get_command("todo")
        self.assertEqual(
            {command.name for command in group.commands},
            {"add", "list", "done", "remove", "deadline"},
        )
        self.assertEqual(group.to_dict(self.bot.tree)["contexts"], [1])
        self.assertEqual(group.get_command("done").parameters[0].display_name, "id")
        self.assertEqual(group.get_command("done").parameters[0].min_value, 1)
        self.assertTrue(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 456
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.assertEqual(self.cog.store.list_tasks(), [])

    async def test_commands_add_complete_remove_and_missing_item(self):
        await self.cog.add.callback(self.cog, self.interaction, "寫文件")
        task = self.cog.store.list_tasks()[0]
        self.assertIn("寫文件", card_text(self.interaction.followup.send.call_args.kwargs["view"]))
        await self.cog.done.callback(self.cog, self.interaction, task.id)
        self.assertTrue(self.cog.store.list_tasks()[0].done)
        await self.cog.remove.callback(self.cog, self.interaction, task.id)
        self.assertEqual(self.cog.store.list_tasks(), [])
        await self.cog.done.callback(self.cog, self.interaction, task.id)
        self.assertIn("找不到", card_title(self.interaction.followup.send.call_args.kwargs["view"]))
        await self.cog.remove.callback(self.cog, self.interaction, task.id)
        self.assertIn("找不到", card_title(self.interaction.followup.send.call_args.kwargs["view"]))
        for call in self.interaction.followup.send.call_args_list:
            assert_card(self, call.kwargs["view"])
            self.assertFalse(call.kwargs.get("ephemeral", False))

    async def test_list_pagination_and_buttons_are_inside_container(self):
        for number in range(6):
            self.cog.store.add(f"待辦 {number}")
        await self.cog.list_tasks.callback(self.cog, self.interaction)
        calls = self.interaction.followup.send.call_args_list
        self.assertEqual(len(calls), 2)
        for call in calls:
            view = call.kwargs["view"]
            assert_card(self, view)
            payload = view.to_components()
            rows = [item for item in payload[0]["components"] if item["type"] == 1]
            self.assertTrue(rows)
            self.assertTrue(
                all(
                    len(row["components"]) == 3
                    for row in rows
                    if row["components"][0]["label"] in ("完成", "已完成")
                )
            )
            self.assertTrue(any(row["components"][0]["label"] == "新增待辦" for row in rows))
            self.assertTrue(
                all(button["type"] == 2 for row in rows for button in row["components"])
            )
            view.stop()
        self.assertIn("第 2 / 2 頁", card_text(calls[1].kwargs["view"]))

    async def test_empty_list(self):
        await self.cog.list_tasks.callback(self.cog, self.interaction)
        view = self.interaction.followup.send.call_args.kwargs["view"]
        assert_card(self, view)
        self.assertIn("還沒有", card_text(view))

    async def test_clear_messages_keeps_todos(self):
        task = self.cog.store.add("清理後繼續做")
        self.bot._connection.user = SimpleNamespace(id=999)

        async def empty_history(**kwargs):
            for item in ():
                yield item

        progress = SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
        self.interaction.id = 1000
        self.interaction.original_response = AsyncMock(return_value=SimpleNamespace(id=1001))
        self.interaction.channel.get_partial_message.return_value = progress
        self.interaction.channel.history = empty_history
        assistant = Assistant(self.bot)
        await assistant.clear.callback(assistant, self.interaction)
        self.assertEqual(self.cog.store.list_tasks(), [task])

    async def test_buttons_complete_then_remove_and_refresh(self):
        task = self.cog.store.add("寫文件")
        view = TodoListView(self.bot, self.cog.store, [task])
        self.assertTrue(await view.interaction_check(self.interaction))
        buttons = [item for item in view.walk_children() if isinstance(item, discord.ui.Button)]
        await buttons[0].callback(self.interaction)
        self.assertTrue(self.cog.store.list_tasks()[0].done)
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        assert_card(self, updated)
        self.assertIn("~~寫文件~~", card_text(updated))
        updated_buttons = [
            item for item in updated.walk_children() if isinstance(item, discord.ui.Button)
        ]
        self.assertTrue(updated_buttons[0].disabled)
        await buttons[0].callback(self.interaction)
        self.assertIn(
            "清單已更新", card_title(self.interaction.followup.send.call_args.kwargs["view"])
        )
        await next(
            button for button in updated_buttons if button.label.startswith("刪除")
        ).callback(self.interaction)
        self.assertEqual(self.cog.store.list_tasks(), [])
        assert_card(self, self.interaction.edit_original_response.call_args.kwargs["view"])

    async def test_remove_last_item_on_last_page_clamps_page(self):
        for number in range(6):
            self.cog.store.add(f"待辦 {number}")
        view = TodoListView(self.bot, self.cog.store, self.cog.store.list_tasks(), offset=5)
        buttons = [item for item in view.walk_children() if isinstance(item, discord.ui.Button)]
        await next(button for button in buttons if button.label.startswith("刪除")).callback(
            self.interaction
        )
        updated = self.interaction.edit_original_response.call_args.kwargs["view"]
        self.assertEqual(updated.offset, 0)
        self.assertNotIn("第 1 / 1 頁", card_text(updated))
        updated.stop()

    async def test_button_rejects_other_users_and_timeout_disables_controls(self):
        self.cog.store.add("寫文件")
        view = TodoListView(self.bot, self.cog.store, self.cog.store.list_tasks())
        self.interaction.user.id = 456
        self.assertFalse(await view.interaction_check(self.interaction))
        self.assertFalse(self.cog.store.list_tasks()[0].done)
        view.message = self.interaction.message
        await view.on_timeout()
        self.assertTrue(
            all(
                item.disabled
                for item in view.walk_children()
                if isinstance(item, discord.ui.Button)
            )
        )
        view.message.delete.assert_awaited_once_with()
        view.stop()

    async def test_stale_buttons_do_not_recreate_deleted_tasks(self):
        task = self.cog.store.add("寫文件")
        view = TodoListView(self.bot, self.cog.store, [task])
        self.cog.store.remove(task.id)
        buttons = [item for item in view.walk_children() if isinstance(item, discord.ui.Button)]
        await buttons[0].callback(self.interaction)
        self.assertEqual(self.cog.store.list_tasks(), [])
        self.assertIn(
            "空空", card_title(self.interaction.edit_original_response.call_args.kwargs["view"])
        )

    async def test_long_and_markdown_text_stay_within_card_limits(self):
        for _ in range(5):
            self.cog.store.add("*" * 200)
        view = TodoListView(self.bot, self.cog.store, self.cog.store.list_tasks())
        assert_card(self, view)
        self.assertIn("\\*", card_text(view))
        view.stop()
