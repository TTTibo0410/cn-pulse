# SPIKE-BILIBILI · 零登录 B站 WBI + 匿名 buvid 可行性

> 日期：2026-12-07
> 范围：只验证 B站公开搜索/排行能不能在零登录条件下取到真实数据；不写正式适配器，不改 PRD / DECISIONS。
> 脚本：`spike/bilibili_wbi_probe.py`
> 证据：`本地临时证据目录（未随仓库发布）`

---

## 1. 结论（明文）

**这次实测：能按零登录方式拿到 B站公开搜索和排行数据。**

- WBI 搜索：HTTP 200，`code=0`，`result=20` 条，含真实播放/点赞/评论/收藏/弹幕数。
- 科技区排行：HTTP 200，`code=0`，`list=97` 条，含真实互动数。
- WBI：`nav` 返回 `code=-101 账号未登录`，但 `data.wbi_img` 仍然可用；按它算出的 `w_rid` 被服务端接受（搜索 `code=0`）。
- buvid：`finger/spi` 拿到 `buvid3`（len=46）和 `buvid4`（len=116）；只在进程内 `Cookie` 头里使用，不写盘、不读浏览器。
- 最后一轮：**6 次请求，总耗时 1.27s**；没有撞 412 / -352，没有限流响应头。

**但不能承诺“长期稳定”。**

- WBI 是 B站 web 客户端的非官方契约，不是公开 API 文档；三个月后算法/风控/参数都可能变。
- 这次成功只是一次快照，不构成 SLA。
- 建议：B站作为 **可选 engagement 源** 启用，失败时降级为 `rate-limited` / `error`，其他源照做；不要让 B站单独承担 `discover` 或唯一热度来源。
- 如果要求“三个月后仍稳定可用”的保证：**不能给**。需要定期复跑本 spike；签名失效就先把 B站 `enabled=false`。

一句话：**现在能用；不能保证一直能用。**

---

## 2. 运行环境与命令

```powershell
py -3.14 spike\bilibili_wbi_probe.py --keyword "Agent"
```

- Python 3.14.3，Windows；只用 `urllib` / `hashlib` / `json` / `http.cookiejar` / `pathlib` 等标准库，零依赖。
- 默认 `--order totalrank`；`--out` 默认 `out/cn-pulse-spike`。
- `--keyword` 可换；本次用 `Agent`，比第一次用 `AI` 更贴近技术内容。

---

## 3. 真实 stdout（节选）

完整 stdout 已贴回主管家；这里是关键片段：

```text
[1] 匿名访客 buvid
  来源: finger/spi
  buvid3: 已获取 (len=46)
  buvid4: 已获取 (len=116)
  Cookie 仅在本进程内存中；不写盘、不读浏览器

[2] nav / wbi_img
  nav code=-101 message=账号未登录
  img_key=7cd084941338484aae1ad9425b84077c
  sub_key=4932caff0ff746eab6f01bf08b70ac45
  mixin_key=ea1db124… (len=32)

[3] WBI 搜索
  order=totalrank wts=1796577866 w_rid=5407244f8ccf07f66003e5c726977629
  HTTP=200 code=0 message=OK
  result=20 条
  1. Robotic Agent 详解
     播放=1327 点赞=64 评论=11 收藏=117 弹幕=2
     bvid=BV1qECMz5EaH url=https://www.bilibili.com/video/BV1qECMz5EaH
  2. 能发起调查，就得有权读数据吗？三个 Agent Space 的排障实战
     播放=287 点赞=0 评论=0 收藏=450 弹幕=0
     bvid=BV1kwkazJELC url=https://www.bilibili.com/video/BV1kwkazJELC
  3. 【全748集】目前B站最全最细的AI Agent开发零基础教程…
     播放=1676042 点赞=25490 评论=13753 收藏=92122 弹幕=3547
     bvid=BV1xwVr6FEh4 url=https://www.bilibili.com/video/BV1xwVr6FEh4

[4] ranking/v2?rid=188
  HTTP=200 code=0 message=OK
  list=97 条
  1. 2025全球最全电脑故障解决指南
     播放=2271545 点赞=206786 评论=7584 收藏=391878 弹幕=3671
     bvid=BV17WZ4YsEiX url=https://www.bilibili.com/video/BV17WZ4YsEiX
  2. 蒙德：高清重置
     播放=2491422 点赞=184347 评论=7945 收藏=112502 弹幕=2031
     bvid=BV1sGZbY6EoW url=https://www.bilibili.com/video/BV1sGZbY6EoW
  3. 再见，Switch……
     播放=1182847 点赞=35434 评论=4405 收藏=13831 弹幕=4582
     bvid=BV11eZ8YLEZ6 url=https://www.bilibili.com/video/BV11eZ8YLEZ6

[5] UA 对照（page_size=5）
  完整 UA 对照: HTTP=200 code=0 result=5
  短 UA: HTTP=200 code=0 result=0 v_voucher=True
  -> 短 UA 返回 200 但不给 result，只给 v_voucher；实际拿不到数据
     （同一 URL 完整 UA 对照有结果，所以不能只看 HTTP 200）

[6] 汇总
  buvid=True wbi=True search=True ranking=True
  请求数=6 总耗时=1.27s
  证据目录=本地临时证据目录（未入库）
  搜索 w_rid=5407244f8ccf07f66003e5c726977629
  UA 对照: full(result=5) short(result=0, v_voucher=True)
```

---

## 4. 请求时间线（最后一轮）

| # | 请求 | HTTP | JSON code | 字节 | 耗时 | 说明 |
|---:|---|---:|---:|---:|---:|---|
| 1 | `GET /x/frontend/finger/spi` | 200 | 0 | 214 | 99ms | 取 `b_3` / `b_4`；body 已脱敏，不落盘 |
| 2 | `GET /x/web-interface/nav` | 200 | -101 | 259 | 66ms | 未登录但 `wbi_img` 可用 |
| 3 | `GET /x/web-interface/wbi/search/type` | 200 | 0 | 33,431 | 383ms | 20 条，真实互动数 |
| 4 | `GET /x/web-interface/ranking/v2?rid=188&type=all` | 200 | 0 | 183,473 | 176ms | 97 条 |
| 5 | 同一搜索 URL，完整 UA 对照（page_size=5） | 200 | 0 | 8,795 | 432ms | 5 条 |
| 6 | 同一搜索 URL，短 UA（page_size=5） | 200 | 0 | 101 | 107ms | 0 条，只有 `v_voucher` |

总计：6 次请求 / 1.27s。

---

## 5. 签名算法实现要点

### 5.1 必须的步骤

1. **匿名访客 buvid**
   - `GET https://api.bilibili.com/x/frontend/finger/spi`
   - 取 `data.b_3` / `data.b_4`，作为 `buvid3` / `buvid4` 放进进程内 `Cookie` 头。
   - 本机结果：`buvid3` len=46，`buvid4` len=116。
   - 不读浏览器、不用 `SESSDATA`、不写盘；进程结束即丢。

2. **取 WBI key**
   - `GET https://api.bilibili.com/x/web-interface/nav`
   - `code=-101 账号未登录` 是正常的，不是失败；只要 `data.wbi_img` 有 `img_url` / `sub_url` 就可以继续。
   - 从两个 URL 各取文件名（去掉 `.png`），拼成 64 字符 raw key。

3. **mixin key**
   - 用 64 项重排表 `MIXIN_KEY_ENC_TAB` 重排 raw key，取前 32 字符。
   - 本机：`img_key=7cd084941338484aae1ad9425b84077c`，`sub_key=4932caff0ff746eab6f01bf08b70ac45`，mixin key 前 8 位 `ea1db124`，长度 32。
   - 重排表在 `spike/bilibili_wbi_probe.py:34`；取 key 的函数在 `:232`。

4. **签名**
   - 参数里加 `wts`（当前 epoch 秒）。
   - 参数按 key 排序，`urllib.parse.urlencode`。
   - 去掉 `!'()*` 这些字符。
   - `w_rid = md5(query + mixin_key)`。
   - 最终 URL = `原 query + &w_rid=...`。
   - 实现：`sign_search`，`spike/bilibili_wbi_probe.py:268`。

