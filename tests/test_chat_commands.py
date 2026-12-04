import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord

from personalecho.bot import PersonalEcho


async def history(*messages):
    for message in messages:
        yield message


def message(author_id):
    return SimpleNamespace(author=SimpleNamespace(id=author_id), delete=AsyncMock())


class ClearTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = PersonalEcho(123)
        self.bot._connection.user = SimpleNamespace(id=999)
        self.bot.subscriptions = Mock()
        self.progress = SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
        self.channel = Mock(spec=discord.DMChannel)
        self.channel.get_partial_message.return_value = self.progress
        self.channel.history.return_value = history()
        self.interaction = SimpleNamespace(
            id=1000, user=SimpleNamespace(id=123), channel=self.channel,
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            original_response=AsyncMock(return_value=SimpleNamespace(id=1001)),
            edit_original_response=AsyncMock(),
        )

    async def asyncTearDown(self):
        self.bot.subscriptions = None
        await self.bot.close()

    async def test_clear_deletes_only_bot_history_and_keeps_subscriptions(self):
        own, user, other_bot = message(999), message(123), message(888)
        self.channel.history.return_value = history(own, user, other_bot)
        await self.bot.tree.clear(self.interaction)
        own.delete.assert_awaited_once_with()
        user.delete.assert_not_awaited()
        other_bot.delete.assert_not_awaited()
        self.bot.subscriptions.assert_not_called()
        self.assertEqual(self.bot.subscriptions.mock_calls, [])
        options = self.channel.history.call_args.kwargs
        self.assertIsNone(options["limit"])
        self.assertEqual(options["before"].id, self.interaction.id)
        self.assertIn("已刪除 1 則", self.progress.edit.call_args.kwargs["embed"].description)
        self.progress.delete.assert_awaited_once_with(delay=10)
        self.assertFalse(self.bot.tree.clear_lock.locked())

    async def test_empty_history_completes(self):
        await self.bot.tree.clear(self.interaction)
        self.assertIn("已刪除 0 則", self.progress.edit.call_args.kwargs["embed"].description)

    async def test_already_deleted_message_does_not_stop_cleanup(self):
        missing, own = message(999), message(999)
        missing.delete.side_effect = discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "missing")
        self.channel.history.return_value = history(missing, own)
        await self.bot.tree.clear(self.interaction)
        own.delete.assert_awaited_once()
        self.assertIn("已刪除 1 則", self.progress.edit.call_args.kwargs["embed"].description)

    async def test_delete_failure_reports_partial_completion(self):
        first, failed, remaining = message(999), message(999), message(999)
        failed.delete.side_effect = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "denied")
        self.channel.history.return_value = history(first, failed, remaining)
        with self.assertLogs("personalecho.github_commands", level="WARNING"):
            await self.bot.tree.clear(self.interaction)
        remaining.delete.assert_not_awaited()
        embed = self.progress.edit.call_args.kwargs["embed"]
        self.assertEqual(embed.title, "清理尚未完成")
        self.assertIn("已刪除 1 則", embed.description)
        self.progress.delete.assert_not_awaited()
        self.assertFalse(self.bot.tree.clear_lock.locked())

    async def test_history_failure_reports_partial_completion(self):
        async def broken_history():
            yield message(999)
            raise discord.HTTPException(SimpleNamespace(status=503, reason="Unavailable"), "unavailable")

        self.channel.history.return_value = broken_history()
        with self.assertLogs("personalecho.github_commands", level="WARNING"):
            await self.bot.tree.clear(self.interaction)
        self.assertIn("已刪除 1 則", self.progress.edit.call_args.kwargs["embed"].description)
        self.progress.delete.assert_not_awaited()

    async def test_concurrent_clear_does_not_start_second_cleanup(self):
        deleting, finish = asyncio.Event(), asyncio.Event()

        async def wait_for_delete():
            deleting.set()
            await finish.wait()

        own = message(999)
        own.delete.side_effect = wait_for_delete
        self.channel.history.return_value = history(own)
        task = asyncio.create_task(self.bot.tree.clear(self.interaction))
        try:
            await asyncio.wait_for(deleting.wait(), timeout=1)
            await self.bot.tree.clear(self.interaction)
            self.assertEqual(self.interaction.edit_original_response.call_args.kwargs["embed"].title, "正在清理")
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
