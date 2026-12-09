"""GitHub 适配器：官方 search 端点，匿名 60/h；token 只从环境变量读。"""

from __future__ import annotations

import os
import re
import time
import urllib.parse

from ..http import FetchError, RateLimitedFailure, SourceFailure, request_json
from ..models import Engagement, FetchRequest, Item, SourceResult
from ..timewin import parse_datetime
from .base import failure_result, make_result, strip_html, to_int, truncate

API_VERSION = "2022-11-28"


class GithubAdapter:
    name = "github"
    kind = "engagement"

    def __init__(self, config: dict):
        self.base_url = str(config.get("base_url") or "https://api.github.com").rstrip("/")
        self.per_page = min(50, max(1, int(config.get("per_page") or 20)))
        token_env = str(config.get("token_env") or "CN_PULSE_GITHUB_TOKEN")
        self.credential = os.environ.get(token_env) or os.environ.get("GITHUB_TOKEN") or ""

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        if self.credential:
            headers["Authorization"] = "Bearer " + self.credential
        return headers

    def _search(self, path: str, query: str, sort: str) -> tuple[list[dict], dict]:
        params = urllib.parse.urlencode({
            "q": query,
            "sort": sort,
            "order": "desc",
            "per_page": self.per_page,
        })
        url = f"{self.base_url}{path}?{params}"
        try:
            response, payload = request_json(
                "GET",
                url,
                headers=self._headers(),
                timeout=12.0,
                retries=1,
            )
        except FetchError as exc:
            if exc.status_code == 403:
                raise RateLimitedFailure(
                    "GitHub 403（多半是限流；匿名 60/h）", status_code=403, url=url
                ) from exc
            if exc.status_code == 401:
                raise SourceFailure("GitHub token 无效或已过期", status_code=401, url=url) from exc
            raise
        if not isinstance(payload, dict):
            raise SourceFailure("GitHub 返回不是对象", url=url)
        items = payload.get("items")
        if not isinstance(items, list):
            raise SourceFailure(f"GitHub 返回缺少 items: {payload.get('message')}", url=url)
        return items, response.headers

    def fetch(self, req: FetchRequest) -> SourceResult:
        if req.mode == "discover":
            return SourceResult(
                source=self.name,
                kind=self.kind,
                status="skipped",
                error="GitHub 不参与 discover（PRD 只选掘金/V2EX/B站）",
            )
        started = time.monotonic()
        requests = 0
        warnings: list[str] = []
        items: list[Item] = []
        errors: list[str] = []
        limited = 0
        date = req.window_start.date().isoformat()
        searches = [
            (
                "/search/repositories",
                f"{req.query} in:name,description,readme pushed:>={date}",
                "stars",
                self._map_repo,
            ),
            (
                "/search/issues",
                f"{req.query} in:title,body created:>={date}",
                "comments",
                self._map_issue,
            ),
        ]
        for path, query, sort, mapper in searches:
            requests += 1
            try:
                rows, headers = self._search(path, query, sort)
                if str(headers.get("x-ratelimit-remaining", "")) == "0":
                    warnings.append(f"{path} 本次剩余额度为 0")
                for row in rows:
                    item = mapper(row)
                    if item is not None:
                        items.append(item)
            except RateLimitedFailure as exc:
                limited += 1
                errors.append(str(exc))
                warnings.append(f"{path} 限流: {exc.detail}")
            except FetchError as exc:
                errors.append(f"{path}: {exc.detail}")
                warnings.append(f"{path} 失败: {exc.detail}")

        if items:
            if errors:
                warnings.append("部分 GitHub search 失败，保留已拿到的结果")
            return make_result(
                self.name, self.kind, items[: req.limit],
                warnings=warnings,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                partial=bool(errors),
            )
        if limited and limited == requests:
            return failure_result(
                self.name, self.kind,
                RateLimitedFailure("GitHub 全部 search 限流；匿名 60/h", status_code=403),
                warnings=warnings,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        if errors:
            return failure_result(
                self.name, self.kind,
                SourceFailure("；".join(errors)),
                warnings=warnings,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        return make_result(
            self.name, self.kind, [],
            warnings=warnings + ["请求成功，但 30 天窗口内 0 条"],
            request_count=requests,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )

    def _map_repo(self, row: dict) -> Item | None:
        if not isinstance(row, dict):
            return None
        title = str(row.get("full_name") or "").strip()
        url = str(row.get("html_url") or "").strip()
        if not title or not url:
            return None
        published = parse_datetime(row.get("pushed_at") or row.get("created_at"))
        stars = to_int(row.get("stargazers_count"))
        topics = [str(topic) for topic in row.get("topics") or []]
        return Item(
            source=self.name,
            source_kind=self.kind,
            source_id="repo:" + title,
            title=title,
            url=url,
            canonical_url=url,
            published_at=published,
            author=str((row.get("owner") or {}).get("login") or ""),
            summary=truncate(strip_html(row.get("description")), 500),
            language=str(row.get("language") or "").lower() or "unknown",
            metrics=Engagement(stars=stars),
            metrics_raw={
                "stargazers_count": stars,
                "forks_count": to_int(row.get("forks_count")),
                "open_issues_count": to_int(row.get("open_issues_count")),
            },
            extra={
                "repo": title,
                "language": row.get("language"),
                "topics": topics,
                "kind": "repository",
            },
        )

    def _map_issue(self, row: dict) -> Item | None:
        if not isinstance(row, dict):
            return None
        title = str(row.get("title") or "").strip()
        url = str(row.get("html_url") or "").strip()
        if not title or not url:
            return None
        repo_url = str(row.get("repository_url") or "")
        match = re.search(r"/repos/([^/]+/[^/]+)$", repo_url)
        repo = match.group(1) if match else ""
        reactions = row.get("reactions") if isinstance(row.get("reactions"), dict) else {}
        comments = to_int(row.get("comments"))
        reaction_count = to_int(reactions.get("total_count"))
        return Item(
            source=self.name,
            source_kind=self.kind,
            source_id=f"issue:{repo}#{row.get('number')}",
            title=title,
            url=url,
            canonical_url=url,
            published_at=parse_datetime(row.get("created_at")),
            author=str((row.get("user") or {}).get("login") or ""),
            summary=truncate(strip_html(row.get("body")), 500),
            language="en",
            metrics=Engagement(comments=comments, reactions=reaction_count),
            metrics_raw={
                "comments": comments,
                "reactions_total_count": reaction_count,
                "number": to_int(row.get("number")),
            },
            extra={
                "repo": repo,
                "kind": "issue",
                "state": row.get("state"),
            },
        )
