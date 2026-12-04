import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

from personalecho.bot import PersonalEcho
from personalecho.github import GitHub, GitHubError, Subscriptions, parse_repo
from personalecho.github_commands import issue_embed


def issue(number=1, created=110, **extra):
    return {
        "id": number, "number": number, "title": "New issue",
        "created_at": datetime.fromtimestamp(created, UTC).isoformat(),
        "user": {"login": "tester"}, "body": "Description", **extra,
    }


async def items(*values):
    for value in values:
        yield value


class RepoTests(unittest.TestCase):
    def test_parse_repo(self):
        self.assertEqual(parse_repo(" https://github.com/Owner/Repo.git/ "), "owner/repo")
        for url in ("http://github.com/a/b", "https://github.com.evil/a/b", "https://evil.com/a/b",
                    "https://github.com/a/b/issues", "https://github.com/a/b?x=y", "https://github.com/a/.."):
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse_repo(url)

    def test_embed_limits_and_link(self):
        embed = issue_embed("owner/repo", issue(title="x" * 3000, body="x" * 10000))
        self.assertEqual(embed.url, "https://github.com/owner/repo/issues/1")
        self.assertLessEqual(len(embed.description), 4096)
        self.assertLessEqual(len(embed.fields[1].value), 1024)
        self.assertLessEqual(len(embed), 6000)
        self.assertIn("沒有內容", issue_embed("owner/repo", issue(body=None)).fields[1].value)


class SubscriptionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "subscriptions.sqlite3"
        self.github = Mock()
        self.github.get = AsyncMock(return_value={"has_issues": True})
        self.store = Subscriptions(self.path, self.github)
        with patch("personalecho.github.time.time", return_value=100):
            await self.store.add("https://github.com/Owner/Repo")

    async def asyncTearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    async def test_duplicates_persist_and_remove(self):
        self.assertEqual(await self.store.add("https://github.com/OWNER/REPO/"), ("owner/repo", False))
        reopened = Subscriptions(self.path, self.github)
        self.assertEqual(reopened.repos(), ["owner/repo"])
        reopened.db.close()
        self.assertEqual(await self.store.remove("https://github.com/owner/repo"), ("owner/repo", True))
        self.assertEqual(await self.store.remove("https://github.com/owner/repo"), ("owner/repo", False))

    async def test_invalid_repo_does_not_save(self):
        self.github.get.side_effect = GitHubError("not found")
        with self.assertRaises(GitHubError):
            await self.store.add("https://github.com/owner/missing")
        self.github.get.side_effect = None
        self.github.get.return_value = {"has_issues": False}
        with self.assertRaises(ValueError):
            await self.store.add("https://github.com/owner/disabled")
        self.assertEqual(self.store.repos(), ["owner/repo"])

    async def test_only_new_issues_and_no_duplicates_after_restart(self):
        self.github.issues.side_effect = lambda *args: items(issue(1, 90), issue(2, 110), issue(3, 150))
        notify = AsyncMock()
        with patch("personalecho.github.time.time", return_value=120):
            await self.store.poll_repo("owner/repo", notify)
        notify.assert_awaited_once_with("owner/repo", issue(2, 110))
        self.store.db.close()
        self.store = Subscriptions(self.path, self.github)
        with patch("personalecho.github.time.time", return_value=160):
            await self.store.poll_repo("owner/repo", notify)
        self.assertEqual(notify.await_count, 2)
        self.assertEqual(notify.call_args.args[1]["id"], 3)

    async def test_failed_delivery_retries_without_repeating_successes(self):
        self.github.issues.side_effect = lambda *args: items(issue(1), issue(2))
        notify = AsyncMock(side_effect=[None, RuntimeError("DM unavailable")])
        with patch("personalecho.github.time.time", return_value=120):
            with self.assertRaises(RuntimeError):
                await self.store.poll_repo("owner/repo", notify)
        self.assertEqual(self.store.db.execute("SELECT cursor FROM subscriptions").fetchone()[0], 100)
        notify.reset_mock(side_effect=True)
        with patch("personalecho.github.time.time", return_value=130):
            await self.store.poll_repo("owner/repo", notify)
        notify.assert_awaited_once_with("owner/repo", issue(2))
        self.assertEqual(self.store.db.execute("SELECT cursor FROM subscriptions").fetchone()[0], 130)

    async def test_fetch_failure_keeps_cursor(self):
        async def broken(*args):
            yield issue(1)
            raise GitHubError("next page failed")

        self.github.issues.side_effect = broken
        with patch("personalecho.github.time.time", return_value=120):
            with self.assertRaises(GitHubError):
                await self.store.poll_repo("owner/repo", AsyncMock())
        self.assertEqual(self.store.db.execute("SELECT cursor FROM subscriptions").fetchone()[0], 100)


