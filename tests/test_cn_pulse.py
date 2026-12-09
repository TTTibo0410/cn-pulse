"""cn-pulse v0 acceptance tests.

Temporary files go to the system temp directory. If the DSH sandbox blocks
system-temp writes, tests fall back to a workspace-level temp dir *outside*
this repository; they never create .test-* dirs in the repository root.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from cn_pulse.adapters.base import failure_result
from cn_pulse.adapters.bilibili import BilibiliAdapter
from cn_pulse.adapters.github import GithubAdapter
from cn_pulse.cli import main, run_topic
from cn_pulse.config import DEFAULT_GENERAL, DEFAULT_SOURCES, Config, FeedConfig
from cn_pulse.discover import MOMENTUM_NOTE, _fetch_seeded, build_topics, render_discover
from cn_pulse.doctor import run_doctor
from cn_pulse.http import RateLimitedFailure
from cn_pulse.merge import (
    MERGE_TITLE_THRESHOLD,
    merge_items,
    normalize_url,
    passes_title_threshold,
    title_similarity,
)
from cn_pulse.models import Engagement, FetchRequest, Item, SourceResult
from cn_pulse.score import cluster_score, cluster_sort_key, norm, score_item, score_items
from cn_pulse.timewin import Window

NOW = datetime.now(timezone.utc)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FALLBACK_TMP = PROJECT_ROOT.parent / "_cn-pulse-test-tmp"


def _temp_dir() -> Path:
    """System temp directory, without tempfile.mkdtemp's sandbox-hostile ACL.

    The DSH sandbox blocks writes inside mkdtemp-created dirs even though the
    dir is under the system temp root; a normal mkdir there is writable.
    Fallback to a workspace-level dir only if the system temp root is unusable.
    """
    try:
        path = Path(tempfile.gettempdir()) / f"cn-pulse-test-{uuid.uuid4().hex}"
        path.mkdir()
        probe = path / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return path
    except OSError:
        FALLBACK_TMP.mkdir(parents=True, exist_ok=True)
        path = FALLBACK_TMP / f"cn-pulse-test-{uuid.uuid4().hex}"
        path.mkdir()
        return path


def _cleanup_temp(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    if path.parent == FALLBACK_TMP:
        try:
            FALLBACK_TMP.rmdir()
        except OSError:
            pass


def _item(
    source: str,
    title: str,
    *,
    url: str,
    replies: int = 0,
    likes: int = 0,
    views: int = 0,
    published: datetime | None = None,
    source_kind: str = "engagement",
) -> Item:
    return Item(
        source=source,
        source_kind=source_kind,  # type: ignore[arg-type]
        source_id=url.rsplit("/", 1)[-1],
        title=title,
        url=url,
        canonical_url=url,
        published_at=published or NOW - timedelta(days=1),
        metrics=Engagement(likes=likes, views=views, replies=replies),
    )


def _rss(title: str, entries: list[tuple[str, str, datetime]]) -> bytes:
    items = []
    for entry_title, link, published in entries:
        items.append(
            "<item>"
            f"<title>{entry_title}</title>"
            f"<link>{link}</link>"
            "<description>fixture summary</description>"
            f"<pubDate>{format_datetime(published, usegmt=True)}</pubDate>"
            f"<guid>{link}</guid>"
            "</item>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        f"<title>{title}</title><link>https://example.com</link>"
        + "".join(items)
        + "</channel></rss>"
    )
    return xml.encode("utf-8")


class FixtureHandler(BaseHTTPRequestHandler):
    server_version = "cn-pulse-fixture"

    def log_message(self, *args):
        return

    def _send(self, body: bytes, content_type: str):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value):
        self._send(json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if self.path.startswith("/juejin/search_api/v1/search"):
            ctime = int(time.time()) - 3600
            self._json({
                "err_no": 0,
                "data": [{
                    "result_model": {
                        "article_id": "juejin-1",
                        "article_info": {
                            "title": "Agent 工程实践：从工具调用到评测",
                            "brief_content": "一篇关于 Agent 工程化的文章",
                            "ctime": ctime,
                            "digg_count": 100,
                            "comment_count": 20,
                            "collect_count": 30,
                            "view_count": 5000,
                        },
                        "author_user_info": {"user_name": "fixture-author"},
                        "tags": [{"tag_name": "Agent"}],
                        "category": {"category_name": "AI"},
                    }
                }],
                "has_more": False,
                "cursor": "0",
            })
            return
        self.send_error(404)

    def do_GET(self):
        if self.path.startswith("/v2ex/search"):
            self._json({
                "hits": [
                    {"_source": {
                        "id": 101,
                        "title": "Agent 讨论：工具调用怎么设计",
                        "content": "V2EX fixture topic",
                        "member": {"username": "v2ex-user"},
                        "created": (NOW - timedelta(days=1)).isoformat(),
                        "node": {"name": "programming"},
                        "replies": 10,
                    }},
                    {"_source": {
                        "id": 102,
                        "title": "Agent 评测集怎么做",
                        "content": "V2EX fixture topic 2",
                        "member": {"username": "v2ex-user-2"},
                        "created": (NOW - timedelta(days=2)).isoformat(),
                        "node": {"name": "programming"},
                        "replies": 5,
                    }},
                ]
            })
            return
        if self.path.startswith("/v2ex/replies"):
            self._json([{"content": "reply"} for _ in range(12)])
            return
        if self.path.startswith("/rss/infoq"):
            self._send(_rss("InfoQ fixture", [
                ("InfoQ Agent 观察", "https://example.com/infoq/agent", NOW - timedelta(hours=1)),
                ("InfoQ 工程实践", "https://example.com/infoq/eng", NOW - timedelta(hours=2)),
            ]), "application/rss+xml; charset=utf-8")
            return
        if self.path.startswith("/rss/sspai"):
            self._send(_rss("少数派 fixture", [
                ("少数派 Agent 工具", "https://example.com/sspai/agent", NOW - timedelta(hours=3)),
            ]), "application/rss+xml; charset=utf-8")
            return
        if self.path.startswith("/rss/36kr"):
            self._send(b"<!DOCTYPE html><html><body>WAF</body></html>", "text/html")
            return
        self.send_error(404)


class CnPulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        self.tmp = _temp_dir()

    def tearDown(self):
        _cleanup_temp(self.tmp)

    def _config(self, *, broken_juejin: bool = False, broken_v2ex: bool = False) -> Config:
        base = f"http://127.0.0.1:{self.port}"
        sources = {name: dict(value) for name, value in DEFAULT_SOURCES.items()}
        sources["juejin"]["base_url"] = "http://127.0.0.1:1" if broken_juejin else base + "/juejin"
        sources["v2ex"]["search_url"] = "http://127.0.0.1:1/v2ex/search" if broken_v2ex else base + "/v2ex/search"
        sources["v2ex"]["replies_url"] = base + "/v2ex/replies"
        sources["bilibili"]["enabled"] = False
        sources["github"]["enabled"] = False
        feeds = [
            FeedConfig("36kr", base + "/rss/36kr"),
            FeedConfig("infoq", base + "/rss/infoq"),
            FeedConfig("sspai", base + "/rss/sspai"),
            FeedConfig("jiqizhixin", "", enabled=False),
        ]
        general = dict(DEFAULT_GENERAL)
        general.update({
            "timeout_s": 1.0,
            "report_dir": str(self.tmp),
            "state_dir": str(self.tmp),
        })
        return Config(general=general, sources=sources, feeds=feeds)

    def _write_config(self) -> Path:
        base = f"http://127.0.0.1:{self.port}"
        path = self.tmp / "config.toml"
        report_dir = str(self.tmp).replace("\\", "/")
        state_dir = str(self.tmp).replace("\\", "/")
        path.write_text(f"""