5. **发请求**
   - 搜索：`https://api.bilibili.com/x/web-interface/wbi/search/type`
     - 本次参数：`search_type=video`、`keyword=Agent`、`page=1`、`page_size=20`、`order=totalrank`、`duration=0`、`tids=0`。
   - 排行：`https://api.bilibili.com/x/web-interface/ranking/v2?rid=188&type=all`
     - 本次**不需要 WBI** 就返回 97 条。
   - 头：完整 Chrome UA、`Referer: https://search.bilibili.com/`（搜索）或 `https://www.bilibili.com/`（排行）、`Accept: application/json`、`Accept-Language: zh-CN`。
   - 实现：`probe_search` `:279`、`probe_ranking` `:322`。

### 5.2 最容易踩的点

1. **`nav` 的 `code=-101` 不是失败**：只要 `wbi_img` 在，就继续；不要因为“未登录”退回。
2. **`w_rid` 必须对“最终发送的那串 query”做 hash**：排序、`urlencode`、去 `!'()*`、加 `wts` 的顺序错一个，`w_rid` 就不对。
3. **`order=pubdate` 不等于“热度”**：第一次用 `pubdate` 时 20 条几乎都是 0–1 播放的新投稿；换 `totalrank` 才拿到 2.3 万–202 万播放的条目。**正式适配器要用 `totalrank` 或 `click`，不要用 `pubdate` 当热度榜。**
4. **`HTTP 200` 不等于拿到数据**：短 UA 对照是 200 + `code=0`，但 `data` 只有 `v_voucher`、0 条结果。必须检查 `data.result` 是否存在；只有 `v_voucher` 要当软风控，不是 `empty`。
5. **完整 UA 在本次是必要的**：同一 URL、同一 `wts/w_rid`，完整 UA 有 5 条，短 UA 0 条 + `v_voucher`。所以不能拿“200”证明 UA 不必要。
6. **`page_size` 不要乱传大数**：本次 20 稳定；`page_size=5` 也正常；更大的值未验证。

---

## 6. 错误码 / 风控现象

本次没有撞到 412 / -352，但记录已观察到的形态：

| 现象 | 本次是否出现 | 含义 / 正式适配器应怎么处理 |
|---|---|---|
| `nav` HTTP 200 + `code=-101` | 出现 | 正常未登录；`wbi_img` 仍在，继续 |
| 搜索 HTTP 200 + `code=0` + `result` 列表 | 出现（20/5 条） | 成功；`ok` |
| 搜索 HTTP 200 + `code=0` + 只有 `v_voucher`、无 `result` | 出现（短 UA，0 条） | **软风控**；不要标 `empty`，建议 `rate-limited` 或 `error`（原因写“风控/验证”），并停止该源 |
| HTTP 412 | 未出现 | 典型 WAF 拒绝；`rate-limited` 或 `error`，停止翻页 |
| JSON `code=-352` | 未出现 | B站风控码；`rate-limited`，停止 |
| JSON `code=-412` | 未出现 | 同上 |
| `w_rid` 校验失败 | 未出现 | 可能表现为 412 / -352 / `code=-403`；先重新取 `wbi_img` 重签一次，仍失败就 `error` |
| 429 / `Retry-After` | 未出现 | `rate-limited`；按 `Retry-After` 退避，不重试翻页 |

**正式适配器的状态映射建议：**

- `result` 非空 → `ok`
- `result` 为空且 `v_voucher` 存在 → `rate-limited`（或 `error`，但绝不能 `empty`）
- HTTP 412 / `code=-352` / `-412` → `rate-limited`
- WBI key 取不到 / `w_rid` 重签仍失败 / 响应形状变化 → `error`
- 请求成功、`result` 为空、无风控字段 → `empty`

---

## 7. 限流观察

- 最后一轮 **6 次请求 / 1.27s**，全部 200，没有 412 / -352。
- 调试期间多轮请求（每轮 5–6 次）也没有撞 412/-352；但这是**短时间小样本**，不能推断每小时阈值，也不能证明 IP 没被记账。
- 没有看到 `X-RateLimit-*` / `Retry-After` 响应头。
- 结论：B站不是“请求多了必 412”这么简单；本次短 burst 能过，但正式适配器仍要：
  - 每源顺序请求，不并发；
  - 单次运行最多 2 页搜索 + 1 次排行；
  - 412 / -352 / `v_voucher` 立即停；
  - 下一次运行至少间隔几秒，失败退避。

---

## 8. 稳定性能不能保证

**不能保证。**

