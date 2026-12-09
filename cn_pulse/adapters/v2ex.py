"""V2EX 适配器：SOV2EX 搜索 + 官方回复接口（保守 120/h，只富化前 3）。"""

from __future__ import annotations

import time
import urllib.parse

from ..http import FetchError, request_json
from ..models import Engagement, FetchRequest, Item, SourceResult
from ..timewin import epoch_seconds, parse_datetime
from .base import failure_result, make_result, strip_html, to_int, truncate


class V2exAdapter:
    name = "v2ex"
    kind = "engagement"

    def __init__(self, config: dict):
        self.search_url = str(config.get("search_url") or "https://www.sov2ex.com/api/search")
        self.replies_url = str(config.get("replies_url") or "https://www.v2ex.com/api/replies/show.json")
        self.enrich_top = int(config.get("enrich_top") or 3)

    def _size(self, depth: str) -> int:
        return {"quick": 10, "default": 20, "deep": 40}.get(depth, 20)

    def fetch(self, req: FetchRequest) -> SourceResult:
        started = time.monotonic()
        requests = 0
        warnings: list[str] = []
        params = {
            "q": req.query,
            "size": min(self._size(req.depth), 50),
            "sort": "sumup",
            "operator": "and",
            "gte": epoch_seconds(req.window_start),
            "lte": epoch_seconds(req.window_end),
        }
        sep = "&" if "?" in self.search_url else "?"
        search_url = self.search_url + sep + urllib.parse.urlencode(params)
        requests += 1
        try:
            response, payload = request_json(
                "GET",
                search_url,
                headers={"Referer": "https://www.v2ex.com/"},
                timeout=min(10.0, req.timeout_s),
                retries=1,
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("hits"), list):
                detail = payload.get("message") if isinstance(payload, dict) else type(payload).__name__
                raise FetchError("error", f"SOV2EX 返回异常: {detail}", status_code=response.status, url=search_url)
        except FetchError as exc:
            return failure_result(
                self.name, self.kind, exc,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )

        items: list[Item] = []
        seen: set[str] = set()
        for hit in payload["hits"]:
            source = hit.get("_source") if isinstance(hit, dict) else None
            if not isinstance(source, dict):
                continue
            topic_id = source.get("id")
            if topic_id is None or str(topic_id) in seen:
                continue
            created = parse_datetime(source.get("created"))
            if created is not None and not req.window_start <= created <= req.window_end:
                continue
            title = strip_html(source.get("title"))
            if not title:
                continue
            seen.add(str(topic_id))
            member = source.get("member")
            author = ""
            if isinstance(member, dict):
                author = str(member.get("username") or "")
            elif member:
                author = str(member)
            node = source.get("node")
            node_name = node.get("name") if isinstance(node, dict) else (str(node) if node else "")
            replies = to_int(source.get("replies"))
            items.append(Item(
                source=self.name,
                source_kind=self.kind,
                source_id=str(topic_id),
                title=title,
                url=f"https://v2ex.com/t/{topic_id}",
                canonical_url=f"https://v2ex.com/t/{topic_id}",
                published_at=created,
                author=author,
                summary=truncate(strip_html(source.get("content")), 500),
                language="zh",
                metrics=Engagement(replies=replies),
                metrics_raw={"replies": replies},
                extra={"node": str(node_name)},
            ))

        if not items:
            warnings.append(f"请求成功，{req.window_start.date()} 至 {req.window_end.date()} 窗口内 0 条")
            return make_result(
                self.name, self.kind, [],
                warnings=warnings,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )

        items.sort(key=lambda item: item.metrics.replies, reverse=True)
        items = items[: req.limit]
        # 只富化有回复数的前 3：0 回复没有可刷新的量，避免 3 次无意义超时。
        targets = [item for item in items if item.metrics.replies > 0][: self.enrich_top]
        for item in targets:
            requests += 1
            url = self.replies_url + ("&" if "?" in self.replies_url else "?") + urllib.parse.urlencode({
                "topic_id": item.source_id,
            })
            try:
                _, reply_payload = request_json(
                    "GET",
                    url,
                    headers={"Referer": item.url},
                    timeout=min(2.0, req.timeout_s),
                    retries=0,
                )
                if isinstance(reply_payload, list):
                    actual = len(reply_payload)
                    item.metrics.replies = max(actual, item.metrics.replies)
                    item.metrics_raw["replies_enriched"] = actual
                else:
                    warnings.append(f"{item.source_id} 回复接口返回非列表")
            except FetchError as exc:
                warnings.append(f"{item.source_id} 回复富化失败: {exc.detail}")

        return make_result(
            self.name, self.kind, items,
            warnings=warnings,
            request_count=requests,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )
