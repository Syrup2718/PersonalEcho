import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.cogs.assistant import Assistant
from personalecho.cogs.github import GitHubSubscriptions
from tests.helpers import card_text, card_title


async def history(*messages):
    for message in messages:
        yield message


def message(author_id, message_id=1):
    return SimpleNamespace(id=message_id, author=SimpleNamespace(id=author_id), delete=AsyncMock())


class ClearTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = PersonalEcho(123)
        self.cog = Assistant(self.bot)
        self.github = GitHubSubscriptions(self.bot)
        with patch.object(self.cog, "cog_load", new=AsyncMock()):
            await self.bot.add_cog(self.cog)
        self.ready_patch = patch.object(self.bot, "wait_until_ready", new=AsyncMock())
        self.ready_patch.start()
        self.bot._connection.user = SimpleNamespace(id=999)
        self.github.subscriptions = Mock()
        self.progress = SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
        self.channel = Mock(spec=discord.DMChannel)
        self.channel.get_partial_message.return_value = self.progress
        self.channel.history.return_value = history()
        self.interaction = SimpleNamespace(
            id=1000,
            user=SimpleNamespace(id=123),
            channel=self.channel,
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            original_response=AsyncMock(return_value=SimpleNamespace(id=1001)),
            edit_original_response=AsyncMock(),
        )

    async def asyncTearDown(self):
        self.github.subscriptions = None
        await self.bot.close()
        self.ready_patch.stop()

    async def test_clear_deletes_only_bot_history_and_keeps_subscriptions(self):
        own, user, other_bot = (message(999), message(123), message(888))
        self.channel.history.return_value = history(own, user, other_bot)
        await self.cog.clear.callback(self.cog, self.interaction)
        own.delete.assert_awaited_once_with()
        user.delete.assert_not_awaited()
        other_bot.delete.assert_not_awaited()
        self.github.subscriptions.assert_not_called()
        self.assertEqual(self.github.subscriptions.mock_calls, [])
        options = self.channel.history.call_args.kwargs
        self.assertIsNone(options["limit"])
        self.assertEqual(options["before"].id, self.interaction.id)
        self.assertIn("已刪除 1 則", card_text(self.progress.edit.call_args.kwargs["view"]))
        self.progress.delete.assert_awaited_once_with(delay=10)
        self.assertFalse(self.cog.clear_lock.locked())

    async def test_empty_history_completes(self):
        await self.cog.clear.callback(self.cog, self.interaction)
        self.assertIn("已刪除 0 則", card_text(self.progress.edit.call_args.kwargs["view"]))

    async def test_already_deleted_message_does_not_stop_cleanup(self):
        missing, own = (message(999), message(999))
        missing.delete.side_effect = discord.NotFound(
            SimpleNamespace(status=404, reason="Not Found"), "missing"
        )
        self.channel.history.return_value = history(missing, own)
        await self.cog.clear.callback(self.cog, self.interaction)
        own.delete.assert_awaited_once()
        self.assertIn("已刪除 1 則", card_text(self.progress.edit.call_args.kwargs["view"]))

    async def test_delete_failure_reports_partial_completion(self):
        first, failed, remaining = (message(999), message(999), message(999))
        failed.delete.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"), "denied"
        )
        self.channel.history.return_value = history(first, failed, remaining)
        with self.assertLogs("personalecho.cogs.assistant", level="WARNING"):
            await self.cog.clear.callback(self.cog, self.interaction)
        remaining.delete.assert_not_awaited()
        view = self.progress.edit.call_args.kwargs["view"]
        self.assertEqual(card_title(view), "清理尚未完成")
        self.assertIn("已刪除 1 則", card_text(view))
        self.progress.delete.assert_not_awaited()
        self.assertFalse(self.cog.clear_lock.locked())

    async def test_history_failure_reports_partial_completion(self):

        async def broken_history():
            yield message(999)
            raise discord.HTTPException(
                SimpleNamespace(status=503, reason="Unavailable"), "unavailable"
            )

        self.channel.history.return_value = broken_history()
        with self.assertLogs("personalecho.cogs.assistant", level="WARNING"):
            await self.cog.clear.callback(self.cog, self.interaction)
        self.assertIn("已刪除 1 則", card_text(self.progress.edit.call_args.kwargs["view"]))
        self.progress.delete.assert_not_awaited()

    async def test_concurrent_clear_does_not_start_second_cleanup(self):
        deleting, finish = (asyncio.Event(), asyncio.Event())

        async def wait_for_delete():
            deleting.set()
            await finish.wait()

        own = message(999)
        own.delete.side_effect = wait_for_delete
        self.channel.history.return_value = history(own)
        task = asyncio.create_task(self.cog.clear.callback(self.cog, self.interaction))
        try:
            await asyncio.wait_for(deleting.wait(), timeout=1)
            await self.cog.clear.callback(self.cog, self.interaction)
            self.assertEqual(
                card_title(self.interaction.edit_original_response.call_args.kwargs["view"]),
                "正在清理",
            )
            self.channel.history.assert_called_once()
        finally:
            finish.set()
            await task

    async def test_clear_registration_and_access(self):
        command = self.bot.tree.get_command("clear")
        self.assertEqual(command.to_dict(self.bot.tree)["contexts"], [1])
        self.assertTrue(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 456
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.channel.history.assert_not_called()

    async def test_help_is_registered_and_replies_with_commands(self):
        command = self.bot.tree.get_command("help")
        self.assertEqual(command.to_dict(self.bot.tree)["contexts"], [1])
        self.assertTrue(command.description)
        self.bot.assistant_name = "小藍"
        await self.cog.help.callback(self.cog, self.interaction)
        response = self.interaction.response.send_message.call_args.kwargs
        self.assertEqual(card_title(response["view"]), "小藍")
        self.assertIn("GitHub", card_text(response["view"]))
        self.assertIn("每日任務", card_text(response["view"]))
        self.assertTrue(
            any(isinstance(item, discord.ui.Select) for item in response["view"].walk_children())
        )
        self.assertNotIn("!help", card_text(response["view"]))
        self.assertFalse(response.get("ephemeral", False))

    async def test_clear_keeps_welcome_banner(self):
        banner, reply = (message(999, 50), message(999, 60))
        self.cog.welcome_message_id = banner.id
        self.channel.history.return_value = history(banner, reply)
        await self.cog.clear.callback(self.cog, self.interaction)
        banner.delete.assert_not_awaited()
        reply.delete.assert_awaited_once()
        self.assertIn("已刪除 1 則", card_text(self.progress.edit.call_args.kwargs["view"]))

    async def test_startup_deletes_old_banner_then_sends_new_banner(self):
        self.bot.assistant_name = "小藍"
        old_banner, user_message = (message(999), message(123))
        self.channel.history.return_value = history(old_banner, user_message)
        user = SimpleNamespace(create_dm=AsyncMock(return_value=self.channel))

        async def send_banner(**kwargs):
            old_banner.delete.assert_awaited_once()
            user_message.delete.assert_not_awaited()
            self.assertNotIn("embed", kwargs)
            self.assertNotIn("embeds", kwargs)
            self.assertIsInstance(kwargs["view"], discord.ui.LayoutView)
            self.assertTrue(kwargs["view"].has_components_v2())
            cards = kwargs["view"].to_components()
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0]["type"], 17)
            children = cards[0]["components"]
            self.assertEqual(children[0]["type"], 12)
            self.assertEqual(children[0]["items"][0]["media"]["url"], "attachment://welcome.png")
            self.assertTrue(children[2]["content"].startswith("## "))
            self.assertIn("小藍", children[2]["content"])
            self.assertNotIn("/github add", card_text(kwargs["view"]))
            self.assertNotIn("/help", card_text(kwargs["view"]))
            self.assertEqual(children[-1]["type"], 1)
            self.assertEqual(len(children[-1]["components"]), 2)
            self.assertEqual(kwargs["file"].filename, "welcome.png")
            self.assertEqual(kwargs["file"].fp.read(8), b"\x89PNG\r\n\x1a\n")
            return SimpleNamespace(id=2000)

        self.channel.send = AsyncMock(side_effect=send_banner)
        with patch.object(self.bot, "get_user", return_value=user):
            await self.cog.prepare_chat()
        self.assertEqual(self.cog.welcome_message_id, 2000)
        self.assertTrue(self.bot.chat_ready.is_set())
        self.assertEqual(self.github.subscriptions.mock_calls, [])

    async def test_reconnect_does_not_repeat_startup_cleanup(self):
        user = SimpleNamespace(create_dm=AsyncMock(return_value=self.channel))
        self.channel.send = AsyncMock(return_value=SimpleNamespace(id=2000))
        with patch.object(self.bot, "get_user", return_value=user):
            await self.cog.cog_load()
            first_task = self.cog.startup_task
            await self.bot.on_ready()
            await first_task
            await self.bot.on_ready()
        self.assertIs(self.cog.startup_task, first_task)
        self.channel.send.assert_awaited_once()
        self.channel.history.assert_called_once()

    async def test_startup_partial_cleanup_shows_warning_and_still_sends_banner(self):
        failed = message(999)
        failed.delete.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"), "denied"
        )
        self.channel.history.return_value = history(failed)
        self.channel.send = AsyncMock(return_value=SimpleNamespace(id=2000))
        user = SimpleNamespace(create_dm=AsyncMock(return_value=self.channel))
        with (
            patch.object(self.bot, "get_user", return_value=user),
            self.assertLogs("personalecho.cogs.assistant", level="WARNING"),
        ):
            await self.cog.prepare_chat()
        children = self.channel.send.call_args.kwargs["view"].to_components()[0]["components"]
        self.assertTrue(any("未清除" in item.get("content", "") for item in children))
        self.assertEqual(self.cog.welcome_message_id, 2000)
        self.assertTrue(self.bot.chat_ready.is_set())

    async def test_issue_polling_waits_for_banner_initialization(self):
        ready = asyncio.Event()

        async def wait_ready():
            ready.set()

        with patch.object(self.bot, "wait_until_ready", side_effect=wait_ready):
            waiting = asyncio.create_task(self.github.before_check_issues())
            try:
                await asyncio.wait_for(ready.wait(), timeout=1)
                self.assertFalse(waiting.done())
                self.bot.chat_ready.set()
                await asyncio.wait_for(waiting, timeout=1)
            finally:
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
