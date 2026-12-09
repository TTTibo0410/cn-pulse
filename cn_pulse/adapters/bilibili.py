"""B站适配器：WBI 搜索 + 科技区排行 + 匿名访客 buvid。

约束（spike 结论）：
- 搜索排序只用 totalrank / click，绝不把 pubdate 当热度；
- 完整 UA 必须保留；
- HTTP 200 + code=0 但只有 v_voucher / 0 result 是软拒绝，不能算 ok；
- buvid 只在进程内 CookieJar，不写盘、不读浏览器、不用 SESSDATA；
- 搜索/排行里没有 bvid 的课程/广告过滤掉；
- discover 用 ranking rid=188 时再按开发关键词/标签过滤硬件、游戏、影视。
"""

from __future__ import annotations

import hashlib
import re
import time
import urllib.parse
from http.cookiejar import Cookie, CookieJar

from ..http import (
    FetchError,
    RateLimitedFailure,
    SourceFailure,
    request,
    request_json,
)
from ..models import Engagement, FetchRequest, Item, SourceResult
from ..timewin import parse_datetime
from .base import failure_result, make_result, strip_html, to_int, truncate

FULL_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]
ALLOWED_ORDERS = {"totalrank", "click"}
DEV_TERMS = (
    "agent", "大模型", "llm", "mcp", "rag", "模型", "推理", "训练",
    "编程", "开发", "代码", "开源", "python", "java", "rust", "golang", "go ",
    "前端", "后端", "算法", "数据库", "云原生", "kubernetes", "docker",
    "github", "linux", "架构", "api", "框架", "deepseek", "微服务", "运维",
    "安全", "接口", "深度学习", "机器学习", "transformer", "神经网络", "数据",
)
BLOCK_TAGS = {"数码", "游戏", "影视", "生活", "娱乐", "鬼畜", "音乐", "舞蹈", "动画", "美食"}
#  unambiguous 游戏/影视/小说/综艺类：任何 DEV_OVERRIDE 都不能绕过。
HARD_BLOCK_TERMS = (
    "游戏", "卡牌", "英雄联盟", "符文战场", "原神", "蒙德", "switch",
    "影视", "电影", "电视剧", "短剧", "综艺", "小说", "漫画", "动画",
    "团建", "鬼畜",
)
# 硬件类：只有同时出现“编程/代码/开发/部署/训练/推理/算法/架构/接口/API/框架/运维”
# 这类开发动作时才放行，避免“AMD笔记本跑大模型”被“模型”绕过。
HARDWARE_TERMS = (
    "显卡", "cpu", "装机", "笔记本", "手机", "电脑", "评测", "续航",
    "跑分", "配置推荐", "开箱", "硬件",
)
DEV_ACTION = (
    "编程", "代码", "开发", "部署", "训练", "推理", "算法", "架构",
    "接口", "api", "框架", "运维",
)


