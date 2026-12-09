"""打分：log1p + 每源固定 cap + recency + 跨源簇分。"""

from __future__ import annotations

import math
from datetime import datetime

from .models import Cluster, Engagement, Item
from .timewin import age_days

# (metric 字段, 权重, cap)
SOURCE_METRICS: dict[str, tuple[tuple[str, float, float], ...]] = {
    "juejin": (
        ("likes", 0.40, 500),
        ("comments", 0.25, 100),
        ("saves", 0.15, 300),
        ("views", 0.20, 50_000),
    ),
    "v2ex": (
        ("replies", 1.00, 100),
    ),
    "bilibili": (
        ("likes", 0.30, 50_000),
        ("comments", 0.20, 5_000),
        ("saves", 0.15, 20_000),
        ("views", 0.25, 1_000_000),
        ("danmaku", 0.10, 10_000),
    ),
    "github": (
        ("stars", 0.50, 10_000),
        ("reactions", 0.25, 500),
        ("comments", 0.25, 200),
    ),
}


def norm(value: float, cap: float) -> float:
    if cap <= 0:
        return 0.0
    safe = max(0.0, float(value or 0))
    return min(1.0, math.log1p(safe) / math.log1p(cap))


def raw_score(item: Item) -> float:
    if item.source_kind == "editorial":
        return 0.0
    spec = SOURCE_METRICS.get(item.source)
    if not spec:
        return 0.0
    metrics: Engagement = item.metrics
    total = 0.0
    for field, weight, cap in spec:
        total += weight * norm(getattr(metrics, field, 0), cap)
    return round(100.0 * total, 4)


def recency_factor(published_at: datetime | None, window_end: datetime) -> float:
    if published_at is None:
        return 0.5
    age = age_days(published_at, window_end)
    return 0.5 + 0.5 * max(0.0, 1.0 - age / 30.0)


def score_item(item: Item, window_end: datetime) -> Item:
    item.raw_score = raw_score(item)
    recency = recency_factor(item.published_at, window_end)
    item.score = round(item.raw_score * recency, 4)
    item.score_parts = {
        "raw": item.raw_score,
        "recency": recency,
        "final": item.score,
    }
    return item


def score_items(items: list[Item], window_end: datetime) -> list[Item]:
    for item in items:
        score_item(item, window_end)
    return items


def cluster_score(items: list[Item]) -> float:
    if not items:
        return 0.0
    sources = {item.source for item in items}
    bonus = min(10.0, 3.0 * max(0, len(sources) - 1))
    return min(110.0, round(max(item.score for item in items) + bonus, 4))


def metrics_totals(items: list[Item]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in items:
        for key, value in item.metrics.as_dict().items():
            if value:
                totals[key] = totals.get(key, 0) + int(value)
    return totals


def cluster_sort_key(cluster: Cluster) -> tuple:
    # 降序：cluster_score, latest_at；升序：canonical_url（同分稳定）。
    latest = cluster.latest_at.timestamp() if cluster.latest_at else 0.0
    return (-cluster.cluster_score, -latest, cluster.representative_url)


def is_engagement_source(source: str) -> bool:
    return source in SOURCE_METRICS
