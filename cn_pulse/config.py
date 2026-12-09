"""配置加载与默认值。

配置文件可选；默认值就能跑掘金 + V2EX + 3 个 RSS。
GitHub token 只允许环境变量名，配置里出现 token 值直接报错。
"""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ConfigError(Exception):
    pass


DEFAULT_GENERAL: dict[str, Any] = {
    "days": 30,
    "timeout_s": 60.0,
    "report_dir": "reports",
    "state_dir": "state",
    "display_tz": "+08:00",
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}

DEFAULT_SOURCES: dict[str, dict[str, Any]] = {
    "juejin": {
        "enabled": True,
        "kind": "engagement",
        "base_url": "https://api.juejin.cn",
        "pages": 3,
    },
    "v2ex": {
        "enabled": True,
        "kind": "engagement",
        "search_url": "https://www.sov2ex.com/api/search",
        "replies_url": "https://www.v2ex.com/api/replies/show.json",
        "enrich_top": 3,
    },
    "bilibili": {
        "enabled": True,
        "kind": "engagement",
        "base_url": "https://api.bilibili.com",
        "search_pages": 2,
        "order": "totalrank",
        "ranking_rid": 188,
        "ranking_type": "all",
        "wbi_timeout_s": 5,
    },
    "github": {
        "enabled": True,
        "kind": "engagement",
        "base_url": "https://api.github.com",
        "per_page": 20,
        "token_env": "CN_PULSE_GITHUB_TOKEN",
    },
}

DEFAULT_FEEDS: list[dict[str, Any]] = [
    # 36氪 4 个 feed 从本机都返回 HTML（WAF/登录页）；默认 disabled，别伪装成 ok/empty。
    {"name": "36kr", "url": "https://36kr.com/feed-article", "enabled": False},
    {"name": "infoq", "url": "https://www.infoq.cn/feed", "enabled": True},
    {"name": "sspai", "url": "https://sspai.com/feed", "enabled": True},
    {
        "name": "jiqizhixin",
        "url": "",
        "enabled": False,
    },
]


@dataclass(slots=True)
class FeedConfig:
    name: str
    url: str
    enabled: bool = True
    kind: str = "editorial"


@dataclass(slots=True)
class Config:
    general: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_GENERAL))
    sources: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_SOURCES.items()}
    )
    feeds: list[FeedConfig] = field(
        default_factory=lambda: [FeedConfig(**feed) for feed in DEFAULT_FEEDS]
    )
    path: Path | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    # ---------- source access ----------
    def source(self, name: str) -> dict[str, Any]:
        return self.sources.get(name, {})

    def enabled(self, name: str) -> bool:
        return bool(self.source(name).get("enabled", False))

    def feed(self, name: str) -> FeedConfig | None:
        return next((feed for feed in self.feeds if feed.name == name), None)

    def enabled_feeds(self) -> list[FeedConfig]:
        return [feed for feed in self.feeds if feed.enabled and feed.url]

    def report_dir(self) -> Path:
        return Path(str(self.general.get("report_dir", "reports")))

    def state_dir(self) -> Path:
        return Path(str(self.general.get("state_dir", "state")))

    def timeout_s(self) -> float:
        return float(self.general.get("timeout_s", 60.0))

    def days(self) -> int:
        return int(self.general.get("days", 30))

    def config_hash(self) -> str:
        payload = {
            "general": self.general,
            "sources": self.sources,
            "feeds": [{"name": f.name, "url": f.url, "enabled": f.enabled} for f in self.feeds],
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

    def doctor_entries(self) -> list[dict[str, Any]]:
        """静态可用性；不联网。status 用运行六态里的子集，availability 用静态四态。"""
        entries: list[dict[str, Any]] = []

        def add(name: str, kind: str, status: str, availability: str, needs: str, note: str = ""):
            entries.append({
                "name": name,
                "kind": kind,
                "status": status,
                "availability": availability,
                "needs": needs,
                "note": note,
            })

        for name in ("juejin", "v2ex"):
            source = self.source(name)
            if not source.get("enabled", False):
                add(name, source.get("kind", "engagement"), "skipped", "disabled", "enable it in config")
            elif name == "juejin" and not source.get("base_url"):
                add(name, "engagement", "skipped", "needs_config", "base_url")
            elif name == "v2ex" and not source.get("search_url"):
                add(name, "engagement", "skipped", "needs_config", "search_url")
            else:
                add(name, "engagement", "ok", "ready", "none", "static config only; not a network probe")

        add(
            "bilibili", "engagement",
            "ok" if self.enabled("bilibili") and self.source("bilibili").get("base_url") else "skipped",
            "ready" if self.enabled("bilibili") and self.source("bilibili").get("base_url") else "disabled",
            "WBI + anonymous buvid; full UA" if self.enabled("bilibili") else "enable in [sources.bilibili]",
            "static config only; not a network probe",
        )
        github_token_set = bool(
            os.environ.get(str(self.source("github").get("token_env") or "CN_PULSE_GITHUB_TOKEN"))
            or os.environ.get("GITHUB_TOKEN")
        )
        add(
            "github", "engagement",
            "ok" if self.enabled("github") and self.source("github").get("base_url") else "skipped",
            "ready" if self.enabled("github") and self.source("github").get("base_url") else "disabled",
            "anonymous 60/h; token env optional" if self.enabled("github") else "enable in [sources.github]",
            f"token env {'set' if github_token_set else 'not set'} · static config only",
        )

        for feed in self.feeds:
            if not feed.enabled:
                reason = "enable in [sources.rss.feeds]"
                if feed.name == "36kr":
                    reason = "36kr 4 feeds returned HTML/WAF; default disabled; set a working RSS URL to enable"
                add(feed.name, feed.kind, "skipped", "disabled", reason)
            elif not feed.url:
                add(feed.name, feed.kind, "skipped", "needs_config", "set a verified RSS URL")
            else:
                add(feed.name, feed.kind, "ok", "ready", "none", feed.url)

        return entries


def default_config() -> Config:
    return Config()


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(base))
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _reject_token_values(raw: dict[str, Any]) -> None:
    sources = raw.get("sources", {})
    if not isinstance(sources, dict):
        return
    for name, source in sources.items():
        if isinstance(source, dict) and "token" in source:
            raise ConfigError(
                f"[sources.{name}] 不允许写 token 值；请用环境变量 CN_PULSE_GITHUB_TOKEN 或 GITHUB_TOKEN"
            )


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            loaded = tomllib.load(handle)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 TOML: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ConfigError("配置文件根节点必须是 table")
    return loaded


