"""时间窗口与日期解析：内部 UTC，展示固定 UTC+8。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

UTC = timezone.utc
DISPLAY_TZ = timezone(timedelta(hours=8))


@dataclass(frozen=True, slots=True)
class Window:
    start: datetime
    end: datetime

    @classmethod
    def last_days(cls, days: int = 30, now: datetime | None = None) -> "Window":
        end = (now or datetime.now(UTC)).astimezone(UTC)
        return cls(start=end - timedelta(days=days), end=end)

    def contains(self, value: datetime | None) -> bool:
        if value is None:
            return True
        return self.start <= value <= self.end


def parse_datetime(value: object) -> datetime | None:
    """把源站常见时间形态统一成 UTC datetime。

    支持：epoch 秒/毫秒、ISO8601（含 Z）、RFC822、纯日期、带空格的时间。
    解析失败返回 None，不抛异常。
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, (int, float)):
        return _from_epoch(float(value))
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{9,13}", text):
        return _from_epoch(float(text))
    # RFC822（RSS 常见）
    try:
        parsed = parsedate_to_datetime(text)
        if parsed is not None:
            return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError, OverflowError):
        pass
    # ISO8601 / "YYYY-MM-DD HH:MM:SS"
    candidate = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        pass
    # 纯日期
    try:
        parsed_date = date.fromisoformat(text[:10])
        return datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=UTC)
    except (ValueError, TypeError):
        return None


def _from_epoch(value: float) -> datetime | None:
    try:
        if value > 10_000_000_000:  # 毫秒
            value = value / 1000.0
        return datetime.fromtimestamp(value, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def epoch_seconds(value: datetime) -> int:
    return int(value.timestamp())


def age_days(published: datetime | None, end: datetime) -> float:
    if published is None:
        return 30.0
    delta = end - published
    return max(0.0, min(30.0, delta.total_seconds() / 86400.0))


def format_iso(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def format_local(value: datetime | None) -> str:
    if value is None:
        return "未知日期"
    return value.astimezone(DISPLAY_TZ).strftime("%Y-%m-%d %H:%M")


def format_day(value: datetime | None) -> str:
    if value is None:
        return "unknown"
    return value.astimezone(DISPLAY_TZ).strftime("%Y-%m-%d")
