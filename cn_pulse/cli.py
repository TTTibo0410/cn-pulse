"""cn-pulse CLI：doctor / topic。

discover 本轮不实现；模块位置留在 discover.py。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from .adapters import available_names, build_adapters
from .adapters.base import failure_result
from .config import Config, ConfigError, load_config
from .discover import run_discover
from .doctor import run_doctor
from .merge import merge_items
from .models import FetchRequest, Item, Report, SourceResult
from .render import render_report
from .score import score_items
from .state import StateStore
from .timewin import Window, format_day


def slugify(query: str) -> str:
    ascii_slug = re.sub(r"[^a-zA-Z0-9]+", "-", query).strip("-").lower()
    if ascii_slug:
        return ascii_slug[:40]
    return "topic-" + hashlib.sha1(query.encode("utf-8")).hexdigest()[:8]


def _common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", default=None, help="TOML 配置路径")
    parser.add_argument("--json", action="store_true", help="stdout 输出 JSON")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(prog="cn-pulse", description="国内技术社区近 30 天数据管线")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", parents=[common], help="逐源静态状态，不联网")

    discover = sub.add_parser("discover", parents=[common], help="不给话题，输出近期热度话题")
    discover.add_argument("--days", type=int, default=None)
    discover.add_argument("--min-topics", type=int, default=5)
    discover.add_argument("--max-topics", type=int, default=10)
    discover.add_argument("--out", default=None, help="可选：写 markdown 文件")
    discover.add_argument("--timeout", type=float, default=None)

    topic = sub.add_parser("topic", parents=[common], help="按话题跨源检索并写报告")
    topic.add_argument("query", help="话题词，例如 Agent")
    topic.add_argument("--days", type=int, default=None)
    topic.add_argument("--limit", type=int, default=30, help="每源最多保留条数")
    topic.add_argument("--sources", default="", help="逗号分隔，例如 juejin,v2ex,36kr")
    topic.add_argument("--out", default=None, help="报告目录或 .md 文件")
    topic.add_argument("--state-dir", default=None)
    topic.add_argument("--no-state", action="store_true")
    topic.add_argument("--include-seen", action="store_true")
    topic.add_argument("--depth", choices=["quick", "default", "deep"], default="default")
    topic.add_argument("--no-merge", action="store_true")
    topic.add_argument("--strict", action="store_true")
    topic.add_argument("--timeout", type=float, default=None)
    return parser


def _selected_sources(config: Config, raw: str) -> list[str] | None:
    if not raw.strip():
        return None
    selected = [part.strip() for part in raw.split(",") if part.strip()]
    known = set(available_names(config))
    unknown = [name for name in selected if name not in known]
    if unknown:
        raise ConfigError("未知或未启用源: " + ", ".join(unknown))
    return selected


def _run_adapters(adapters, request: FetchRequest) -> list[SourceResult]:
    if not adapters:
        return []
    results: list[SourceResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(adapters))) as pool:
        futures = {pool.submit(adapter.fetch, request): adapter for adapter in adapters}
        for future in concurrent.futures.as_completed(futures):
            adapter = futures[future]
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001 - 单源失败不能拖垮整轮
                results.append(failure_result(adapter.name, adapter.kind, exc))
    results.sort(key=lambda result: result.source)
    return results


def _report_target(config: Config, query: str, out: str | None, now: datetime) -> Path:
    filename = f"{format_day(now)}-{slugify(query)}.md"
    if out:
        path = Path(out)
        if path.suffix.lower() == ".md":
            return path
        return path / filename
    return config.report_dir() / filename


def run_topic(
    query: str,
    config: Config,
    *,
    out: str | None = None,
    sources: str = "",
    days: int | None = None,
    limit: int = 30,
    depth: str = "default",
    timeout: float | None = None,
    strict: bool = False,
    no_state: bool = False,
    state_dir: str | None = None,
    include_seen: bool = False,
    no_merge: bool = False,
    quiet: bool = False,
) -> tuple[int, Report | None]:
    query = " ".join(str(query or "").split())
    if not query:
        raise ConfigError("topic 不能为空")
    selected = _selected_sources(config, sources)
    adapters = build_adapters(config, selected)
    if not adapters:
        print("可用源不足：没有启用任何适配器", file=sys.stderr)
        return 4, None

    window = Window.last_days(days or config.days())
    timeout_s = float(timeout if timeout is not None else config.timeout_s())
    request = FetchRequest(
        mode="topic",
        query=query,
        window_start=window.start,
        window_end=window.end,
        limit=max(1, int(limit)),
        timeout_s=timeout_s,
        depth=depth,
    )
    results = _run_adapters(adapters, request)
    items: list[Item] = []
    for result in results:
        if result.items:
            items.extend(result.items)
    score_items(items, window.end)
    clusters = merge_items(items, no_merge=no_merge)

    state_path = Path(state_dir) if state_dir else config.state_dir() / "seen.json"
    store = StateStore(state_path, enabled=not no_state)
    diff = store.diff(query, clusters)
    if store.warnings and not quiet:
        for warning in store.warnings:
            print(f"[state] {warning}", file=sys.stderr)

    now = datetime.now(timezone.utc)
    report = Report(
        query=query,
        window_start=window.start,
        window_end=window.end,
        generated_at=now,
        clusters=clusters,
        results=results,
        new_clusters=diff.new_clusters,
        seen_clusters=diff.seen_clusters,
        config_hash=config.config_hash(),
    )
    target = _report_target(config, query, out, now).resolve()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_report(report, include_seen=include_seen), encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"写报告失败: {exc}", file=sys.stderr)
        return 5, None
    report.report_path = str(target)
    try:
        store.commit(query, diff.new_urls)
    except OSError as exc:
        print(f"[state] 写入失败（报告已生成）: {exc}", file=sys.stderr)

    unavailable = [r for r in results if r.status in {"timeout", "rate-limited", "error", "skipped"}]
    exit_code = 0
    if len(unavailable) >= 3:
        print("可用源不足：本轮有 3 个及以上源不可用", file=sys.stderr)
        exit_code = 4
    elif strict and any(result.status != "ok" for result in results):
        print("--strict：存在非 ok 源", file=sys.stderr)
        exit_code = 4
    return exit_code, report


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"配置错误: {exc}", file=sys.stderr)
        return 2

    if args.command == "doctor":
        return run_doctor(config, as_json=args.json)

    if args.command == "discover":
        try:
            code, _topics, _results, output = run_discover(
                config,
                days=args.days,
                timeout=args.timeout,
                min_topics=max(1, args.min_topics),
                max_topics=max(1, args.max_topics),
                out=args.out,
                as_json=args.json,
            )
        except ConfigError as exc:
            print(f"参数错误: {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001
            print(f"未预期错误: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(output, end="")
        if code == 4:
            print("discover 无可用源", file=sys.stderr)
        elif code == 3:
            print("discover 话题不足 5 条", file=sys.stderr)
        return code

    if args.command == "topic":
        try:
            code, report = run_topic(
                args.query,
                config,
                out=args.out,
                sources=args.sources,
                days=args.days,
                limit=args.limit,
                depth=args.depth,
                timeout=args.timeout,
                strict=args.strict,
                no_state=args.no_state,
                state_dir=args.state_dir,
                include_seen=args.include_seen,
                no_merge=args.no_merge,
                quiet=args.quiet,
            )
        except ConfigError as exc:
            print(f"参数错误: {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001
            print(f"未预期错误: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if report is None:
            return code
        if args.json:
            print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
        else:
            print(report.report_path)
        return code

    return 2
