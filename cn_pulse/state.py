"""跨运行去重账本：state/seen.json。

第一次运行记录 canonical_url；第二次同 topic 的同一 URL 不再算新增。
只写项目自己的 state 目录，不碰外部工作区。
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import Cluster


@dataclass(slots=True)
class StateDiff:
    new_clusters: list[Cluster]
    seen_clusters: list[Cluster]
    new_urls: list[str]


class StateStore:
    def __init__(self, path: Path | str, enabled: bool = True):
        self.path = Path(path)
        self.enabled = enabled
        self.warnings: list[str] = []
        self.data: dict = {"version": 1, "topics": {}}

    def load(self) -> dict:
        if not self.enabled or not self.path.exists():
            return self.data
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("topics"), dict):
                self.data = loaded
            else:
                self._corrupt("state 结构不是预期对象")
        except (OSError, json.JSONDecodeError) as exc:
            self._corrupt(f"state 读取失败: {exc}")
        return self.data

    def _corrupt(self, reason: str) -> None:
        self.warnings.append(reason + "；已重建空账本")
        try:
            if self.path.exists():
                backup = self.path.with_name(self.path.name + ".corrupt-" + datetime.now().strftime("%Y%m%d%H%M%S"))
                os.replace(self.path, backup)
        except OSError:
            pass
        self.data = {"version": 1, "topics": {}}

    @staticmethod
    def topic_key(topic: str) -> str:
        return " ".join(str(topic or "").lower().split())

    def diff(self, topic: str, clusters: list[Cluster]) -> StateDiff:
        if not self.enabled:
            for cluster in clusters:
                cluster.is_new = True
            return StateDiff(list(clusters), [], [item.canonical_url for c in clusters for item in c.items])
        self.load()
        key = self.topic_key(topic)
        topic_data = self.data.setdefault("topics", {}).setdefault(key, {})
        seen = set(topic_data.get("seen", {}).keys())
        new_clusters: list[Cluster] = []
        seen_clusters: list[Cluster] = []
        new_urls: list[str] = []
        for cluster in clusters:
            fresh = [item.canonical_url for item in cluster.items if item.canonical_url not in seen]
            if fresh:
                cluster.is_new = True
                new_clusters.append(cluster)
                new_urls.extend(fresh)
            else:
                cluster.is_new = False
                seen_clusters.append(cluster)
        return StateDiff(new_clusters, seen_clusters, new_urls)

    def commit(self, topic: str, urls: list[str]) -> None:
        if not self.enabled or not urls:
            return
        self.load()
        key = self.topic_key(topic)
        topic_data = self.data.setdefault("topics", {}).setdefault(key, {})
        seen = topic_data.setdefault("seen", {})
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for url in urls:
            if url:
                seen[url] = now
        self._write_atomic()

    def _write_atomic(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(temp_name, self.path)
        finally:
            try:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
            except OSError:
                pass