- WBI 是 B站 web 客户端的内部签名，不是公开契约；`MIXIN_KEY_ENC_TAB`、`nav` 的 `wbi_img` 形状、搜索参数都可能变。
- 本次成功只证明“2026-12-07 这个时间点、这个 IP、这个 UA、这个参数组合”可用。
- 短 UA 的 `v_voucher` 说明 B站会在 HTTP 200 下软拒绝；风控策略不是稳定的。
- 如果要求“按零登录方式稳定拿到”，答案是：**技术上现在可行，但不能承诺长期稳定；必须按可选源 + 降级设计。**
- 建议：
  1. B站作为可选源，`doctor` 显示 `ready (WBI, unverified)`，不把它当唯一热度来源。
  2. 失败时 `rate-limited` / `error`，其余源照常。
  3. 每月或每次发版前复跑本 spike；签名变了先 `enabled=false`。
  4. 如果主管家要求“不得有任何匿名 cookie”，B站只能 disabled（见 DECISIONS §1 口径）。

---

## 9. 三个月后签名变了，改哪里

都在 `spike/bilibili_wbi_probe.py`：

| 要改什么 | 位置 |
|---|---|
| WBI 64 项重排表 | `MIXIN_KEY_ENC_TAB`，`:34` |
| 从 `nav` 取 `wbi_img`、拼 mixin key | `get_wbi_mixin_key`，`:232-266` |
| `wts` / 排序 / `urlencode` / 去字符 / `md5` | `sign_search`，`:268-276` |
| 搜索 endpoint 与参数（`order`、`page_size`、`search_type`） | `probe_search`，`:279-320` |
| 排行 endpoint（`rid=188` / `type=all`） | `probe_ranking`，`:322-339` |
| buvid 获取（`finger/spi` 或首页 Set-Cookie） | `bootstrap_buvid`，`:153-230` |
| UA / Referer | `FULL_UA` `:28`、`probe_search`/`probe_ranking` 的 headers |

正式实现时，把这些集中到 `cn_pulse/adapters/bilibili.py` 的 `WBI_*` / `fetch_search` / `fetch_ranking`，不要把签名散在业务代码里。**当前没有创建正式适配器。**

复跑验证：

```powershell
py -3.14 spike\bilibili_wbi_probe.py --keyword "Agent"
```

如果搜索返回 412 / -352 / `v_voucher` 无 result，先按第 6 节映射状态，不要改代码硬撑。

---

## 10. 证据与红线

证据目录：

```text
本地临时证据目录（未随仓库发布）
  nav_wbi.json        267 B
  probe.json          5,585 B
  search_raw.json     48,680 B
  ranking_raw.json    293,161 B
```

红线检查：

- 证据目录扫描 `buvid3=|buvid4=|SESSDATA|Cookie:|b_3|b_4|voucher_` → **无匹配**。
- `finger/spi` 的 body 在 `probe.json` 里写的是 `[REDACTED anonymous visitor response]`；只保留 has/length，不保留值。
- 短 UA 的 `v_voucher` 只存布尔 `true/false`，不存 token 字符串。
- 没有读浏览器 cookie；没有用 `SESSDATA`；没有把任何 cookie 写到磁盘。
- 没有 commit，没有装依赖。

---

## 11. 给正式实现的结论

1. **可以写 B站适配器**：搜索和排行都能拿到真实数据；搜索用 `order=totalrank`，排行用 `rid=188&type=all`。
2. **必须按可选源设计**：B站失败不能拖垮其他源；`v_voucher` 不能当 `empty`。
3. **完整 UA 必须保留**：本次短 UA 200 但 0 条结果 + `v_voucher`，不能省。
4. **buvid 只在进程内**：不要落盘、不要复用用户登录态；每次运行重新 `finger/spi`。
5. **搜索结果有噪声**：会混入无 `bvid` 的课程/广告（例如 `cheese/play/...`）。正式适配器要过滤 `bvid` 为空或 URL 不是 `/video/` 的条目，或标记为课程、不计入视频热度。
6. **排行是“科技区”不是“开发者区”**：`rid=188` 本次混有硬件/游戏/影视团建等泛科技内容；`discover` 不能直接全收，后面还要按标签/关键词过滤。
7. **签名代码集中**：`WBI_*` 独立，三个月后只改一张表/一个函数。
8. **不要承诺长期稳定**：spike 通过只代表现在可用；正式报告仍要显示 `B站: ok / rate-limited / error`，让用户知道哪次没拿到。
