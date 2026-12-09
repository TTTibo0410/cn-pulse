"""适配器公共接口与字段清洗工具。"""

from __future__ import annotations

import hashlib
import html
import re
from typing import Protocol

from ..http import FetchError
from ..models import FetchRequest, Item, SourceResult

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")


def to_int(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def strip_html(value: object) -> str:
    text = html.unescape(str(value or ""))
    text = TAG_RE.sub(" ", text)
    return SPACE_RE.sub(" ", text).strip()


def truncate(text: str, limit: int = 500) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def stable_id(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]


class SourceAdapter(Protocol):
    name: str
    kind: str

    def fetch(self, req: FetchRequest) -> SourceResult: ...


def make_result(
    source: str,
    kind: str,
    items: list[Item],
    *,
    warnings: list[str] | None = None,
    request_count: int = 0,
    elapsed_ms: int = 0,
    partial: bool = False,
) -> SourceResult:
    warnings = warnings or []
    if items:
        return SourceResult(
            source=source,
            kind=kind,  # type: ignore[arg-type]
            status="ok",
            items=items,
            warnings=warnings,
            request_count=request_count,
            elapsed_ms=elapsed_ms,
            partial=partial,
        )
    return SourceResult(
        source=source,
        kind=kind,  # type: ignore[arg-type]
        status="empty",
        items=[],
        warnings=warnings,
        request_count=request_count,
        elapsed_ms=elapsed_ms,
        partial=partial,
    )


def failure_result(
    source: str,
    kind: str,
    exc: BaseException,
    *,
    warnings: list[str] | None = None,
    request_count: int = 0,
    elapsed_ms: int = 0,
    partial: bool = False,
) -> SourceResult:
    if isinstance(exc, FetchError):
        status = exc.kind
        detail = exc.detail
        http_status = exc.status_code
    else:
        status = "error"
        detail = f"{type(exc).__name__}: {exc}"
        http_status = None
    return SourceResult(
        source=source,
        kind=kind,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        items=[],
        warnings=warnings or [],
        error=detail,
        http_status=http_status,
        request_count=request_count,
        elapsed_ms=elapsed_ms,
        partial=partial,
    )
