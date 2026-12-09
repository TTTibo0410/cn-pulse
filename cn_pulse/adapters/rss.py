"""RSS 适配器：36氪 / InfoQ / 少数派 / 机器之心（默认 disabled）。

只做编辑信号：metrics 全 0，score 0，不参与热度排序。
"""

from __future__ import annotations

import time
import urllib.parse
import xml.etree.ElementTree as ET

from ..http import FetchError, SourceFailure, request
from ..models import Engagement, FetchRequest, Item, SourceResult
from ..timewin import parse_datetime
from .base import failure_result, make_result, stable_id, strip_html, truncate

ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"


class RssAdapter:
    kind = "editorial"

    def __init__(self, name: str, url: str):
        self.name = name
        self.url = url

    def fetch(self, req: FetchRequest) -> SourceResult:
        started = time.monotonic()
        requests = 1
        try:
            response = request(
                "GET",
                self.url,
                headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
                timeout=min(8.0, req.timeout_s),
                retries=1,
                max_bytes=2 * 1024 * 1024,
            )
            head = response.text.lstrip()[:200].lower()
            if head.startswith("<!doctype html") or head.startswith("<html"):
                raise SourceFailure(
                    "返回 HTML 而非 RSS（可能被 WAF/登录页拦截）",
                    status_code=response.status,
                    url=self.url,
                )
            upper = response.text[:4096].upper()
            if "<!ENTITY" in upper:
                raise SourceFailure("RSS 含 ENTITY，按安全策略拒绝", status_code=response.status, url=self.url)
            root = ET.fromstring(response.content)
        except FetchError as exc:
            return failure_result(
                self.name, self.kind, exc,
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        except ET.ParseError as exc:
            return failure_result(
                self.name, self.kind,
                SourceFailure(f"RSS XML 解析失败: {exc}", url=self.url),
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return failure_result(
                self.name, self.kind,
                SourceFailure(f"RSS 读取失败: {type(exc).__name__}: {exc}", url=self.url),
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )

        raw_entries: list[dict[str, object]] = []
        channel = root.find("channel")
        if channel is not None:
            for entry in channel.findall("item"):
                raw_entries.append({
                    "title": _text(entry, "title"),
                    "link": _text(entry, "link"),
                    "summary": _text(entry, "description"),
                    "published": _text(entry, "pubDate"),
                    "author": _text(entry, DC + "creator") or _text(entry, "author"),
                    "guid": _text(entry, "guid"),
                })
        else:
            for entry in root.findall(ATOM + "entry"):
                link = ""
                for node in entry.findall(ATOM + "link"):
                    if node.get("rel") in (None, "alternate") and node.get("href"):
                        link = node.get("href") or ""
                        break
                raw_entries.append({
                    "title": _text(entry, ATOM + "title"),
                    "link": link,
                    "summary": _text(entry, ATOM + "summary") or _text(entry, ATOM + "content"),
                    "published": _text(entry, ATOM + "published") or _text(entry, ATOM + "updated"),
                    "author": _text(entry, ATOM + "author/" + ATOM + "name"),
                    "guid": _text(entry, ATOM + "id"),
                })

        items: list[Item] = []
        for entry in raw_entries:
            title = strip_html(entry["title"])
            link = str(entry["link"] or "").strip()
            if not title or not link:
                continue
            url = urllib.parse.urljoin(self.url, link)
            published = parse_datetime(entry["published"])
            if published is not None and not req.window_start <= published <= req.window_end:
                continue
            summary = truncate(strip_html(entry["summary"]), 500)
            items.append(Item(
                source=self.name,
                source_kind=self.kind,
                source_id=str(entry["guid"] or stable_id(url)),
                title=title,
                url=url,
                canonical_url=url,
                published_at=published,
                author=str(entry["author"] or ""),
                summary=summary,
                language="zh",
                metrics=Engagement(),
                metrics_raw={},
                extra={"feed": self.name},
            ))

        if not items:
            return make_result(
                self.name, self.kind, [],
                warnings=[f"请求成功，{req.window_start.date()} 至 {req.window_end.date()} 窗口内 0 条"],
                request_count=requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        items = items[: req.limit]
        return make_result(
            self.name, self.kind, items,
            request_count=requests,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )


def _text(entry: ET.Element, path: str) -> str:
    node = entry.find(path)
    if node is None:
        return ""
    return "".join(node.itertext()).strip()