[general]
days = 30
timeout_s = 2
report_dir = "{report_dir}"
state_dir = "{state_dir}"

[sources.juejin]
enabled = true
base_url = "{base}/juejin"

[sources.v2ex]
enabled = true
search_url = "{base}/v2ex/search"
replies_url = "{base}/v2ex/replies"
enrich_top = 3

[sources.bilibili]
enabled = false

[sources.github]
enabled = false

[sources.rss]
enabled = true

[[sources.rss.feeds]]
name = "36kr"
url = "{base}/rss/36kr"
enabled = true

[[sources.rss.feeds]]
name = "infoq"
url = "{base}/rss/infoq"
enabled = true

[[sources.rss.feeds]]
name = "sspai"
url = "{base}/rss/sspai"
enabled = true

[[sources.rss.feeds]]
name = "jiqizhixin"
url = ""
enabled = false
""".strip() + "\n", encoding="utf-8")
        return path

    def _run(self, query: str, config: Config, **kwargs):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code, report = run_topic(query, config, **kwargs)
        return code, report, out.getvalue(), err.getvalue()

    # ---------- PRD #1 ----------
    def test_doctor_does_not_touch_network(self):
        config = self._config()
        out = io.StringIO()
        with patch("cn_pulse.http.request", side_effect=AssertionError("doctor must not network")):
            with contextlib.redirect_stdout(out):
                code = run_doctor(config, as_json=True)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(len(payload["sources"]), 8)
        self.assertTrue(all(row["status"] in {
            "ok", "empty", "timeout", "rate-limited", "skipped", "error"
        } for row in payload["sources"]))

    # ---------- PRD #3 ----------
    def test_topic_report_has_three_sources_and_engagement(self):
        code, report, _, _ = self._run("Agent", self._config())
        self.assertEqual(code, 0)
        self.assertIsNotNone(report)
        assert report is not None
        self.assertTrue(Path(report.report_path).exists())
        text = Path(report.report_path).read_text(encoding="utf-8")
        sources = {item.source for cluster in report.clusters for item in cluster.items}
        self.assertGreaterEqual(len(sources), 3)
        engagement_items = [
            item for cluster in report.clusters for item in cluster.items
            if item.source_kind == "engagement"
            and (item.metrics.likes + item.metrics.replies + item.metrics.views) > 0
        ]
        self.assertTrue(engagement_items)
        for cluster in report.clusters:
            for item in cluster.items:
                self.assertTrue(item.canonical_url.startswith("http"))
                self.assertIn(f"<{item.url}>", text)
        self.assertIn("## 结果", text)
        self.assertIn("## 源状态", text)

    def test_cli_topic_stdout_is_only_path(self):
        config_path = self._write_config()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main(["topic", "Agent", "--config", str(config_path)])
        self.assertEqual(code, 0)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertTrue(Path(lines[0]).exists())

    # ---------- PRD #4 ----------
    def test_one_broken_source_is_error_not_empty(self):
        code, report, _, _ = self._run("Agent", self._config(broken_juejin=True))
        self.assertEqual(code, 0)
        assert report is not None
        juejin = next(result for result in report.results if result.source == "juejin")
        self.assertIn(juejin.status, {"timeout", "error"})
        self.assertNotEqual(juejin.status, "empty")
        text = Path(report.report_path).read_text(encoding="utf-8")
        self.assertIn(f"| 掘金 | engagement | `{juejin.status}` |", text)

    # ---------- PRD #5 ----------
    def test_second_run_new_is_zero_and_common_order_stable(self):
        config = self._config()
        first_code, first, _, _ = self._run("Agent", config)
        self.assertEqual(first_code, 0)
        assert first is not None
        self.assertGreater(len(first.new_clusters), 0)
        second_code, second, _, _ = self._run("Agent", config)
        self.assertEqual(second_code, 0)
        assert second is not None
        self.assertEqual(len(second.new_clusters), 0)
        self.assertGreaterEqual(len(second.clusters), 3)
        text = Path(second.report_path).read_text(encoding="utf-8")
        self.assertIn("本轮新增：0 条", text)
        first_urls = [item.canonical_url for cluster in first.clusters for item in cluster.items]
        second_urls = [item.canonical_url for cluster in second.clusters for item in cluster.items]
        self.assertEqual(len(second_urls), len(set(second_urls)))
        common_first = [url for url in first_urls if url in set(second_urls)]
        common_second = [url for url in second_urls if url in set(first_urls)]
        self.assertEqual(common_first, common_second)

    # ---------- PRD #6 ----------
    def test_score_order_and_stable_tie(self):
        end = NOW
        recent = _item("v2ex", "recent", url="https://v2ex.com/t/1", replies=10, published=NOW - timedelta(days=1))
        older = _item("v2ex", "older", url="https://v2ex.com/t/2", replies=10, published=NOW - timedelta(days=25))
        score_items([recent, older], end)
        self.assertGreater(recent.score, older.score)
        self.assertAlmostEqual(recent.raw_score, 100 * norm(10, 100), places=3)

        a = _item("v2ex", "alpha", url="https://v2ex.com/t/a", replies=5, published=NOW - timedelta(days=1))
        b = _item("v2ex", "beta", url="https://v2ex.com/t/b", replies=5, published=NOW - timedelta(days=1))
        c = _item("v2ex", "gamma", url="https://v2ex.com/t/c", replies=5, published=NOW - timedelta(days=1))
        score_items([a, b, c], end)
        clusters = merge_items([c, a, b])
        ordered = sorted(clusters, key=cluster_sort_key)
        self.assertEqual(
            [cluster.representative_url for cluster in ordered],
            ["https://v2ex.com/t/a", "https://v2ex.com/t/b", "https://v2ex.com/t/c"],
        )

    # ---------- PRD #7 ----------
    def test_merge_threshold_070_and_069(self):
        left_title = "alpha beta gamma delta epsilon zeta eta theta"
        right_title = "alpha beta gamma delta epsilon zeta eta iota kappa"
        self.assertAlmostEqual(title_similarity(left_title, right_title), MERGE_TITLE_THRESHOLD, places=6)
        self.assertTrue(passes_title_threshold(0.70))
        self.assertFalse(passes_title_threshold(0.69))
        left = _item("juejin", left_title, url="https://juejin.cn/post/70", published=NOW - timedelta(days=1))
        right = _item("v2ex", right_title, url="https://v2ex.com/t/70", published=NOW - timedelta(days=2))
        score_items([left, right], NOW)
        merged = merge_items([left, right])
        self.assertEqual(len(merged), 1)
        self.assertEqual(len(merged[0].sources), 2)

        shared = [f"w{i:02d}" for i in range(69)]
        left_069 = " ".join(shared + [f"a{i:02d}" for i in range(15)])
        right_069 = " ".join(shared + [f"b{i:02d}" for i in range(16)])
        self.assertAlmostEqual(title_similarity(left_069, right_069), 0.69, places=6)
        item_left = _item("juejin", left_069, url="https://juejin.cn/post/69", published=NOW - timedelta(days=1))
        item_right = _item("v2ex", right_069, url="https://v2ex.com/t/69", published=NOW - timedelta(days=1))
        score_items([item_left, item_right], NOW)
        separate = merge_items([item_left, item_right])
        self.assertEqual(len(separate), 2)

    def test_url_normalization(self):
        self.assertEqual(normalize_url("https://www.v2ex.com/t/1?from=x#frag"), "https://v2ex.com/t/1")
        self.assertEqual(
            normalize_url("https://www.bilibili.com/video/BV1?p=2&utm_source=x"),
            "https://bilibili.com/video/BV1?p=2",
        )

    # ---------- PRD #8 ----------
    def test_redline_scan(self):
        # PRD #8: production code + config only; tests are excluded because the
        # denylist below is itself a fixture.
        terms = [
            "Cookies", "Login Data", "chrome_cookies", "cookie_extract",
            "from_browser", "browser_cookie", "token" + " =",
        ]
        paths = list(Path("cn_pulse").rglob("*.py")) + [Path("config.example.toml")]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for term in terms:
                self.assertNotIn(term, text, f"{term} found in {path}")

    # ---------- PRD #9 / degradation ----------
    def test_three_unavailable_exit_4_disabled_not_counted(self):
        code, report, _, _ = self._run("Agent", self._config(broken_juejin=True, broken_v2ex=True))
        self.assertEqual(code, 4)
        assert report is not None
        self.assertEqual(len(report.results), 5)  # B站/GitHub disabled, not in result set
        unavailable = [r for r in report.results if r.status in {"timeout", "rate-limited", "error"}]
        self.assertGreaterEqual(len(unavailable), 3)
        self.assertTrue(Path(report.report_path).exists())

    def test_strict_exit_4_on_any_non_ok(self):
        code, report, _, _ = self._run("Agent", self._config(), strict=True)
        self.assertEqual(code, 4)
        assert report is not None
        self.assertTrue(any(result.status != "ok" for result in report.results))
        self.assertTrue(Path(report.report_path).exists())

    def test_empty_is_not_used_for_failure(self):
        result = failure_result("juejin", "engagement", RuntimeError("boom"))
        self.assertEqual(result.status, "error")
        self.assertNotEqual(result.status, "empty")

    def test_cluster_score_bonus_and_cap(self):
        left = _item("juejin", "same thing", url="https://juejin.cn/post/s", likes=100, views=5000)
        right = _item("v2ex", "same thing", url="https://v2ex.com/t/s", replies=10)
        score_items([left, right], NOW)
        self.assertAlmostEqual(cluster_score([left, right]), min(110, max(left.score, right.score) + 3))
        many = [left, right, _item("bilibili", "same thing", url="https://bilibili.com/video/x", likes=1)]
        for item in many:
            score_item(item, NOW)
        self.assertLessEqual(cluster_score(many), 110)

    # ---------- B站 regressions ----------
    def test_bilibili_soft_reject_no_bvid_and_filters(self):
        self.assertTrue(BilibiliAdapter._is_soft_reject({"data": {"v_voucher": "x"}}))
        self.assertFalse(BilibiliAdapter._is_soft_reject({"data": {"result": []}}))
        adapter = BilibiliAdapter({"order": "pubdate"})
        self.assertEqual(adapter.order, "totalrank")
        self.assertIsNone(adapter._map_search_item({"title": "课程/广告"}))
        self.assertFalse(BilibiliAdapter._is_tech_topic("2025全球最全电脑故障解决指南", "数码", []))
        self.assertFalse(BilibiliAdapter._is_tech_topic("蒙德：高清重置", "游戏", []))
        self.assertFalse(BilibiliAdapter._is_tech_topic("中国游戏", "游戏", []))
        self.assertTrue(BilibiliAdapter._is_tech_topic("Agent 开发实战：工具调用", "科技", []))

    def test_bilibili_desc_blocks_game_bv1sczp(self):
        self.assertFalse(BilibiliAdapter._is_tech_topic(
            "【开发者日志】全新卡面来袭…",
            "计算机技术",
            [],
            "拳头游戏《符文战场：英雄联盟对战卡牌》全新卡面…",
        ))

    def test_bilibili_desc_blocks_hardware_bv1w5f(self):
        self.assertFalse(BilibiliAdapter._is_tech_topic(
            "苏妈杀疯，AMD笔记本跑爆236B大模型！",
            "科技",
            [],
            "AMD 笔记本实测，跑 236B 大模型；性能、续航、散热对比…",
        ))
        self.assertTrue(BilibiliAdapter._is_tech_topic(
            "手机写代码：Termux 里部署 Codex", "科技", [], "在手机上写代码、跑 agent 的教程"
        ))

    def test_github_rate_limited(self):
        adapter = GithubAdapter({"base_url": "https://api.github.com", "per_page": 5})
        req = FetchRequest(
            mode="topic",
            query="Agent",
            window_start=NOW - timedelta(days=30),
            window_end=NOW,
            limit=5,
            timeout_s=1,
        )
        with patch(
            "cn_pulse.adapters.github.request_json",
            side_effect=RateLimitedFailure("mock 403", status_code=403),
        ):
            result = adapter.fetch(req)
        self.assertEqual(result.status, "rate-limited")
        self.assertNotEqual(result.status, "empty")

    # ---------- discover ----------
    def test_discover_build_topics_and_note(self):
        titles = [
            "Agent 工程实践", "Rust 编程技巧", "大模型 推理优化",
            "前端 性能优化", "后端 架构设计", "开源 工具推荐",
        ]
        items = [
            _item("juejin", title, url=f"https://juejin.cn/post/d{i}", likes=10, views=1000)
            for i, title in enumerate(titles)
        ]
        score_items(items, NOW)
        topics = build_topics(items, Window.last_days(30, now=NOW), max_topics=10)
        self.assertGreaterEqual(len(topics), 5)
        text = render_discover(topics, [])
        self.assertIn(MOMENTUM_NOTE, text)
        self.assertTrue(any(topic.representative_url.startswith("http") for topic in topics))

    def test_discover_seed_empty_warning_is_scoped(self):
        class SeedAdapter:
            name = "juejin"
            kind = "engagement"

            def fetch(self, req):
                if req.query == "Agent":
                    return SourceResult(
                        source="juejin",
                        kind="engagement",
                        status="empty",
                        warnings=["请求成功，2026-11-06 至 2026-12-06 窗口内 0 条"],
                        request_count=1,
                    )
                return SourceResult(
                    source="juejin",
                    kind="engagement",
                    status="ok",
                    items=[_item("juejin", f"{req.query} 技术", url=f"https://juejin.cn/post/{req.query}")],
                    request_count=1,
                )

        result = _fetch_seeded(SeedAdapter(), Window.last_days(30, now=NOW), 1.0)
        self.assertEqual(result.status, "ok")
        self.assertEqual(len(result.items), 5)
        self.assertTrue(any(w.startswith("seed=Agent: empty") for w in result.warnings))
        self.assertFalse(any("窗口内 0 条" in w for w in result.warnings))
        self.assertTrue(all(w.startswith("seed=") for w in result.warnings))


if __name__ == "__main__":
    unittest.main()
