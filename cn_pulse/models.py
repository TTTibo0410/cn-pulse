"""cn-pulse 的统一数据模型。

适配器只负责把源站字段映射成 Item；score / merge / render 都只依赖这里的数据结构。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

SourceKind = Literal["engagement", "editorial"]
SourceStatus = Literal["ok", "empty", "timeout", "rate-limited", "skipped", "error"]

STATUSES: tuple[str, ...] = ("ok", "empty", "timeout", "rate-limited", "skipped", "error")


@dataclass(slots=True)
class Engagement:
    likes: int = 0
    comments: int = 0
    saves: int = 0
    views: int = 0
    replies: int = 0
    stars: int = 0
    reactions: int = 0
    danmaku: int = 0
    forwards: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "likes": self.likes,
            "comments": self.comments,
            "saves": self.saves,
            "views": self.views,
            "replies": self.replies,
            "stars": self.stars,
            "reactions": self.reactions,
            "danmaku": self.danmaku,
            "forwards": self.forwards,
        }


@dataclass(slots=True)
class Item:
    source: str
    source_kind: SourceKind
    source_id: str
    title: str
    url: str
    canonical_url: str
    published_at: datetime | None = None
    author: str = ""
    summary: str = ""
    language: str = "unknown"
    metrics: Engagement = field(default_factory=Engagement)
    metrics_raw: dict[str, Any] = field(default_factory=dict)
    raw_score: float = 0.0
    score: float = 0.0
    score_parts: dict[str, float] = field(default_factory=dict)
    cluster_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "source_kind": self.source_kind,
            "source_id": self.source_id,
            "title": self.title,
            "url": self.url,
            "canonical_url": self.canonical_url,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "author": self.author,
            "summary": self.summary,
            "language": self.language,
            "metrics": self.metrics.as_dict(),
            "metrics_raw": self.metrics_raw,
            "raw_score": round(self.raw_score, 4),
            "score": round(self.score, 4),
            "score_parts": {k: round(v, 4) for k, v in self.score_parts.items()},
            "cluster_id": self.cluster_id,
            "extra": self.extra,
        }


@dataclass(slots=True)
class FetchRequest:
    mode: str
    query: str
    window_start: datetime
    window_end: datetime
    limit: int = 30
    timeout_s: float = 20.0
    depth: str = "default"


@dataclass(slots=True)
class SourceResult:
    source: str
    kind: SourceKind
    status: SourceStatus
    items: list[Item] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    http_status: int | None = None
    request_count: int = 0
    elapsed_ms: int = 0
    partial: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "kind": self.kind,
            "status": self.status,
            "count": len(self.items),
            "warnings": self.warnings,
            "error": self.error,
            "http_status": self.http_status,
            "request_count": self.request_count,
            "elapsed_ms": self.elapsed_ms,
            "partial": self.partial,
        }


@dataclass(slots=True)
class Cluster:
    cluster_id: str
    primary_title: str
    representative_url: str
    sources: list[str]
    items: list[Item]
    latest_at: datetime | None
    cluster_score: float
    raw_score_max: float
    engagement_score_sum: float
    metrics_totals: dict[str, int] = field(default_factory=dict)
    is_new: bool = True

    @property
    def source_count(self) -> int:
        return len(self.sources)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "primary_title": self.primary_title,
            "representative_url": self.representative_url,
            "sources": self.sources,
            "source_count": self.source_count,
            "item_count": len(self.items),
            "latest_at": self.latest_at.isoformat() if self.latest_at else None,
            "cluster_score": round(self.cluster_score, 4),
            "raw_score_max": round(self.raw_score_max, 4),
            "engagement_score_sum": round(self.engagement_score_sum, 4),
            "metrics_totals": self.metrics_totals,
            "is_new": self.is_new,
            "items": [item.to_dict() for item in self.items],
        }


@dataclass(slots=True)
class Report:
    query: str
    window_start: datetime
    window_end: datetime
    generated_at: datetime
    clusters: list[Cluster]
    results: list[SourceResult]
    new_clusters: list[Cluster]
    seen_clusters: list[Cluster]
    config_hash: str
    report_path: str = ""

    def summary(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "generated_at": self.generated_at.isoformat(),
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
            "report_path": self.report_path,
            "new": len(self.new_clusters),
            "seen": len(self.seen_clusters),
            "clusters": len(self.clusters),
            "sources_ok": sorted({r.source for r in self.results if r.status == "ok"}),
            "sources": [r.to_dict() for r in self.results],
        }