class BilibiliAdapter:
    name = "bilibili"
    kind = "engagement"

    def __init__(self, config: dict):
        self.base_url = str(config.get("base_url") or "https://api.bilibili.com").rstrip("/")
        self.search_pages = max(1, int(config.get("search_pages") or 2))
        order = str(config.get("order") or "totalrank")
        self.order = order if order in ALLOWED_ORDERS else "totalrank"
        self.ranking_rid = int(config.get("ranking_rid") or 188)
        self.ranking_type = str(config.get("ranking_type") or "all")
        self.timeout_s = float(config.get("wbi_timeout_s") or 10.0)
        self.user_agent = FULL_UA
        self.jar = CookieJar()
        self.mixin_key = ""
        self._requests = 0

    # ---------- process-only CookieJar ----------
    def _set_cookie(self, name: str, value: str) -> None:
        if not name or not value:
            return
        cookie = Cookie(
            0, name, value, None, False, ".bilibili.com", True, True, "/", True,
            False, None, True, None, None, {}, False,
        )
        self.jar.set_cookie(cookie)

    def _cookie_header(self) -> str:
        return "; ".join(f"{cookie.name}={cookie.value}" for cookie in self.jar)

    def _bootstrap_buvid(self) -> None:
        payload = self._request_json(
            self.base_url + "/x/frontend/finger/spi",
            referer="https://www.bilibili.com/",
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        b3 = data.get("b_3") if isinstance(data, dict) else None
        b4 = data.get("b_4") if isinstance(data, dict) else None
        if b3:
            self._set_cookie("buvid3", str(b3))
            if b4:
                self._set_cookie("buvid4", str(b4))
            return
        # 兜底：首页 Set-Cookie。仍然只进本进程 CookieJar。
        response = request(
            "GET",
            "https://www.bilibili.com/",
            headers={"Accept": "text/html,application/xhtml+xml", "Referer": "https://www.bilibili.com/"},
            timeout=8.0,
            retries=0,
            user_agent=FULL_UA,
        )
        self._requests += 1
        set_cookie = response.headers.get("set-cookie", "")
        for name in ("buvid3", "buvid4"):
            match = re.search(rf"{name}=([^;]+)", set_cookie)
            if match:
                self._set_cookie(name, match.group(1))
        if not any(cookie.name == "buvid3" for cookie in self.jar):
            raise SourceFailure("B站匿名访客 buvid 获取失败", url="https://api.bilibili.com/x/frontend/finger/spi")

    def _request_json(self, url: str, *, referer: str) -> dict:
        self._requests += 1
        headers = {
            "User-Agent": self.user_agent,
            "Referer": referer,
            "Accept": "application/json, text/plain, */*",
        }
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        _, payload = request_json(
            "GET",
            url,
            headers=headers,
            timeout=min(10.0, self.timeout_s),
            retries=1,
            user_agent=self.user_agent,
        )
        if not isinstance(payload, dict):
            raise SourceFailure(f"B站返回不是对象: {type(payload).__name__}", url=url)
        return payload

    # ---------- WBI ----------
    def _get_mixin_key(self) -> None:
        payload = self._request_json(
            self.base_url + "/x/web-interface/nav",
            referer="https://www.bilibili.com/",
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        wbi_img = data.get("wbi_img") if isinstance(data, dict) else None
        img = wbi_img.get("img_url") if isinstance(wbi_img, dict) else None
        sub = wbi_img.get("sub_url") if isinstance(wbi_img, dict) else None
        if not img or not sub:
            raise SourceFailure("B站 nav 没有 wbi_img", url=self.base_url + "/x/web-interface/nav")
        raw = img.rsplit("/", 1)[-1].split(".")[0] + sub.rsplit("/", 1)[-1].split(".")[0]
        self.mixin_key = "".join(raw[i] for i in MIXIN_KEY_ENC_TAB)[:32]

    def _sign(self, params: dict) -> str:
        params = dict(params)
        params["wts"] = int(time.time())
        items = sorted((key, str(value)) for key, value in params.items() if value is not None)
        query = urllib.parse.urlencode(items)
        query = re.sub(r"[!'()*]", "", query)
        w_rid = hashlib.md5((query + self.mixin_key).encode("utf-8")).hexdigest()
        return query + "&w_rid=" + w_rid

    # ---------- mapping ----------
    @staticmethod
    def _is_soft_reject(payload: dict) -> bool:
        data = payload.get("data") if isinstance(payload, dict) else None
        return isinstance(data, dict) and bool(data.get("v_voucher"))

    @staticmethod
    def _is_tech_topic(title: str, tname: str, tags: list[str], desc: str = "") -> bool:
        # desc 必须纳入：标题写“开发者日志/大模型”，desc 可能说明是游戏/硬件。
        text = f"{title} {tname} {' '.join(tags)} {desc}".lower()
        # 硬黑名单优先：游戏/卡牌/影视/小说/综艺，任何 DEV 词都不能绕过。
        if tname in BLOCK_TAGS:
            return False
        if any(term in text for term in HARD_BLOCK_TERMS):
            return False
        # 硬件类只有出现开发动作时才放行；“手机写代码”放行，“AMD笔记本跑大模型”拒绝。
        if any(term in text for term in HARDWARE_TERMS) and not any(term in text for term in DEV_ACTION):
            return False
        if not any(term in text for term in DEV_TERMS):
            return False
        return True

    def _map_search_item(self, row: dict) -> Item | None:
        info = row if isinstance(row, dict) else {}
        bvid = str(info.get("bvid") or "").strip()
        if not bvid:
            return None  # 课程/广告；不进入热度
        title = strip_html(info.get("title"))
        if not title:
            return None
        tags = [part.strip() for part in str(info.get("tag") or "").split(",") if part.strip()]
        published = parse_datetime(info.get("pubdate"))
        metrics = Engagement(
            likes=to_int(info.get("like")),
            comments=to_int(info.get("review")),
            saves=to_int(info.get("favorites")),
            views=to_int(info.get("play")),
            danmaku=to_int(info.get("video_review")),
        )
        return Item(
            source=self.name,
            source_kind=self.kind,
            source_id=bvid,
            title=title,
            url=f"https://www.bilibili.com/video/{bvid}",
            canonical_url=f"https://bilibili.com/video/{bvid}",
            published_at=published,
            author=str(info.get("author") or ""),
            summary=truncate(strip_html(info.get("description")), 500),
            language="zh",
            metrics=metrics,
            metrics_raw={
                "play": to_int(info.get("play")),
                "like": to_int(info.get("like")),
                "review": to_int(info.get("review")),
                "favorites": to_int(info.get("favorites")),
                "video_review": to_int(info.get("video_review")),
                "pubdate": to_int(info.get("pubdate")),
            },
            extra={"bvid": bvid, "tname": str(info.get("typename") or ""), "tags": tags},
        )

    def _map_ranking_item(self, row: dict, *, desc: str = "", tname: str = "", tags: list[str] | None = None) -> Item | None:
        info = row if isinstance(row, dict) else {}
        bvid = str(info.get("bvid") or "").strip()
        if not bvid:
            return None
        title = strip_html(info.get("title"))
        if not title:
            return None
        stat = info.get("stat") if isinstance(info.get("stat"), dict) else {}
        owner = info.get("owner") if isinstance(info.get("owner"), dict) else {}
        tname = tname or str(info.get("tname") or "")
        tags = tags if tags is not None else [part.strip() for part in str(info.get("tag") or "").split(",") if part.strip()]
        desc = desc or strip_html(info.get("desc"))
        metrics = Engagement(
            likes=to_int(stat.get("like")),
            comments=to_int(stat.get("reply")),
            saves=to_int(stat.get("favorite")),
            views=to_int(stat.get("view")),
            danmaku=to_int(stat.get("danmaku")),
        )
        return Item(
            source=self.name,
            source_kind=self.kind,
            source_id=bvid,
            title=title,
            url=f"https://www.bilibili.com/video/{bvid}",
            canonical_url=f"https://bilibili.com/video/{bvid}",
            published_at=parse_datetime(info.get("pubdate")),
            author=str(owner.get("name") or ""),
            summary=truncate(strip_html(desc), 500),
            language="zh",
            metrics=metrics,
            metrics_raw={key: to_int(value) for key, value in stat.items()},
            extra={"bvid": bvid, "tname": tname, "tags": tags, "desc": truncate(strip_html(desc), 500)},
        )

    # ---------- fetch ----------
    def fetch(self, req: FetchRequest) -> SourceResult:
        started = time.monotonic()
        self._requests = 0
        warnings: list[str] = []
        partial = False
        try:
            self._bootstrap_buvid()
            if req.mode == "discover":
                items, filtered, bili_warnings = self._fetch_ranking(req)
                warnings.extend(bili_warnings)
                if filtered:
                    warnings.append(f"B站排行过滤掉 {filtered} 条非开发/硬件游戏影视内容")
            else:
                items, filtered, warnings = self._fetch_search(req, warnings)
                if filtered:
                    warnings.append(f"B站搜索过滤掉 {filtered} 条无 bvid 课程/广告")
        except FetchError as exc:
            return failure_result(
                self.name, self.kind, exc,
                request_count=self._requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            return failure_result(
                self.name, self.kind, exc,
                request_count=self._requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )

        if not items:
            return make_result(
                self.name, self.kind, [],
                warnings=warnings + ["请求成功，但没有真实条目（按 empty 记录，不是 ok）"],
                request_count=self._requests,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                partial=partial,
            )
        items = items[: req.limit]
        return make_result(
            self.name, self.kind, items,
            warnings=warnings,
            request_count=self._requests,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            partial=partial,
        )

    def _fetch_search(self, req: FetchRequest, warnings: list[str]) -> tuple[list[Item], int, list[str]]:
        self._get_mixin_key()
        items: list[Item] = []
        filtered = 0
        for page in range(1, self.search_pages + 1):
            params = {
                "search_type": "video",
                "keyword": req.query,
                "page": page,
                "page_size": 20,
                "order": self.order,
                "duration": 0,
                "tids": 0,
            }
            url = self.base_url + "/x/web-interface/wbi/search/type?" + self._sign(params)
            payload = self._request_json(url, referer="https://search.bilibili.com/")
            code = payload.get("code")
            data = payload.get("data") if isinstance(payload, dict) else None
            result = data.get("result") if isinstance(data, dict) else None
            if code in (-352, -412):
                raise RateLimitedFailure(f"B站风控 code={code}", status_code=412, url=url)
            if code != 0:
                raise SourceFailure(f"B站搜索 code={code}: {payload.get('message')}", url=url)
            if not isinstance(result, list):
                if self._is_soft_reject(payload):
                    raise RateLimitedFailure("B站软风控 v_voucher，无 result", status_code=200, url=url)
                raise SourceFailure("B站搜索 data.result 不是列表", url=url)
            if not result:
                if self._is_soft_reject(payload):
                    raise RateLimitedFailure("B站软风控 v_voucher，无 result", status_code=200, url=url)
                break
            page_items = []
            for row in result:
                item = self._map_search_item(row)
                if item is None:
                    filtered += 1
                else:
                    page_items.append(item)
            items.extend(page_items)
            if len(items) >= req.limit:
                break
        return items, filtered, warnings

    def _fetch_view_desc(self, bvid: str) -> tuple[str, str]:
        url = self.base_url + "/x/web-interface/view?bvid=" + urllib.parse.quote(bvid)
        payload = self._request_json(url, referer=f"https://www.bilibili.com/video/{bvid}")
        if payload.get("code") != 0:
            raise SourceFailure(
                f"B站 view {bvid} code={payload.get('code')}: {payload.get('message')}",
                url=url,
            )
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        return strip_html(data.get("desc")), str(data.get("tname") or "")

    def _fetch_ranking(self, req: FetchRequest) -> tuple[list[Item], int, list[str]]:
        warnings: list[str] = []
        url = (
            self.base_url
            + f"/x/web-interface/ranking/v2?rid={self.ranking_rid}&type={self.ranking_type}"
        )
        payload = self._request_json(url, referer="https://www.bilibili.com/")
        code = payload.get("code")
        data = payload.get("data") if isinstance(payload, dict) else None
        rows = data.get("list") if isinstance(data, dict) else None
        if code in (-352, -412):
            raise RateLimitedFailure(f"B站排行风控 code={code}", status_code=412, url=url)
        if code != 0:
            raise SourceFailure(f"B站排行 code={code}: {payload.get('message')}", url=url)
        if not isinstance(rows, list):
            raise SourceFailure("B站排行 data.list 不是列表", url=url)
        candidates: list[tuple[dict, str, str, list[str]]] = []
        filtered = 0
        for row in rows:
            info = row if isinstance(row, dict) else {}
            bvid = str(info.get("bvid") or "").strip()
            title = strip_html(info.get("title"))
            if not bvid or not title:
                filtered += 1
                continue
            tname = str(info.get("tname") or "")
            tags = [part.strip() for part in str(info.get("tag") or "").split(",") if part.strip()]
            # 先做标题/标签初筛；标题含“开发/模型”的疑似条目会进候选，再用 view.desc 复核。
            if not self._is_tech_topic(title, tname, tags):
                filtered += 1
                continue
            candidates.append((row, title, tname, tags))

        items: list[Item] = []
        for row, title, tname, tags in candidates[:25]:
            bvid = str(row.get("bvid") or "")
            try:
                desc, view_tname = self._fetch_view_desc(bvid)
            except FetchError as exc:
                warnings.append(f"B站 view {bvid} 失败，未纳入: {exc.detail}")
                filtered += 1
                continue
            if not desc:
                warnings.append(f"B站 view {bvid} 没有 desc，未纳入")
                filtered += 1
                continue
            final_tname = view_tname or tname
            if not self._is_tech_topic(title, final_tname, tags, desc):
                filtered += 1
                continue
            item = self._map_ranking_item(row, desc=desc, tname=final_tname, tags=tags)
            if item is not None:
                items.append(item)
        if len(candidates) > 25:
            warnings.append(f"B站候选超过 25 条，只复核前 25 条（候选 {len(candidates)}）")
        return items, filtered, warnings