def load_config(path: str | Path | None = None) -> Config:
    explicit = path or os.environ.get("CN_PULSE_CONFIG")
    config_path = Path(explicit) if explicit else Path(os.environ.get("APPDATA", Path.home())) / "cn-pulse" / "config.toml"
    raw = _load_toml(config_path) if config_path.exists() else {}
    _reject_token_values(raw)

    raw_general = raw.get("general", {})
    if raw_general and not isinstance(raw_general, dict):
        raise ConfigError("[general] 必须是 table")
    general = _deep_merge(DEFAULT_GENERAL, raw_general or {})
    try:
        general["days"] = int(general["days"])
        general["timeout_s"] = float(general["timeout_s"])
    except (TypeError, ValueError, KeyError) as exc:
        raise ConfigError("general.days / general.timeout_s 类型不正确") from exc
    if general["days"] < 1 or general["days"] > 365:
        raise ConfigError("general.days 必须在 1–365")
    if general["timeout_s"] <= 0:
        raise ConfigError("general.timeout_s 必须大于 0")
    for env_name, key in (("CN_PULSE_REPORT_DIR", "report_dir"), ("CN_PULSE_STATE_DIR", "state_dir")):
        if os.environ.get(env_name):
            general[key] = os.environ[env_name]

    sources = {k: dict(v) for k, v in DEFAULT_SOURCES.items()}
    raw_sources = raw.get("sources", {})
    if raw_sources and not isinstance(raw_sources, dict):
        raise ConfigError("[sources] 必须是 table")
    for name, override in (raw_sources or {}).items():
        if not isinstance(override, dict):
            raise ConfigError(f"[sources.{name}] 必须是 table")
        if name == "rss":
            continue
        sources[name] = _deep_merge(sources.get(name, {}), override)

    feeds: list[FeedConfig] = [FeedConfig(**feed) for feed in DEFAULT_FEEDS]
    raw_feeds = (raw_sources or {}).get("rss", {}).get("feeds") if isinstance((raw_sources or {}).get("rss"), dict) else None
    if raw_feeds is not None:
        if not isinstance(raw_feeds, list):
            raise ConfigError("[sources.rss.feeds] 必须是数组")
        feeds = []
        for feed in raw_feeds:
            if not isinstance(feed, dict):
                raise ConfigError("[sources.rss.feeds] 每一项必须是 table")
            name = str(feed.get("name") or "").strip()
            if not name:
                raise ConfigError("[sources.rss.feeds] 缺少 name")
            feeds.append(FeedConfig(
                name=name,
                url=str(feed.get("url") or ""),
                enabled=bool(feed.get("enabled", True)),
                kind=str(feed.get("kind", "editorial")),
            ))
        known = {feed.name for feed in feeds}
        for default_feed in DEFAULT_FEEDS:
            if default_feed["name"] not in known:
                feeds.append(FeedConfig(**default_feed))

    config = Config(
        general=general,
        sources=sources,
        feeds=feeds,
        path=config_path if config_path.exists() else None,
        raw=raw,
    )
    # 只对 RSS 源做空 URL 的静态提示；运行期由 doctor 处理。
    if config.source("github").get("token_env") is None:
        config.source("github")["token_env"] = "CN_PULSE_GITHUB_TOKEN"
    return config
