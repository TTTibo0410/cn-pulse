"""跨源合并：URL 规范化 + 标题 Jaccard + union-find。"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.parse
from datetime import datetime

from .models import Cluster, Item
from .score import cluster_score, cluster_sort_key, metrics_totals

MERGE_TITLE_THRESHOLD = 0.70
TITLE_MERGE_DAYS = 10
SAME_TITLE_DAYS = 14
MAX_ITEMS = 300

TRACKING = {
    "spm", "from", "source", "vd_source", "bbid", "wfr", "timestamp", "unique_k",
}
STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "一个", "怎么", "如何", "教程", "分享",
    "视频", "文章", "项目", "开源", "关于", "什么", "为什么",
    "the", "a", "an", "and", "or", "of", "to", "for", "with", "about", "how",
    "why", "this", "that", "is", "are", "in", "on",
}
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\U00002600-\U000027BF]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
WORD_RE = re.compile(r"[a-z0-9]{2,}")


def normalize_url(url: str) -> str:
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    if scheme in ("http", "https"):
        scheme = "https"
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    if host in ("v2ex.com", "bilibili.com", "github.com", "36kr.com", "infoq.cn", "sspai.com", "jiqizhixin.com"):
        host = host
    port = parts.port
    netloc = host
    if port and not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
        netloc = f"{host}:{port}"

    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    if host == "github.com":
        path = path.lower()

    kept: list[tuple[str, str]] = []
    for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
        lower = key.lower()
        if lower.startswith("utm_") or lower in TRACKING:
            continue
        if host == "bilibili.com" and lower == "p":
            kept.append((key, value))
    query = urllib.parse.urlencode(kept)
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKC", str(title or "")).lower()
    text = URL_RE.sub(" ", text)
    text = EMOJI_RE.sub(" ", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return " ".join(text.split())


def title_tokens(title: str) -> frozenset[str]:
    text = normalize_title(title)
    tokens: set[str] = set()
    for seq in CJK_RE.findall(text):
        if len(seq) >= 2:
            for index in range(len(seq) - 1):
                bigram = seq[index:index + 2]
                if bigram not in STOPWORDS:
                    tokens.add(bigram)
    for word in WORD_RE.findall(text):
        if word not in STOPWORDS:
            tokens.add(word)
    return frozenset(tokens)


def jaccard(left: frozenset[str] | set[str], right: frozenset[str] | set[str]) -> float:
    if not left or not right:
        return 0.0
    inter = len(set(left) & set(right))
    union = len(set(left) | set(right))
    return inter / union if union else 0.0


def title_similarity(left: str, right: str) -> float:
    return jaccard(title_tokens(left), title_tokens(right))


def passes_title_threshold(similarity: float) -> bool:
    return similarity >= MERGE_TITLE_THRESHOLD


def _days_between(left: datetime | None, right: datetime | None) -> float | None:
    if left is None or right is None:
        return None
    return abs((left - right).total_seconds()) / 86400.0


def merge_items(items: list[Item], *, no_merge: bool = False, max_items: int = MAX_ITEMS) -> list[Cluster]:
    for item in items:
        item.canonical_url = normalize_url(item.canonical_url or item.url)
    # 超过上限时先按分数截断，避免 O(n²) 失控。
    ordered = sorted(items, key=lambda item: (-item.score, item.canonical_url))[:max_items]
    n = len(ordered)
    parent = list(range(n))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    token_cache = [title_tokens(item.title) for item in ordered]
    key_cache = [normalize_title(item.title) for item in ordered]
    for i in range(n):
        for j in range(i + 1, n):
            left, right = ordered[i], ordered[j]
            if left.canonical_url and left.canonical_url == right.canonical_url:
                union(i, j)
                continue
            if no_merge:
                continue
            gap = _days_between(left.published_at, right.published_at)
            if gap is None:
                continue
            if key_cache[i] and key_cache[i] == key_cache[j] and gap <= SAME_TITLE_DAYS:
                union(i, j)
                continue
            if gap <= TITLE_MERGE_DAYS and passes_title_threshold(jaccard(token_cache[i], token_cache[j])):
                union(i, j)

    groups: dict[int, list[Item]] = {}
    for index, item in enumerate(ordered):
        groups.setdefault(find(index), []).append(item)

    clusters: list[Cluster] = []
    for group in groups.values():
        group.sort(key=lambda item: (-item.score, item.canonical_url))
        sources = sorted({item.source for item in group})
        latest = max((item.published_at for item in group if item.published_at), default=None)
        representative = group[0]
        cluster_id = hashlib.sha1(min(item.canonical_url for item in group).encode("utf-8")).hexdigest()[:12]
        cluster = Cluster(
            cluster_id=cluster_id,
            primary_title=representative.title,
            representative_url=representative.url,
            sources=sources,
            items=group,
            latest_at=latest,
            cluster_score=cluster_score(group),
            raw_score_max=max(item.raw_score for item in group),
            engagement_score_sum=sum(item.raw_score for item in group),
            metrics_totals=metrics_totals(group),
        )
        for item in group:
            item.cluster_id = cluster_id
        clusters.append(cluster)

    clusters.sort(key=cluster_sort_key)
    return clusters
