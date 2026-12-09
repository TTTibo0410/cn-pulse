"""discover：不给话题，从掘金/V2EX/B站取近期热度。

v0 没有历史快照，所以「在涨」= 近 7 天占比加权；输出必须写明
「近 30 天近期热度，不是同比增速，v0 无历史快照」。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .adapters import build_adapters
from .adapters.bilibili import DEV_TERMS as BILI_DEV_TERMS
from .config import Config, ConfigError
from .merge import merge_items, normalize_title, title_tokens
from .models import FetchRequest, Item, SourceResult
from .score import metrics_totals, score_items
from .timewin import Window

SEEDS = ("AI", "Agent", "大模型", "开源", "前端", "后端")
MOMENTUM_NOTE = "近 30 天近期热度，不是同比增速，v0 无历史快照"
SOURCE_LABEL = {
    "juejin": "掘金",
    "v2ex": "V2EX",
    "bilibili": "B站",
}
GENERIC_TAGS = {
    "科技", "数码", "游戏", "影视", "生活", "娱乐", "资讯", "编程", "开发",
    "计算机", "软件", "互联网", "技术", "programming", "technology", "tech",
    "software", "computer", "news", "计算机技术", "软件应用", "应用软件",
}
TERM_FORMAT = {
    "agent": "Agent", "deepseek": "DeepSeek", "llm": "LLM", "mcp": "MCP",
    "rag": "RAG", "api": "API", "github": "GitHub", "python": "Python",
    "java": "Java", "rust": "Rust", "golang": "Go", "go ": "Go",
    "docker": "Docker", "kubernetes": "Kubernetes", "linux": "Linux",
    "transformer": "Transformer",
}


@dataclass(slots=True)
class Topic:
    name: str
    sources: list[str]
    item_count: int
    score: float
    engagement_score_sum: float
    metrics_totals: dict[str, int]
    representative_url: str
    latest_at: datetime | None
    items: list[Item]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "sources": self.sources,
            "item_count": self.item_count,
            "score": round(self.score, 4),
            "engagement_score_sum": round(self.engagement_score_sum, 4),
            "metrics_totals": self.metrics_totals,
            "representative_url": self.representative_url,
            "latest_at": self.latest_at.isoformat() if self.latest_at else None,
        }


def _aggregate(source: str, kind: str, results: list[SourceResult]) -> SourceResult:
    items: list[Item] = []
    warnings: list[str] = []
    requests = 0
    elapsed = 0
    statuses = []
    for result in results:
        items.extend(result.items)
        warnings.extend(result.warnings)
        requests += result.request_count
        elapsed += result.elapsed_ms
        statuses.append(result.status)
    if any(status == "ok" for status in statuses):
        status = "ok"
    elif any(status == "empty" for status in statuses):
        status = "empty"
    elif any(status == "rate-limited" for status in statuses):
        status = "rate-limited"
    elif any(status == "timeout" for status in statuses):
        status = "timeout"
    else:
        status = "error"
    # 有数据时不要把某个空 seed 的「窗口内 0 条」当成整源结论；
    # 空 seed 的简短标记（seed=xxx: empty）保留。
    if items:
        warnings = [warning for warning in warnings if "窗口内 0 条" not in warning]
    return SourceResult(
        source=source,
        kind=kind,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        items=items,
        warnings=list(dict.fromkeys(warnings)),
        request_count=requests,
        elapsed_ms=elapsed,
        partial=any(status not in {"ok", "empty"} for status in statuses),
    )


def _fetch_seeded(adapter, window: Window, timeout_s: float) -> SourceResult:
    results: list[SourceResult] = []
    for seed in SEEDS:
        request = FetchRequest(
            mode="discover",
            query=seed,
            window_start=window.start,
            window_end=window.end,
            limit=10,
            timeout_s=timeout_s,
            depth="quick",
        )
        try:
            result = adapter.fetch(request)
            for item in result.items:
                item.extra["seed"] = seed
            if result.items:
                result.warnings = [f"seed={seed}: {warning}" for warning in result.warnings]
            else:
                # 空 seed 只留一行短标记，不把“窗口内 0 条”拼到有数据的源备注里。
                marker = f"seed={seed}: empty"
                if result.status not in {"empty", "ok"}:
                    marker += f" ({result.status})"
                result.warnings = [marker]
            results.append(result)
        except Exception as exc:  # noqa: BLE001
            from .adapters.base import failure_result
            failed = failure_result(adapter.name, adapter.kind, exc)
            failed.warnings = [f"seed={seed}: error"]
            results.append(failed)
    return _aggregate(adapter.name, adapter.kind, results)


def _recent_ratio(items: list[Item], window_end: datetime) -> float:
    if not items:
        return 0.0
    cutoff = window_end - timedelta(days=7)
    recent = sum(1 for item in items if item.published_at and item.published_at >= cutoff)
    return recent / len(items)


def _tag_candidates(cluster) -> list[str]:
    candidates: list[str] = []
    for item in cluster.items:
        extra = item.extra or {}
        for tag in extra.get("tags") or []:
            if isinstance(tag, str) and tag.strip():
                candidates.append(tag.strip())
        for key in ("node", "tname"):
            value = extra.get(key)
            if isinstance(value, str) and value.strip():
                candidates.append(value.strip())
    return [
        tag for tag in candidates
        if tag.lower() not in GENERIC_TAGS and not tag.isdigit()
    ]


def _ngram_topic(cluster) -> str:
    counts: dict[str, int] = {}
    for item in cluster.items:
        title = normalize_title(item.title)
        # 2/3/4 字 CJK n-gram + 英文词
        for seq in re.findall(r"[\u4e00-\u9fff]+", title):
            for n in (2, 3, 4):
                for i in range(0, max(0, len(seq) - n + 1)):
                    gram = seq[i:i + n]
                    counts[gram] = counts.get(gram, 0) + 1
        for token in title_tokens(item.title):
            if token.isascii():
                counts[token] = counts.get(token, 0) + 1
    filtered = {
        k: v for k, v in counts.items()
        if k not in GENERIC_TAGS and len(k) >= 2 and not k.isdigit()
    }
    if not filtered:
        fallback = cluster.primary_title[:24].strip()
        return "" if fallback.isdigit() else fallback
    # 先看出现次数，再偏向更长的中文词，最后按字典序稳定。
    return sorted(filtered.items(), key=lambda pair: (-pair[1], -len(pair[0]), pair[0]))[0][0]


def _seed_topic(cluster) -> str:
    counts: dict[str, int] = {}
    for item in cluster.items:
        seed = (item.extra or {}).get("seed")
        if isinstance(seed, str) and seed.strip():
            counts[seed.strip()] = counts.get(seed.strip(), 0) + 1
    if not counts:
        return ""
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[0][0]


def _bili_term_topic(cluster) -> str:
    text = " ".join(
        f"{item.title} {item.extra.get('tname', '')} {' '.join(item.extra.get('tags') or [])}"
        for item in cluster.items if item.source == "bilibili"
    ).lower()
    for term in BILI_DEV_TERMS:
        if term in text:
            return TERM_FORMAT.get(term, term.strip())
    return ""


def _topic_name(cluster) -> str:
    candidates = _tag_candidates(cluster)
    if candidates:
        counts: dict[str, int] = {}
        for tag in candidates:
            counts[tag] = counts.get(tag, 0) + 1
        best = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[0][0]
        if len(best) >= 2:
            return best
    seed = _seed_topic(cluster)
    if seed:
        return seed
    bili_term = _bili_term_topic(cluster)
    if bili_term:
        return bili_term
    return _ngram_topic(cluster)


def _interaction_summary(totals: dict[str, int]) -> str:
    labels = {
        "likes": "赞", "comments": "评", "saves": "藏", "views": "阅/播",
        "replies": "回复", "danmaku": "弹幕", "stars": "star", "reactions": "reactions",
    }
    parts = [f"{labels.get(key, key)} {value}" for key, value in totals.items() if value]
    return " / ".join(parts) if parts else "无互动数"


def build_topics(items: list[Item], window: Window, max_topics: int = 10) -> list[Topic]:
    clusters = merge_items(items)
    rows: list[Topic] = []
    seen_names: set[str] = set()
    for cluster in clusters:
        if not cluster.items:
            continue
        # discover 只收互动源；B站已在适配器过滤非开发内容。
        if not any(item.source in {"juejin", "v2ex", "bilibili"} for item in cluster.items):
            continue
        name = _topic_name(cluster)
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        momentum = 0.8 + 0.4 * _recent_ratio(cluster.items, window.end)
        rows.append(Topic(
            name=name,
            sources=cluster.sources,
            item_count=len(cluster.items),
            score=cluster.cluster_score * momentum,
            engagement_score_sum=cluster.engagement_score_sum,
            metrics_totals=metrics_totals(cluster.items),
            representative_url=cluster.representative_url,
            latest_at=cluster.latest_at,
            items=cluster.items,
        ))
    rows.sort(key=lambda row: (-row.score, row.name))
    return rows[:max_topics]


def render_discover(topics: list[Topic], results: list[SourceResult]) -> str:
    lines = [
        "# cn-pulse · discover",
        "",
        f"> {MOMENTUM_NOTE}",
        "",
        "| # | 话题 | 源 | 条数 | 互动分合计 | 原始互动摘要 | 代表链接 |",
        "|---:|---|---|---:|---:|---|---|",
    ]
    for index, topic in enumerate(topics, 1):
        sources = "、".join(SOURCE_LABEL.get(source, source) for source in topic.sources)
        link = f"[打开](<{topic.representative_url}>)"
        lines.append(
            f"| {index} | {topic.name} | {sources} | {topic.item_count} | "
            f"{topic.engagement_score_sum:.2f} | {_interaction_summary(topic.metrics_totals)} | {link} |"
        )
    lines.extend([
        "",
        "## 源状态",
        "",
        "| 源 | 状态 | 条数 | 备注 |",
        "|---|---|---:|---|",
    ])
    for result in results:
        note = result.error or "；".join(result.warnings)
        note = note.replace("|", "\\|")
        lines.append(f"| {SOURCE_LABEL.get(result.source, result.source)} | `{result.status}` | {len(result.items)} | {note} |")
    return "\n".join(lines) + "\n"


def run_discover(
    config: Config,
    *,
    days: int | None = None,
    timeout: float | None = None,
    min_topics: int = 5,
    max_topics: int = 10,
    out: str | None = None,
    as_json: bool = False,
) -> tuple[int, list[Topic], list[SourceResult], str]:
    names = ["juejin", "v2ex", "bilibili"]
    adapters = build_adapters(config, names)
    if not adapters:
        raise ConfigError("discover 需要掘金/V2EX/B站至少一个可用源")
    window = Window.last_days(days or config.days())
    timeout_s = float(timeout if timeout is not None else config.timeout_s())
    results: list[SourceResult] = []
    for adapter in adapters:
        if adapter.name == "v2ex":
            adapter.enrich_top = 0
        if adapter.name in {"juejin", "v2ex"}:
            results.append(_fetch_seeded(adapter, window, timeout_s))
        else:
            request = FetchRequest(
                mode="discover",
                query="",
                window_start=window.start,
                window_end=window.end,
                limit=50,
                timeout_s=timeout_s,
                depth="default",
            )
            try:
                results.append(adapter.fetch(request))
            except Exception as exc:  # noqa: BLE001
                from .adapters.base import failure_result
                results.append(failure_result(adapter.name, adapter.kind, exc))
    results.sort(key=lambda result: result.source)
    items = [item for result in results for item in result.items]
    score_items(items, window.end)
    topics = build_topics(items, window, max_topics=max(1, max_topics))

    if as_json:
        output = json.dumps({
            "note": MOMENTUM_NOTE,
            "topics": [topic.to_dict() for topic in topics],
            "sources": [result.to_dict() for result in results],
        }, ensure_ascii=False, indent=2) + "\n"
    else:
        output = render_discover(topics, results)

    if out:
        target = Path(out).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(output, encoding="utf-8", newline="\n")
        output = str(target) + "\n"

    available = [result for result in results if result.status in {"ok", "empty"}]
    if not available:
        return 4, topics, results, output
    if len(topics) < min_topics:
        return 3, topics, results, output
    return 0, topics, results, output
