import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.assistant import Assistant
from personalecho.cogs.daily import DailyCog
from personalecho.cogs.todo import TodoCog
from personalecho.services.messages import CARD_IDS, message_kind, temporary_lifetime
from personalecho.views.cards import reply_view
from personalecho.views.todo.deadline import DeadlineView
from tests.helpers import assert_card, card_text

DAY = date(2026, 12, 4)


async def history(*messages):
    for message in messages:
        yield message


def components(view):
    return [
        SimpleNamespace(id=item.get("id"), to_dict=lambda item=item: item)
        for item in view.to_components()
    ]


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = PersonalEcho(123)
        self.bot._connection.user = SimpleNamespace(id=999)
        self.assistant = Assistant(self.bot)
        with patch.object(self.assistant, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(self.assistant)
        self.todo = TodoCog(self.bot)
        self.daily = DailyCog(self.bot)
        with patch("personalecho.cogs.todo.Path.cwd", return_value=Path(self.temp.name)):
            await self.bot.add_cog(self.todo)
            await self.bot.add_cog(self.daily)
        self.day_patch = patch.object(self.daily.store, "today", return_value=DAY)
        self.day_patch.start()
        self.channel = Mock(spec=discord.DMChannel)
        self.channel.id = 50
        self.channel.recipient = SimpleNamespace(id=123)
        self.channel.history.return_value = history()
        self.sent = []

        async def send(**kwargs):
            view = kwargs["view"]
            message = self.message(100 + len(self.sent), view)
            image = kwargs.get("file")
            if image is not None:
                message.image_name = image.filename
                message.image_signature = image.fp.read(8)

            async def edit(**options):
                message.components = components(options["view"])

            message.edit.side_effect = edit
            self.sent.append(message)
            return message

        self.channel.send = AsyncMock(side_effect=send)
        user = SimpleNamespace(create_dm=AsyncMock(return_value=self.channel))
        self.user_patch = patch.object(self.bot, "get_user", return_value=user)
        self.user_patch.start()
        self.ready_patch = patch.object(self.bot, "wait_until_ready", new=AsyncMock())
        self.ready_patch.start()
        self.interaction = SimpleNamespace(
            id=5000,
            user=SimpleNamespace(id=123),
            channel=self.channel,
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
            original_response=AsyncMock(return_value=SimpleNamespace(id=5001)),
            delete_original_response=AsyncMock(),
        )

    def message(self, message_id, view, author_id=999):
        return SimpleNamespace(
            id=message_id,
            author=SimpleNamespace(id=author_id, bot=author_id == 999),
            channel=self.channel,
            components=components(view),
            embeds=[],
            flags=discord.MessageFlags(),
            jump_url=f"https://discord.com/channels/@me/50/{message_id}",
            delete=AsyncMock(),
            edit=AsyncMock(),
        )

    async def asyncTearDown(self):
        self.user_patch.stop()
        self.day_patch.stop()
        self.ready_patch.stop()
        await self.bot.close()
        self.temp.cleanup()

    async def test_startup_shows_three_cards_even_with_no_tasks(self):
        await self.assistant.prepare_chat()
        self.assertEqual(
            [message_kind(message) for message in self.sent], ["welcome", "todo", "daily"]
        )
        for message in self.sent:
            self.assertIsNone(temporary_lifetime(message))
        for kind, message in zip(("welcome", "todo", "daily"), self.sent, strict=True):
            self.assertEqual(message.image_name, f"{kind}.png")
            self.assertEqual(message.image_signature, b"\x89PNG\r\n\x1a\n")
            gallery = message.components[0].to_dict()["components"][0]
            self.assertEqual(gallery["type"], 12)
            self.assertEqual(gallery["items"][0]["media"]["url"], f"attachment://{kind}.png")
        for view in self.assistant.dashboard_views.values():
            assert_card(self, view)
            self.assertIsNone(view.timeout)
            self.assertIn("還沒有", card_text(view))
            self.assertFalse(
                any(
                    isinstance(item, discord.ui.Button) and item.label in ("上一頁", "下一頁")
                    for item in view.walk_children()
                )
            )
            await view.on_timeout()
            view.message.delete.assert_not_awaited()
        self.assertTrue(self.bot.chat_ready.is_set())

    async def test_changes_refresh_same_messages_and_slash_list_does_not_duplicate(self):
        await self.assistant.prepare_chat()
        ids = {kind: message.id for kind, message in self.assistant.dashboard_messages.items()}
        await self.todo.add.callback(self.todo, self.interaction, "交件", "2026-12-10")
        self.assertEqual(self.channel.send.await_count, 3)
        for message in self.assistant.dashboard_messages.values():
            for call in message.edit.call_args_list:
                self.assertNotIn("attachments", call.kwargs)
        self.assertIn("交件", card_text(self.assistant.dashboard_views["todo"]))
        task = self.todo.store.list_tasks()[0]
        panel = DeadlineView(self.bot, self.todo.store, task)
        self.interaction.message = self.message(300, panel)
        await panel.apply(self.interaction, due="2026-12-12")
        self.assertIn("2026-12-12", card_text(self.assistant.dashboard_views["todo"]))
        self.interaction.edit_original_response.call_args.kwargs["view"].stop()
        await self.daily.add.callback(self.daily, self.interaction, "閱讀")
        await self.daily.note.callback(self.daily, self.interaction, 1, "讀第 2 章")
        self.assertIn("讀第 2 章", card_text(self.assistant.dashboard_views["daily"]))
        await self.todo.list_tasks.callback(self.todo, self.interaction)
        self.assertIn(
            "回到常駐清單", card_text(self.interaction.followup.send.call_args.kwargs["view"])
        )
        self.assertEqual(
            ids, {kind: message.id for kind, message in self.assistant.dashboard_messages.items()}
        )
        self.assertEqual(self.channel.send.await_count, 3)

    async def test_main_buttons_and_pagination_keep_single_card_within_limits(self):
        for i in range(6):
            self.todo.store.add("*" * 200, "2026-12-10")
        await self.assistant.prepare_chat()
        view = self.assistant.dashboard_views["todo"]
        assert_card(self, view)
        self.interaction.message = view.message
        button = next(
            item
            for item in view.walk_children()
            if isinstance(item, discord.ui.Button) and item.label == "下一頁"
        )
        await button.callback(self.interaction)
        second = self.assistant.dashboard_views["todo"]
        self.assertEqual(second.offset, 5)
        delete = next(
            item
            for item in second.walk_children()
            if isinstance(item, discord.ui.Button) and item.label.startswith("刪除")
        )
        await delete.callback(self.interaction)
        updated = self.assistant.dashboard_views["todo"]
        self.assertEqual(updated.offset, 0)
        assert_card(self, updated)
        complete = next(
            item
            for item in updated.walk_children()
            if isinstance(item, discord.ui.Button) and item.label.startswith("完成")
        )
        await complete.callback(self.interaction)
        self.assertTrue(any(task.done for task in self.todo.store.list_tasks()))
        self.assertEqual(self.channel.send.await_count, 3)
        self.assertTrue(view.is_finished())
        self.interaction.user.id = 456
        self.assertFalse(await updated.interaction_check(self.interaction))

    async def test_daily_rollover_refreshes_primary_and_keeps_history(self):
        task = self.daily.store.add("閱讀")
        self.daily.store.set_done(task.id, DAY, True)
        await self.assistant.prepare_chat()
        old = self.assistant.dashboard_views["daily"]
        self.daily.store.today.return_value = date(2026, 12, 5)
        self.interaction.message = old.message
        self.assertFalse(await old.interaction_check(self.interaction))
        current = self.assistant.dashboard_views["daily"]
        self.assertEqual(current.day, date(2026, 12, 5))
        self.assertFalse(self.daily.store.list_tasks(current.day)[0].done)
        self.assertTrue(self.daily.store.history(task.id)[1][0].done)
        self.assertEqual(self.channel.send.await_count, 3)

    async def test_startup_and_clear_preserve_github_and_primary_but_remove_temporary(self):
        issue_view = reply_view("Issue", "通知")
        issue_view.children[0].id = CARD_IDS["issue"]
        issue = self.message(20, issue_view)
        temporary = self.message(21, reply_view("舊設定", "內容"))
        mine = self.message(22, reply_view("使用者", "內容"), 123)
        self.channel.history.return_value = history(issue, temporary, mine)
        await self.assistant.prepare_chat()
        issue.delete.assert_not_awaited()
        mine.delete.assert_not_awaited()
        temporary.delete.assert_awaited_once()
        another = self.message(30, reply_view("說明", "內容"))
        self.channel.history.return_value = history(*self.sent, issue, another, mine)
        progress = SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
        self.channel.get_partial_message.return_value = progress
        await self.assistant.clear.callback(self.assistant, self.interaction)
        another.delete.assert_awaited_once()
        for message in (*self.sent, issue, mine):
            message.delete.assert_not_awaited()

    async def test_cleanup_policy_and_task_cancellation(self):
        result = self.message(1, reply_view("已儲存", "完成"))
        self.assertEqual(temporary_lifetime(result), 10)
        panel = DeadlineView(self.bot, self.todo.store, self.todo.store.add("交件"))
        temporary = self.message(2, panel)
        self.assertEqual(temporary_lifetime(temporary), 180)
        self.assistant.schedule_cleanup(temporary)
        first = self.assistant.cleanup_tasks[2]
        self.assistant.schedule_cleanup(temporary)
        await asyncio.sleep(0)
        self.assertTrue(first.cancelled())
        loading = self.message(3, reply_view("讀取", ""))
        loading.flags.loading = True
        self.assertIsNone(temporary_lifetime(loading))
        with patch.object(asyncio, "sleep", new=AsyncMock()):
            await self.assistant.expire_message(result, 10)
        result.delete.assert_awaited_once()
        await panel.finish(self.interaction)
        self.interaction.delete_original_response.assert_awaited_once()
        cleanup = self.assistant.cleanup_tasks[2]
        await self.assistant.cog_unload()
        self.assertTrue(cleanup.cancelled())

    async def test_legacy_issue_footer_and_bot_message_events(self):
        legacy = self.message(1, reply_view("Issue", "小助理 發現新 Issue · owner"))
        self.assertEqual(message_kind(legacy), "issue")
        await self.assistant.on_message(legacy)
        self.assertNotIn(legacy.id, self.assistant.cleanup_tasks)
        temporary = self.message(2, reply_view("成功", "已儲存"))
        await self.assistant.on_message(temporary)
        self.assertIn(2, self.assistant.cleanup_tasks)
        first = self.assistant.cleanup_tasks[2]
        await self.assistant.on_message_edit(temporary, temporary)
        self.assertIsNot(first, self.assistant.cleanup_tasks[2])
