#!/usr/bin/env python3
"""B站 WBI + 匿名 buvid 可行性 spike。

只做这一件事：证明零登录条件下能否拿到 B站公开搜索/排行数据。
不是正式适配器；不读浏览器 cookie、不用 SESSDATA、不把 cookie 写盘。

运行：
  py -3.14 spike\bilibili_wbi_probe.py
  py -3.14 spike\bilibili_wbi_probe.py --keyword "Agent" --out out/cn-pulse-spike
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path

FULL_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
SHORT_UA = "cn-pulse-spike/0.1"
MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]
TAG_RE = re.compile(r"<[^>]+>")
SAFE_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(value: object) -> str:
    text = html.unescape(str(value or ""))
    text = TAG_RE.sub("", text)
    return " ".join(text.split())


def parse_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        return None


def int_or_none(value: object):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


class Probe:
    def __init__(self, keyword: str, out_dir: Path, timeout: float, order: str = "totalrank"):
        self.keyword = keyword
        self.order = order
        self.out_dir = out_dir
        self.timeout = timeout
        self.started = time.monotonic()
        self.requests: list[dict] = []
        self.cookie_header = ""
        self.visitor: dict = {}
        self.nav_payload: dict | None = None
        self.search_payload: dict | None = None
        self.ranking_payload: dict | None = None
        self.search_signed_url = ""
        self.search_w_rid = ""
        self.search_wts = 0
        self.short_ua_result: dict = {}
        self.mixin_key = ""
        self.mixin_key_source = {}

    # ---------- HTTP ----------
    def request(
        self,
        url: str,
        *,
        label: str,
        headers: dict | None = None,
        timeout: float | None = None,
        redact_body: bool = False,
    ) -> dict:
        hdrs = {
            "User-Agent": FULL_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": "https://www.bilibili.com/",
        }
        if headers:
            hdrs.update(headers)
        if self.cookie_header:
            hdrs["Cookie"] = self.cookie_header
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        start = time.monotonic()
        status = None
        body = b""
        response_headers: dict[str, str] = {}
        error = None
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                status = resp.status
                body = resp.read()
                response_headers = dict(resp.headers)
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = exc.read()
            response_headers = dict(exc.headers or {})
            error = f"HTTPError {exc.code}: {exc.reason}"
        except Exception as exc:  # noqa: BLE001 - spike wants the real failure text
            error = f"{type(exc).__name__}: {exc}"
        elapsed_ms = int((time.monotonic() - start) * 1000)
        text = body.decode("utf-8", errors="replace")
        payload = parse_json(text)
        code = payload.get("code") if isinstance(payload, dict) else None
        message = payload.get("message") if isinstance(payload, dict) else None
        record = {
            "label": label,
            "url": url,
            "status": status,
            "elapsed_ms": elapsed_ms,
            "bytes": len(body),
            "json_code": code,
            "json_message": message,
            "error": error,
            "body_head": "[REDACTED anonymous visitor response]" if redact_body else text[:300],
            "response_headers": {
                k: v for k, v in response_headers.items()
                if k.lower() in {"content-type", "x-ratelimit-remaining", "retry-after"}
            },
        }
        self.requests.append(record)
        return {
            "status": status,
            "text": text,
            "json": payload,
            "headers": response_headers,
            "elapsed_ms": elapsed_ms,
            "error": error,
        }

    # ---------- visitor buvid ----------
    def bootstrap_buvid(self) -> bool:
        print("\n[1] 匿名访客 buvid")
        r = self.request(
            "https://api.bilibili.com/x/frontend/finger/spi",
            label="finger/spi",
            headers={"Referer": "https://www.bilibili.com/"},
            redact_body=True,
        )
        payload = r["json"] or {}
        data = payload.get("data") if isinstance(payload, dict) else None
        b3 = data.get("b_3") if isinstance(data, dict) else None
        b4 = data.get("b_4") if isinstance(data, dict) else None
        source = "finger/spi"
        if not b3:
            print("  finger/spi 没有 b_3，退到首页 Set-Cookie")
            source = "homepage Set-Cookie"
            jar = CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            req = urllib.request.Request(
                "https://www.bilibili.com/",
                headers={
                    "User-Agent": FULL_UA,
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            start = time.monotonic()
            status = None
            body = b""
            error = None
            try:
                with opener.open(req, timeout=self.timeout) as resp:
                    status = resp.status
                    body = resp.read()
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
            elapsed_ms = int((time.monotonic() - start) * 1000)
            self.requests.append({
                "label": "homepage for Set-Cookie",
                "url": "https://www.bilibili.com/",
                "status": status,
                "elapsed_ms": elapsed_ms,
                "bytes": len(body),
                "json_code": None,
                "json_message": None,
                "error": error,
                "body_head": body.decode("utf-8", errors="replace")[:300],
                "response_headers": {},
            })
            for cookie in jar:
                if cookie.name == "buvid3" and cookie.value:
                    b3 = cookie.value
                if cookie.name == "buvid4" and cookie.value:
                    b4 = cookie.value
        if b3:
            self.visitor = {
                "source": source,
                "has_buvid3": True,
                "has_buvid4": bool(b4),
                "buvid3_length": len(str(b3)),
                "buvid4_length": len(str(b4)) if b4 else 0,
            }
            self.cookie_header = f"buvid3={b3}"
            if b4:
                self.cookie_header += f"; buvid4={b4}"
            print(f"  来源: {source}")
            print(f"  buvid3: 已获取 (len={len(str(b3))})")
            print(f"  buvid4: {'已获取' if b4 else '未获取'} (len={len(str(b4)) if b4 else 0})")
            print("  Cookie 仅在本进程内存中；不写盘、不读浏览器")
            return True
        print("  [FAIL] 拿不到 buvid3；下面仍会尝试请求，用于观察 412")
        self.visitor = {"source": source, "has_buvid3": False, "has_buvid4": False}
        return False

    # ---------- WBI ----------
    @staticmethod
    def extract_key(url: str) -> str:
        return url.rsplit("/", 1)[-1].split(".")[0]

    def get_wbi_mixin_key(self) -> bool:
        print("\n[2] nav / wbi_img")
        r = self.request(
            "https://api.bilibili.com/x/web-interface/nav",
            label="nav",
            headers={"Referer": "https://www.bilibili.com/"},
        )
        payload = r["json"] or {}
        data = payload.get("data") if isinstance(payload, dict) else None
        wbi_img = data.get("wbi_img") if isinstance(data, dict) else None
        img = wbi_img.get("img_url") if isinstance(wbi_img, dict) else None
        sub = wbi_img.get("sub_url") if isinstance(wbi_img, dict) else None
        self.nav_payload = {
            "http_status": r["status"],
            "code": payload.get("code") if isinstance(payload, dict) else None,
            "message": payload.get("message") if isinstance(payload, dict) else None,
            "wbi_img": {"img_url": img, "sub_url": sub},
        }
        if not img or not sub:
            print(f"  [FAIL] nav 没有 wbi_img: {self.nav_payload}")
            return False
        raw = self.extract_key(img) + self.extract_key(sub)
        self.mixin_key = "".join(raw[i] for i in MIXIN_KEY_ENC_TAB)[:32]
        self.mixin_key_source = {
            "img_key": self.extract_key(img),
            "sub_key": self.extract_key(sub),
            "raw_length": len(raw),
            "mixin_key_prefix": self.mixin_key[:8],
            "mixin_key_length": len(self.mixin_key),
        }
        print(f"  nav code={self.nav_payload['code']} message={self.nav_payload['message']}")
        print(f"  img_key={self.mixin_key_source['img_key']}")
        print(f"  sub_key={self.mixin_key_source['sub_key']}")
        print(f"  mixin_key={self.mixin_key[:8]}… (len={len(self.mixin_key)})")
        return True

    def sign_search(self, params: dict) -> tuple[str, str, int]:
        params = dict(params)
        params["wts"] = int(time.time())
        items = sorted((k, str(v)) for k, v in params.items() if v is not None)
        query = urllib.parse.urlencode(items)
        query = re.sub(r"[!'()*]", "", query)
        w_rid = hashlib.md5((query + self.mixin_key).encode("utf-8")).hexdigest()
        signed = query + "&w_rid=" + w_rid
        return signed, w_rid, params["wts"]

    # ---------- data ----------
    def probe_search(self) -> bool:
        print("\n[3] WBI 搜索")
        if not self.mixin_key:
            print("  [SKIP] 没有 mixin_key")
            return False
        params = {
            "search_type": "video",
            "keyword": self.keyword,
            "page": 1,
            "page_size": 20,
            "order": self.order,
            "duration": 0,
            "tids": 0,
        }
        signed, w_rid, wts = self.sign_search(params)
        self.search_signed_url = signed
        self.search_w_rid = w_rid
        self.search_wts = wts
        url = "https://api.bilibili.com/x/web-interface/wbi/search/type?" + signed
        print(f"  order={self.order} wts={wts} w_rid={w_rid}")
        print(f"  url={url}")
        r = self.request(
            url,
            label="wbi/search/type",
            headers={
                "Referer": "https://search.bilibili.com/",
                "Origin": "https://search.bilibili.com",
            },
        )
        payload = r["json"] or {}
        self.search_payload = payload
        data = payload.get("data") if isinstance(payload, dict) else None
        result = data.get("result") if isinstance(data, dict) else None
        print(f"  HTTP={r['status']} code={payload.get('code')} message={payload.get('message')}")
        if r["status"] == 412 or (isinstance(payload, dict) and payload.get("code") in (-352, -412)):
            print("  [RISK] 命中 412 / -352 风控")
        if not isinstance(result, list) or not result:
            print(f"  没有 result：{str(payload)[:500]}")
            return False
        print(f"  result={len(result)} 条")
        self.print_search_items(result)
        return True

    def probe_ranking(self) -> bool:
        print("\n[4] ranking/v2?rid=188")
        r = self.request(
            "https://api.bilibili.com/x/web-interface/ranking/v2?rid=188&type=all",
            label="ranking/v2 rid=188",
            headers={"Referer": "https://www.bilibili.com/"},
        )
        payload = r["json"] or {}
        self.ranking_payload = payload
        data = payload.get("data") if isinstance(payload, dict) else None
        items = data.get("list") if isinstance(data, dict) else None
        print(f"  HTTP={r['status']} code={payload.get('code')} message={payload.get('message')}")
        if not isinstance(items, list) or not items:
            print(f"  没有 list：{str(payload)[:500]}")
            return False
        print(f"  list={len(items)} 条")
        self.print_ranking_items(items)
        return True

    def probe_short_ua(self) -> bool:
        print("\n[5] UA 对照（page_size=5）")
        if not self.mixin_key:
            print("  [SKIP] 没有 mixin_key")
            return False
        params = {
            "search_type": "video",
            "keyword": self.keyword,
            "page": 1,
            "page_size": 5,
            "order": self.order,
            "duration": 0,
            "tids": 0,
        }
        signed, w_rid, wts = self.sign_search(params)
        url = "https://api.bilibili.com/x/web-interface/wbi/search/type?" + signed
        print(f"  wts={wts} w_rid={w_rid}")
        full = self.request(
            url,
            label="wbi/search/type full UA control",
            headers={
                "Referer": "https://search.bilibili.com/",
                "Origin": "https://search.bilibili.com",
            },
        )
        full_payload = full["json"] or {}
        full_data = full_payload.get("data") if isinstance(full_payload, dict) else None
        full_results = full_data.get("result") if isinstance(full_data, dict) else None
        full_count = len(full_results) if isinstance(full_results, list) else 0
        print(f"  完整 UA 对照: HTTP={full['status']} code={full_payload.get('code')} result={full_count}")

        short = self.request(
            url,
            label="wbi/search/type short UA",
            headers={
                "User-Agent": SHORT_UA,
                "Referer": "https://search.bilibili.com/",
                "Origin": "https://search.bilibili.com",
            },
            redact_body=True,
        )
        short_payload = short["json"] or {}
        short_data = short_payload.get("data") if isinstance(short_payload, dict) else None
        short_results = short_data.get("result") if isinstance(short_data, dict) else None
        short_count = len(short_results) if isinstance(short_results, list) else 0
        v_voucher = short_data.get("v_voucher") if isinstance(short_data, dict) else None
        rejected = short["status"] in (403, 412) or (
            isinstance(short_payload, dict) and short_payload.get("code") in (-352, -412)
        )
        no_data = short_count == 0 and bool(v_voucher)
        self.short_ua_result = {
            "wts": wts,
            "w_rid": w_rid,
            "full_ua_http_status": full["status"],
            "full_ua_code": full_payload.get("code") if isinstance(full_payload, dict) else None,
            "full_ua_result_count": full_count,
            "short_ua_http_status": short["status"],
            "short_ua_code": short_payload.get("code") if isinstance(short_payload, dict) else None,
            "short_ua_message": short_payload.get("message") if isinstance(short_payload, dict) else None,
            "short_ua_result_count": short_count,
            "short_ua_v_voucher": bool(v_voucher),
            "rejected": rejected,
            "no_data": no_data,
        }
        print(f"  短 UA: HTTP={short['status']} code={short_payload.get('code')} result={short_count} v_voucher={bool(v_voucher)}")
        if rejected:
            print("  -> 短 UA 被 412/-352 拒；完整 UA 是必须的")
            return True
        if no_data and full_count:
            print("  -> 短 UA 返回 200 但不给 result，只给 v_voucher；实际拿不到数据")
            print("     （同一 URL 完整 UA 对照有结果，所以不能只看 HTTP 200）")
            return True
        print("  -> 短 UA 本次拿到了结果；仍不能推断长期不需要完整 UA")
        return False

    # ---------- printing ----------
    @staticmethod
    def stat(item: dict, *names, default=None):
        for name in names:
            if name in item and item[name] is not None:
                return item[name]
        stat = item.get("stat")
        if isinstance(stat, dict):
            for name in names:
                if name in stat and stat[name] is not None:
                    return stat[name]
        return default

    def print_search_items(self, items: list[dict]) -> None:
        for index, item in enumerate(items[:8], 1):
            title = clean_text(item.get("title"))
            bvid = item.get("bvid") or ""
            url = f"https://www.bilibili.com/video/{bvid}" if bvid else (item.get("arcurl") or "")
            print(f"  {index}. {title}")
            print(
                "     播放={play} 点赞={like} 评论={review} 收藏={favorites} 弹幕={danmaku}".format(
                    play=self.stat(item, "play", "view"),
                    like=self.stat(item, "like"),
                    review=self.stat(item, "review", "reply"),
                    favorites=self.stat(item, "favorites", "favorite"),
                    danmaku=self.stat(item, "video_review", "danmaku"),
                )
            )
            print(f"     bvid={bvid or '(无)'} url={url}")

    def print_ranking_items(self, items: list[dict]) -> None:
        for index, item in enumerate(items[:8], 1):
            title = clean_text(item.get("title"))
            bvid = item.get("bvid") or ""
            url = f"https://www.bilibili.com/video/{bvid}" if bvid else (item.get("short_link_v2") or "")
            print(f"  {index}. {title}")
            print(
                "     播放={play} 点赞={like} 评论={review} 收藏={favorites} 弹幕={danmaku}".format(
                    play=self.stat(item, "view", "play"),
                    like=self.stat(item, "like"),
                    review=self.stat(item, "reply", "review"),
                    favorites=self.stat(item, "favorite", "favorites"),
                    danmaku=self.stat(item, "danmaku", "video_review"),
                )
            )
            print(f"     bvid={bvid or '(无)'} url={url}")

    # ---------- save ----------
    def save(self) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        target = self.out_dir / stamp
        target.mkdir(parents=True, exist_ok=True)
        if isinstance(self.search_payload, dict):
            (target / "search_raw.json").write_text(
                json.dumps(self.search_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        if isinstance(self.ranking_payload, dict):
            (target / "ranking_raw.json").write_text(
                json.dumps(self.ranking_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        (target / "nav_wbi.json").write_text(
            json.dumps(self.nav_payload or {}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        meta = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "keyword": self.keyword,
            "order": self.order,
            "visitor": self.visitor,
            "wbi": self.mixin_key_source,
            "search": {
                "wts": self.search_wts,
                "w_rid": self.search_w_rid,
                "signed_url": self.search_signed_url,
                "payload_code": (self.search_payload or {}).get("code") if isinstance(self.search_payload, dict) else None,
                "payload_message": (self.search_payload or {}).get("message") if isinstance(self.search_payload, dict) else None,
            },
            "short_ua": self.short_ua_result,
            "requests": self.requests,
            "request_count": len(self.requests),
            "total_elapsed_s": round(time.monotonic() - self.started, 2),
            "note": "No cookie header or buvid value is stored; visitor metadata is presence/lengths only.",
        }
        (target / "probe.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return target


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Bilibili WBI + anonymous buvid spike")
    parser.add_argument("--keyword", default="AI", help="search keyword (default: AI)")
    parser.add_argument(
        "--order",
        default="totalrank",
        choices=["totalrank", "click", "pubdate", "dm", "stow"],
        help="Bilibili search order (default: totalrank)",
    )
    parser.add_argument(
        "--out",
        default="out/cn-pulse-spike",
        help="directory for raw JSON evidence",
    )
    parser.add_argument("--timeout", type=float, default=15.0, help="per-request timeout seconds")
    args = parser.parse_args()

    out_dir = Path(args.out)
    probe = Probe(args.keyword, out_dir, args.timeout, args.order)
    print("B站 WBI + 匿名 buvid spike")
    print(f"keyword={args.keyword!r} order={args.order!r} timeout={args.timeout}s")
    print("UA=" + FULL_UA)

    ok_buvid = probe.bootstrap_buvid()
    ok_wbi = probe.get_wbi_mixin_key()
    ok_search = probe.probe_search() if ok_wbi else False
    ok_ranking = probe.probe_ranking()
    probe.probe_short_ua() if ok_wbi else None

    target = probe.save()
    print("\n[6] 汇总")
    print(f"  buvid={ok_buvid} wbi={ok_wbi} search={ok_search} ranking={ok_ranking}")
    print(f"  请求数={len(probe.requests)} 总耗时={time.monotonic() - probe.started:.2f}s")
    print(f"  证据目录={target}")
    print(f"  搜索 w_rid={probe.search_w_rid or '(未生成)'}")
    if probe.short_ua_result:
        print(
            "  UA 对照: full(result={full_ua_result_count}) short(result={short_ua_result_count}, v_voucher={short_ua_v_voucher})".format(
                **probe.short_ua_result
            )
        )

    if not (ok_search or ok_ranking):
        print("\n结论：本次没有拿到 B站搜索/排行数据；按 spike 目的记录失败，不硬撑。")
        return 1
    print("\n结论：本次拿到了至少一个 B站公开数据入口；详见 SPIKE-BILIBILI.md。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
