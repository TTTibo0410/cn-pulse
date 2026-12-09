"""标准库 HTTP：超时、有限重试、限流分类、响应大小上限。

不读 cookie、不存 cookie、不接第三方库。
"""

from __future__ import annotations

import json
import random
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_MAX_BYTES = 5 * 1024 * 1024


@dataclass(slots=True)
class Response:
    status: int
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    content: bytes = b""
    text: str = ""
    elapsed_ms: int = 0


class FetchError(Exception):
    """源请求失败；kind 直接映射到报告六态。"""

    def __init__(
        self,
        kind: str,
        detail: str,
        *,
        status_code: int | None = None,
        url: str = "",
    ):
        super().__init__(detail)
        self.kind = kind
        self.detail = detail
        self.status_code = status_code
        self.url = url


class TimeoutFailure(FetchError):
    def __init__(self, detail: str, url: str = ""):
        super().__init__("timeout", detail, url=url)


class RateLimitedFailure(FetchError):
    def __init__(self, detail: str, status_code: int | None = None, url: str = ""):
        super().__init__("rate-limited", detail, status_code=status_code, url=url)


class SourceFailure(FetchError):
    def __init__(self, detail: str, status_code: int | None = None, url: str = ""):
        super().__init__("error", detail, status_code=status_code, url=url)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(value)
        return max(0.0, parsed.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return None


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        return isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower()
    return "timed out" in str(exc).lower()


def request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 10.0,
    retries: int = 2,
    max_bytes: int = DEFAULT_MAX_BYTES,
    user_agent: str = DEFAULT_UA,
) -> Response:
    """发一个 GET/POST，返回 Response；失败抛 FetchError 子类。

    重试只针对 timeout / 5xx；429 只有在 Retry-After <= 2s 时重试一次。
    """
    hdrs = {
        "User-Agent": user_agent,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if headers:
        hdrs.update(headers)
    data = None
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json; charset=utf-8")
    attempt = 0
    last_exc: FetchError | None = None
    while attempt <= retries:
        attempt += 1
        started = time.monotonic()
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                content = resp.read(max_bytes + 1)
                if len(content) > max_bytes:
                    raise SourceFailure(
                        f"响应超过 {max_bytes} 字节上限",
                        status_code=resp.status,
                        url=url,
                    )
                elapsed = int((time.monotonic() - started) * 1000)
                return Response(
                    status=resp.status,
                    url=url,
                    headers={k.lower(): v for k, v in resp.headers.items()},
                    content=content,
                    text=content.decode("utf-8", errors="replace"),
                    elapsed_ms=elapsed,
                )
        except urllib.error.HTTPError as exc:
            content = exc.read() if exc.fp else b""
            text = content.decode("utf-8", errors="replace")
            retry_after = _retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
            if exc.code == 429:
                if retry_after is not None and retry_after <= 2.0 and attempt <= retries:
                    last_exc = RateLimitedFailure("HTTP 429 限流", status_code=429, url=url)
                    time.sleep(retry_after)
                    continue
                raise RateLimitedFailure("HTTP 429 限流", status_code=429, url=url)
            if exc.code == 412:
                raise RateLimitedFailure("HTTP 412 风控/限流", status_code=412, url=url)
            if exc.code in (401, 403):
                remaining = (exc.headers.get("X-RateLimit-Remaining") if exc.headers else "") or ""
                if remaining.strip() == "0" or retry_after is not None:
                    raise RateLimitedFailure(
                        f"HTTP {exc.code} 限流", status_code=exc.code, url=url
                    )
                raise SourceFailure(
                    f"HTTP {exc.code}: {text[:160]}", status_code=exc.code, url=url
                )
            if 500 <= exc.code <= 599 and attempt <= retries:
                last_exc = SourceFailure(
                    f"HTTP {exc.code}: {text[:160]}", status_code=exc.code, url=url
                )
                time.sleep(0.5 * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                continue
            raise SourceFailure(f"HTTP {exc.code}: {text[:160]}", status_code=exc.code, url=url)
        except FetchError:
            raise
        except Exception as exc:  # noqa: BLE001 - 需要把真实错误分类
            if _is_timeout(exc) and attempt <= retries:
                last_exc = TimeoutFailure(f"请求超时: {exc}", url=url)
                time.sleep(0.5 * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                continue
            if _is_timeout(exc):
                raise TimeoutFailure(f"请求超时: {exc}", url=url)
            if attempt <= retries and isinstance(exc, urllib.error.URLError):
                last_exc = SourceFailure(f"连接失败: {getattr(exc, 'reason', exc)}", url=url)
                time.sleep(0.5 * (2 ** (attempt - 1)) + random.uniform(0, 0.25))
                continue
            raise SourceFailure(f"{type(exc).__name__}: {exc}", url=url)
    raise last_exc or SourceFailure("请求失败", url=url)


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 10.0,
    retries: int = 2,
    max_bytes: int = DEFAULT_MAX_BYTES,
    user_agent: str = DEFAULT_UA,
) -> tuple[Response, Any]:
    response = request(
        method,
        url,
        headers=headers,
        json_body=json_body,
        timeout=timeout,
        retries=retries,
        max_bytes=max_bytes,
        user_agent=user_agent,
    )
    try:
        return response, json.loads(response.text)
    except json.JSONDecodeError as exc:
        raise SourceFailure(
            f"返回不是合法 JSON: {exc}", status_code=response.status, url=url
        ) from exc


def encode_query(params: dict[str, Any]) -> str:
    return urllib.parse.urlencode(
        [(k, v) for k, v in params.items() if v is not None],
        doseq=True,
    )
