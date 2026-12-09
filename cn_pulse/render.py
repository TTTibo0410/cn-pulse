"""Markdown 报告渲染。只依赖 models/timewin，不 import 任何 adapter。"""

from __future__ import annotations

from .models import Cluster, Item, Report
from .timewin import format_local

SOURCE_LABEL = {
    "juejin": "掘金",
    "v2ex": "V2EX",
    "bilibili": "B站",
    "github": "GitHub",
    "36kr": "36氪",
    "infoq": "InfoQ",
    "sspai": "少数派",
    "jiqizhixin": "机器之心",
}


def source_label(source: str) -> str:
    return SOURCE_LABEL.get(source, source)


def _metrics_text(item: Item) -> str:
    if item.source_kind == "editorial":
        return "编辑信号（无互动数）"
    m = item.metrics
    if item.source == "juejin":
        return f"赞 {m.likes} / 评 {m.comments} / 藏 {m.saves} / 阅 {m.views}"
    if item.source == "v2ex":
        return f"回复 {m.replies}"
    if item.source == "bilibili":
        return f"播放 {m.views} / 赞 {m.likes} / 评 {m.comments} / 藏 {m.saves} / 弹幕 {m.danmaku}"
    if item.source == "github":
        return f"star {m.stars} / reactions {m.reactions} / comments {m.comments}"
    parts = [f"{key} {value}" for key, value in m.as_dict().items() if value]
    return " / ".join(parts) if parts else "无互动数"


def _item_line(item: Item) -> str:
    url = item.url or ""
    link = f"[打开](<{url}>)" if url else "（无链接）"
    author = f" · {item.author}" if item.author else ""
    return f"  - **{source_label(item.source)}**：{_metrics_text(item)}{author} · {link}"


def _cluster_block(cluster: Cluster, index: int, seen: bool = False) -> list[str]:
    marker = "已见" if seen else "新增"
    sources = "、".join(source_label(source) for source in cluster.sources)
    lines = [
        f"### {index}. {cluster.primary_title}",
        "",
        f"- 标记：{marker} · 来自 {len(cluster.sources)} 个源（{sources}）",
        f"- 簇分：{cluster.cluster_score:.2f}（最高 raw {cluster.raw_score_max:.2f}；互动分合计 {cluster.engagement_score_sum:.2f}）",
        f"- 最新：{format_local(cluster.latest_at)}",
        "- 来源：",
    ]
    for item in cluster.items:
        lines.append(_item_line(item))
        if item.summary:
            lines.append(f"    - 摘要：{item.summary[:220]}")
    lines.append("")
    return lines


def render_report(report: Report, *, include_seen: bool = False) -> str:
    lines = [
        f"# cn-pulse · {report.query}",
        "",
        f"> 生成：{format_local(report.generated_at)}",
        f"> 窗口：{format_local(report.window_start)} → {format_local(report.window_end)}",
        f"> 配置摘要：{report.config_hash}",
        f"> 本轮新增：{len(report.new_clusters)} 条；历史已见：{len(report.seen_clusters)} 条",
        "> 排序：`cluster_score` 降序 → `latest_at` 降序 → `canonical_url` 升序；原始互动数只作证据，不跨源直接相加。",
        "",
        "## 本轮新增",
        "",
    ]
    if not report.new_clusters:
        lines.append("本轮新增 0 条；下面的结果全部标记为「已见」。")
    else:
        lines.append(f"{len(report.new_clusters)} 条；新条目在下面「结果」中标记为「新增」。")
    lines.extend(["", "## 结果", ""])
    if not report.clusters:
        lines.append("本轮没有匹配条目。")
        lines.append("")
    else:
        for index, cluster in enumerate(report.clusters, 1):
            lines.extend(_cluster_block(cluster, index, seen=not cluster.is_new))

    lines.extend(["## 历史已见", ""])
    if not report.seen_clusters:
        lines.append("无。")
        lines.append("")
    elif include_seen:
        for cluster in report.seen_clusters:
            lines.append(f"- {cluster.primary_title} · {cluster.representative_url}")
        lines.append("")
    else:
        lines.append(f"{len(report.seen_clusters)} 条；已在上面的「结果」中标记为「已见」。")
        lines.append("")

    lines.extend([
        "## 源状态",
        "",
        "| 源 | 类型 | 状态 | 条数 | 请求 | 耗时 | 错误/备注 |",
        "|---|---|---|---:|---:|---:|---|",
    ])
    for result in report.results:
        note = result.error or "；".join(result.warnings)
        note = note.replace("|", "\\|")
        lines.append(
            f"| {source_label(result.source)} | {result.kind} | `{result.status}` | {len(result.items)} | "
            f"{result.request_count} | {result.elapsed_ms}ms | {note} |"
        )
    lines.extend([
        "",
        "## 方法",
        "",
        "- 单条：`raw_score = 100 × Σ(weight × min(1, ln(1+x)/ln(1+cap)))`，再乘 30 天 recency（0.5–1.0）。",
        "- 簇分：`min(110, max(item.score) + min(10, 3 × (distinct_sources - 1)))`；RSS 的 score 为 0，只作编辑信号。",
        "- 合并：URL 规范化强合并；标题 CJK 二元组/英文词 Jaccard ≥ 0.70 且 10 天内，或同标题 14 天内，union-find 聚类。",
        "- 降级：`ok / empty / timeout / rate-limited / skipped / error`；`empty` 只表示请求成功但窗口内 0 条。",
        "",
    ])
    return "\n".join(lines)
