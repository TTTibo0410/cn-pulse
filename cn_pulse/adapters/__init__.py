"""适配器注册表：只构建本轮启用的源。"""

from __future__ import annotations

from ..config import Config
from .bilibili import BilibiliAdapter
from .github import GithubAdapter
from .juejin import JuejinAdapter
from .rss import RssAdapter
from .v2ex import V2exAdapter

ADAPTER_NAMES = ("juejin", "v2ex", "bilibili", "github")


def available_names(config: Config) -> list[str]:
    names: list[str] = []
    for name in ADAPTER_NAMES:
        if config.enabled(name):
            names.append(name)
    names.extend(feed.name for feed in config.enabled_feeds())
    return names


def build_adapters(config: Config, selected: list[str] | None = None) -> list:
    adapters: list = []
    allowed = set(selected) if selected else None
    if config.enabled("juejin") and (allowed is None or "juejin" in allowed):
        adapters.append(JuejinAdapter(config.source("juejin")))
    if config.enabled("v2ex") and (allowed is None or "v2ex" in allowed):
        adapters.append(V2exAdapter(config.source("v2ex")))
    if config.enabled("bilibili") and (allowed is None or "bilibili" in allowed):
        adapters.append(BilibiliAdapter(config.source("bilibili")))
    if config.enabled("github") and (allowed is None or "github" in allowed):
        adapters.append(GithubAdapter(config.source("github")))
    for feed in config.enabled_feeds():
        if allowed is not None and feed.name not in allowed:
            continue
        adapters.append(RssAdapter(feed.name, feed.url))
    return adapters
