import asyncio
import re
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import aiohttp


def parse_repo(url: str, *, allow_short: bool = False) -> str:
    prefix = r"(?:https://github\.com/)?" if allow_short else r"https://github\.com/"
    match = re.fullmatch(
        prefix + r"([A-Za-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})/?",
        url.strip(), re.IGNORECASE,
    )
    if not match or match[2] in (".", ".."):
        raise ValueError("請提供有效的 Repository，例如 https://github.com/owner/repo。")
    repo = match[2].removesuffix(".git")
    if not repo or repo in (".", ".."):
        raise ValueError("Repository 名稱無效。")
    return f"{match[1]}/{repo}".lower()


class GitHubError(Exception):
    pass


class GitHub:
    def __init__(self, session: aiohttp.ClientSession, token: str = ""):
        self.session = session
        self.headers = {"Accept": "application/vnd.github+json", "User-Agent": "PersonalEcho"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.retry_at = 0.0

    async def get(self, path: str, params=None):
        if time.time() < self.retry_at:
            raise GitHubError("GitHub API 暫時限流，稍後會自動重試。")
        async with self.session.get(
            f"https://api.github.com{path}", params=params, headers=self.headers,
            allow_redirects=False,
        ) as response:
            if response.status in (403, 429):
                self.retry_at = max(
                    time.time() + max(60, int(response.headers.get("Retry-After", "60"))),
                    float(response.headers.get("X-RateLimit-Reset", "0")),
                )
                raise GitHubError("GitHub 拒絕存取或 API 限流，請檢查 Token 權限或稍後重試。")
            if response.status == 404:
                raise GitHubError("找不到 Repository，請確認連結與 GitHub Token 的存取權限。")
            if response.status != 200:
                raise GitHubError(f"GitHub API 回應 HTTP {response.status}，請稍後重試或檢查設定。")
            return await response.json()

    async def issues(self, repo: str, since: float):
        page = 1
        while True:
            items = await self.get(f"/repos/{repo}/issues", {
                "state": "all", "sort": "updated", "direction": "asc",
                "since": datetime.fromtimestamp(since - 2, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "per_page": 100, "page": page,
            })
            for item in items:
                if "pull_request" not in item:
                    yield item
            if len(items) < 100:
                break
            page += 1


class Subscriptions:
    def __init__(self, path: Path, github: GitHub):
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
                self.db.execute("INSERT INTO subscriptions VALUES (?, ?, ?)", (repo, started, started))
            return repo, True

    async def remove(self, url: str) -> tuple[str, bool]:
        repo = parse_repo(url, allow_short=True)
        async with self.lock:
            with self.db:
                result = self.db.execute("DELETE FROM subscriptions WHERE repo = ?", (repo,))
            return repo, result.rowcount > 0

    async def poll_repo(self, repo: str, notify):
        async with self.lock:
            row = self.db.execute("SELECT started, cursor FROM subscriptions WHERE repo = ?", (repo,)).fetchone()
            if row is None:
                return
            started, cursor = row
            cutoff = time.time()
            async for issue in self.github.issues(repo, cursor):
                created = datetime.fromisoformat(issue["created_at"]).timestamp()
                if not started < created <= cutoff:
                    continue
                if self.db.execute("SELECT 1 FROM delivered WHERE repo = ? AND issue = ?", (repo, issue["id"])).fetchone():
                    continue
                await notify(repo, issue)
                # shortcut: 送出後、寫入前當機可能重複通知；需要嚴格去重時加入 Discord 訊息對帳。
                with self.db:
                    self.db.execute("INSERT INTO delivered VALUES (?, ?)", (repo, issue["id"]))
            with self.db:
                self.db.execute("UPDATE subscriptions SET cursor = ? WHERE repo = ?", (cutoff, repo))
