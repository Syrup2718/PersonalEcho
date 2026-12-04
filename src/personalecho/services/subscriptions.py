import asyncio
import sqlite3
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

from .github import GitHub, parse_repo


class Subscriptions:
    def __init__(self, path: Path, github: GitHub) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                repo TEXT PRIMARY KEY, started REAL NOT NULL, cursor REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS delivered (
                repo TEXT REFERENCES subscriptions(repo) ON DELETE CASCADE,
                issue INTEGER NOT NULL, PRIMARY KEY (repo, issue)
            );
        """)
        self.github = github
        self.lock = asyncio.Lock()

    def repos(self) -> list[str]:
        return [row[0] for row in self.db.execute("SELECT repo FROM subscriptions ORDER BY repo")]

    async def add(self, url: str) -> tuple[str, bool]:
        repo = parse_repo(url)
        async with self.lock:
            if repo in self.repos():
                return repo, False
            started = time.time()
            info = await self.github.get(f"/repos/{repo}")
            if not info.get("has_issues", False):
                raise ValueError("這個 Repository 沒有啟用 Issues。")
            with self.db:
                self.db.execute(
                    "INSERT INTO subscriptions VALUES (?, ?, ?)", (repo, started, started)
                )
            return repo, True

    async def remove(self, url: str) -> tuple[str, bool]:
        repo = parse_repo(url, allow_short=True)
        async with self.lock:
            with self.db:
                result = self.db.execute("DELETE FROM subscriptions WHERE repo = ?", (repo,))
            return repo, result.rowcount > 0

    async def poll_repo(self, repo: str, notify: Callable[[str, dict], Awaitable[None]]) -> None:
        async with self.lock:
            row = self.db.execute(
                "SELECT started, cursor FROM subscriptions WHERE repo = ?", (repo,)
            ).fetchone()
            if row is None:
                return
            started, cursor = row
            cutoff = time.time()
            async for issue in self.github.issues(repo, cursor):
                created = datetime.fromisoformat(issue["created_at"]).timestamp()
                if not started < created <= cutoff:
                    continue
                if self.db.execute(
                    "SELECT 1 FROM delivered WHERE repo = ? AND issue = ?", (repo, issue["id"])
                ).fetchone():
                    continue
                await notify(repo, issue)
                # shortcut: 送出後、寫入前當機可能重複通知；需要嚴格去重時加入 Discord 訊息對帳。
                with self.db:
                    self.db.execute("INSERT INTO delivered VALUES (?, ?)", (repo, issue["id"]))
            with self.db:
                self.db.execute(
                    "UPDATE subscriptions SET cursor = ? WHERE repo = ?", (cutoff, repo)
                )
