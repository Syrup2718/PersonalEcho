import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import aiohttp


def parse_repo(url: str, *, allow_short: bool = False) -> str:
    prefix = r"(?:https://github\.com/)?" if allow_short else r"https://github\.com/"
    match = re.fullmatch(
        prefix + r"([A-Za-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})/?",
        url.strip(),
        re.IGNORECASE,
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
    def __init__(self, session: aiohttp.ClientSession, token: str = "") -> None:
        self.session = session
        self.headers = {"Accept": "application/vnd.github+json", "User-Agent": "PersonalEcho"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.retry_at = 0.0

    async def get(self, path: str, params: dict[str, str | int] | None = None) -> dict | list[dict]:
        if time.time() < self.retry_at:
            raise GitHubError("GitHub API 暫時限流，稍後會自動重試。")
        async with self.session.get(
            f"https://api.github.com{path}",
            params=params,
            headers=self.headers,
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

    async def issues(self, repo: str, since: float) -> AsyncIterator[dict]:
        page = 1
        while True:
            items = await self.get(
                f"/repos/{repo}/issues",
                {
                    "state": "all",
                    "sort": "updated",
                    "direction": "asc",
                    "since": datetime.fromtimestamp(since - 2, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "per_page": 100,
                    "page": page,
                },
            )
            for item in items:
                if "pull_request" not in item:
                    yield item
            if len(items) < 100:
                break
            page += 1