class GitHubTests(unittest.IsolatedAsyncioTestCase):
    async def test_pagination_and_excluding_pull_requests(self):
        github = GitHub(Mock())
        github.get = AsyncMock(side_effect=[
            [issue(n) for n in range(99)] + [issue(100, pull_request={})], [issue(101)],
        ])
        found = [item async for item in github.issues("owner/repo", 100)]
        self.assertEqual(len(found), 100)
        self.assertNotIn(100, [item["id"] for item in found])
        self.assertEqual(github.get.call_args.args[1]["page"], 2)
        self.assertEqual(github.get.call_args.args[1]["state"], "all")

    async def test_http_errors_and_rate_limit_backoff(self):
        response = Mock(status=429, headers={"Retry-After": "120"})
        context = Mock()
        context.__aenter__ = AsyncMock(return_value=response)
        context.__aexit__ = AsyncMock(return_value=False)
        session = Mock()
        session.get.return_value = context
        github = GitHub(session, "secret")
        with patch("personalecho.github.time.time", return_value=100):
            with self.assertRaises(GitHubError):
                await github.get("/repos/owner/repo")
            with self.assertRaises(GitHubError):
                await github.get("/repos/owner/repo")
        session.get.assert_called_once()
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
        for status in (301, 401, 404, 500):
            response.status = status
            github.retry_at = 0
            with self.subTest(status=status), self.assertRaises(GitHubError):
                await github.get("/repos/owner/repo")


class CommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = PersonalEcho(123)
        self.bot.subscriptions = Mock()
        self.bot.subscriptions.add = AsyncMock(return_value=("owner/repo", True))
        self.bot.subscriptions.remove = AsyncMock(return_value=("owner/repo", True))
        self.interaction = SimpleNamespace(
            user=SimpleNamespace(id=123), channel=Mock(spec=discord.DMChannel),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock(), is_done=Mock(return_value=True)),
            followup=SimpleNamespace(send=AsyncMock()),
        )

    async def asyncTearDown(self):
        self.bot.subscriptions = None
        await self.bot.close()

    async def test_command_registration_and_access(self):
        group = self.bot.tree.get_command("github")
        self.assertEqual({command.name for command in group.commands}, {"add", "list", "remove"})
        payload = group.to_dict(self.bot.tree)
        self.assertEqual(payload["contexts"], [1])
        self.assertTrue(await self.bot.tree.interaction_check(self.interaction))
        self.interaction.user.id = 456
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))
        self.assertIsInstance(self.interaction.response.send_message.call_args.kwargs["embed"], discord.Embed)
        self.interaction.user.id = 123
        self.interaction.channel = Mock(spec=discord.TextChannel)
        self.assertFalse(await self.bot.tree.interaction_check(self.interaction))

    async def test_add_remove_and_list_use_embeds(self):
        await self.bot.tree.add(self.interaction, "https://github.com/owner/repo")
        self.bot.subscriptions.add.assert_awaited_once()
        await self.bot.tree.remove(self.interaction, "https://github.com/owner/repo")
        self.bot.subscriptions.remove.assert_awaited_once()
        self.bot.subscriptions.repos.return_value = [f"owner/repo{n}" for n in range(25)]
        await self.bot.tree.list_repos(self.interaction)
        self.assertEqual(self.interaction.followup.send.await_count, 5)
        for call in self.interaction.followup.send.call_args_list:
            self.assertIsInstance(call.kwargs["embed"], discord.Embed)
            self.assertLessEqual(len(call.kwargs["embed"].description), 4096)
            self.assertFalse(call.kwargs.get("ephemeral", False))
        for call in self.interaction.response.defer.call_args_list:
            self.assertFalse(call.kwargs.get("ephemeral", False))
        pages = [call.kwargs["embed"] for call in self.interaction.followup.send.call_args_list[2:]]
        self.assertEqual([len(page.fields) for page in pages], [10, 10, 5])
        self.assertEqual(pages[1].fields[0].name, "11 · `owner/repo10`")
        self.assertIn("https://github.com/owner/repo10/issues", pages[1].fields[0].value)
        self.assertIn("第 3 / 3 頁", pages[-1].footer.text)

    async def test_empty_list_shows_add_instructions(self):
        self.bot.subscriptions.repos.return_value = []
        await self.bot.tree.list_repos(self.interaction)
        self.interaction.followup.send.assert_awaited_once()
        embed = self.interaction.followup.send.call_args.kwargs["embed"]
        self.assertIn("尚未訂閱", embed.title)
        self.assertIn("/github add repo:", embed.description)

    async def test_list_with_long_repository_names_fits_embed_limits(self):
        repo = "a" * 39 + "/" + "_" * 100
        self.bot.subscriptions.repos.return_value = [repo] * 10
        await self.bot.tree.list_repos(self.interaction)
        embed = self.interaction.followup.send.call_args.kwargs["embed"]
        self.assertLessEqual(len(embed), 6000)
        for field in embed.fields:
            self.assertLessEqual(len(field.name), 256)
            self.assertLessEqual(len(field.value), 1024)

    async def test_notification_is_embed(self):
        user = Mock(send=AsyncMock())
        with patch.object(self.bot, "get_user", return_value=user):
            await self.bot.notify_issue("owner/repo", issue())
        self.assertIsInstance(user.send.call_args.kwargs["embed"], discord.Embed)
