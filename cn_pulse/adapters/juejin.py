"""掘金适配器：免 key 搜索，20 条/页，本地按 ctime 过滤 30 天。"""

from __future__ import annotations

import time

from ..http import FetchError, request_json
from ..models import Engagement, FetchRequest, Item, SourceResult
from ..timewin import parse_datetime
from .base import failure_result, make_result, strip_html, to_int, truncate

SEARCH_PATH = "/search_api/v1/search?aid=2608&spider=0"


class JuejinAdapter:
    name = "juejin"
    kind = "engagement"

    def __init__(self, config: dict):
        self.base_url = str(config.get("base_url") or "https://api.juejin.cn").rstrip("/")
        self.pages = int(config.get("pages") or 3)

    def _pages_for(self, depth: str) -> int:
        return {"quick": 1, "default": self.pages, "deep": 5}.get(depth, self.pages)

    def fetch(self, req: FetchRequest) -> SourceResult:
        started = time.monotonic()
        requests = 0
        items: list[Item] = []
        warnings: list[str] = []
        partial = False
        start_epoch = int(req.window_start.timestamp())
        end_epoch = int(req.window_end.timestamp())
        cursor = "0"
        seen: set[str] = set()
        page1_retries = 0
        pages = self._pages_for(req.depth)
        url = self.base_url + SEARCH_PATH

        page = 1
        while page <= pages:
            body = {
                "key_word": req.query,
                "id_type": 2,
                "cursor": cursor,
                "limit": 20,
                "search_type": 0,
                "sort_type": 1,
                "version": 1,
            }
            requests += 1
            try:
                response, payload = request_json(
                    "POST",
                    url,
                    json_body=body,
                    headers={
                        "Origin": "https://juejin.cn",
                        "Referer": "https://juejin.cn/",
                    },
                    timeout=min(10.0, req.timeout_s),
                    retries=1,
                )
                if not isinstance(payload, dict) or payload.get("err_no") != 0:
                    detail = payload.get("err_msg") if isinstance(payload, dict) else type(payload).__name__
                    raise FetchError("error", f"掘金返回异常: {detail}", status_code=response.status, url=url)
                rows = payload.get("data")
                if not isinstance(rows, list):
                    raise FetchError("error", "掘金 data 不是列表", status_code=response.status, url=url)
            except FetchError as exc:
                if page == 1:
                    return failure_result(
                        self.name, self.kind, exc,
                        request_count=requests,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                    )
                partial = True
                warnings.append(f"第 {page} 页失败，保留前 {page - 1} 页: {exc.detail}")
                if not items:
                    return failure_result(
                        self.name, self.kind, exc,
                        warnings=warnings,
                        request_count=requests,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        partial=True,
                    )
                break

            page_created: list[int] = []
            for row in rows:
                model = row.get("result_model") if isinstance(row, dict) else None
                info = model.get("article_info") if isinstance(model, dict) else None
                if not isinstance(info, dict):
                    continue
                article_id = str(model.get("article_id") or info.get("article_id") or "")
                if not article_id or article_id in seen:
                    continue
                created = to_int(info.get("ctime"))
                if created:
                    page_created.append(created)
                if not created or created < start_epoch or created > end_epoch:
                    continue
                title = strip_html(info.get("title"))
                if not title:
                    continue
                seen.add(article_id)
                author_info = model.get("author_user_info") if isinstance(model, dict) else None
                author = str(author_info.get("user_name") or "") if isinstance(author_info, dict) else ""
                tags = []
                for tag in model.get("tags") or []:
                    if isinstance(tag, dict) and tag.get("tag_name"):
                        tags.append(str(tag.get("tag_name")))
                metrics = Engagement(
                    likes=to_int(info.get("digg_count")),
                    comments=to_int(info.get("comment_count")),
                    saves=to_int(info.get("collect_count")),
                    views=to_int(info.get("view_count")),
                )
                published = parse_datetime(created)
                items.append(Item(
                    source=self.name,
                    source_kind=self.kind,
                    source_id=article_id,
                    title=title,
                    url=f"https://juejin.cn/post/{article_id}",
                    canonical_url=f"https://juejin.cn/post/{article_id}",
                    published_at=published,
                    author=author,
                    summary=truncate(strip_html(info.get("brief_content")), 500),
                    language="zh",
                    metrics=metrics,
                    metrics_raw={
                        "digg_count": to_int(info.get("digg_count")),
                        "comment_count": to_int(info.get("comment_count")),
                        "collect_count": to_int(info.get("collect_count")),
                        "view_count": to_int(info.get("view_count")),
                        "ctime": created,
                    },
                    extra={
                        "tags": tags,
                        "category": str((model.get("category") or {}).get("category_name") or "")
                        if isinstance(model.get("category"), dict) else "",
                    },
                ))

            # 实测掘金 sort_type=1 偶发返回旧结果（同一请求多次调用会在新旧两套里切换）；
            # 第 1 页窗口内 0 条时重试，最多 4 次，避免把“这次拿到旧缓存”误报成 empty。
            if page == 1 and not items and page1_retries < 4:
                page1_retries += 1
                warnings.append(f"第 1 页窗口内 0 条，重试 {page1_retries}/4")
                cursor = "0"
                continue

            # 页内日期是混的；只有整页都早于窗口才停。
            if page_created and max(page_created) < start_epoch:
                break
            next_cursor = payload.get("cursor")
            if not payload.get("has_more") or not next_cursor:
                break
            cursor = str(next_cursor)
            if len(items) >= req.limit:
                break
            page += 1

        if not items:
            warnings.append(f"请求成功，{req.window_start.date()} 至 {req.window_end.date()} 窗口内 0 条")
            return make_result(
                self.name, self.kind, [],
                warnings=warnings,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                partial=partial,
            )
        if len(items) > req.limit:
            items = items[: req.limit]
        return make_result(
            self.name, self.kind, items,
            warnings=warnings,
            request_count=requests,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            partial=partial,
        )
