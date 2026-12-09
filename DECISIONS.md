# DECISIONS · cn-pulse v0

> 状态：方案稿（2026-12-07）。**本轮只出方案，不写实现、不装依赖、不 commit。**
> 方向：已拍板 A —— 零 key、零 cookie（不读/不存用户登录态；B站匿名访客 buvid 的口径见 §1）；源只限 掘金 / V2EX / B站 / GitHub / 36氪 / InfoQ / 少数派 / 机器之心。
> 事实依据：`PRD.md`、外部调研文档（未随仓库发布），以及本机 `last30days` 的 `juejin.py` / `v2ex.py`（MIT，只借字段映射与取数思路，不整文件搬）。
> 本文所有“未验证”都不是结论；第 12 节列了逐条验证命令。

---

## 0. 结论摘要

| 项 | 决定 |
|---|---|
| 语言 | **Python 3.14.3，纯标准库，零第三方依赖** |
| 运行 | `py -3.14 -m cn_pulse <command>`，从仓库根目录直接跑，不需要 `pip install` |
| 包结构 | `cn_pulse/` 包 + `cn_pulse/adapters/` 每源一个适配器 + 独立 `score/merge/render/state` |
| 统一模型 | `Item`：源、标题、原始 URL、规范化 URL、UTC 时间、互动明细、原始分数、簇 ID |
| 打分 | `log1p` 压缩 + 每源固定 cap + 权重；`raw_score` 0–100，再乘 0.5–1.0 的 30 天 recency |
| 跨源合并 | URL 规范化强合并；标题 CJK 二元组/英文词 Jaccard ≥ 0.70 且 10 天内合并 |
| 降级 | `ok / empty / timeout / rate-limited / skipped / error` 六态；`empty` 只代表“请求成功但窗口内 0 条” |
| CLI | `doctor` / `discover` / `topic`；stdout 只放结果，日志走 stderr；退出码 0/2/3/4/5 |
| 配置 | `%APPDATA%\cn-pulse\config.toml`，可缺省；`--config` 覆盖；GitHub token 只从环境变量读 |
| 测试 | `unittest` + 本地 `http.server` 夹具 + 真实网络 smoke；PRD 第 6 节 6 条逐条有命令 |
| 最大风险 | B站 WBI/访客 buvid（非官方契约）；第二是跨源标题合并误判 |

**不做的**：不读浏览器 cookie、不存登录态、不买第三方、不做 UI/插件/定时推送；不把 key 写进仓库。

---

## 1. 语言与运行方式

### 决定

用 **Python 3.14.3**，**只依赖标准库**。

- 入口：`py -3.14 -m cn_pulse doctor|discover|topic`。
- 不要求 `pip install`，不要求 venv；`requirements.txt` 不出现。
- 测试：`py -3.14 -m unittest discover -s tests -v`，同样零依赖。
- 如果将来要打包，`pyproject.toml` 只放元数据，不引入运行期依赖；v0 不依赖它。

### 为什么

1. **RSS 解析**：`xml.etree.ElementTree` 是标准库；Node 没有内置 XML 解析器，要么引依赖，要么手写一个不完整的 RSS/Atom 解析器。PRD 的 4 个 RSS 源必须稳，Python 更省事。
2. **HTTP / 超时 / 并发**：`urllib.request` + `concurrent.futures` + `threading` 足够做 8 个源的并行取数和硬超时；不需要 `requests`。
3. **配置**：Python 3.11+ 自带 `tomllib`，配置文件不需要第三方解析器。
4. **参照代码**：`juejin.py` / `v2ex.py` 是 Python，字段映射、分页、`ctime`/epoch 处理可以直接对照，减少翻译错误；但只借思路，不整体拷贝。
5. **零依赖**：用户机器上已经有 3.14.3；不装依赖就没有供应链、版本冲突、离线安装问题。

### 代价

- Python 3.14.3 是较新的解释器；实现只用 3.11+ 的稳定特性（`tomllib`、`dataclasses`、`zoneinfo` 不用），避免 3.14 专属语法。
- 如果实际运行环境低于 3.11：`doctor` 明确显示 `python: unavailable`，其他命令退出码 2，并提示“需要 Python ≥ 3.11”。不静默降级。

### Windows 运行细节

- 所有文件写入显式 `encoding="utf-8"`，报告统一 `\n`。
- 启动时 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` / `stderr` 同理，避免 Windows 控制台把中文变成 `?`。
- 路径统一 `pathlib.Path`；不拼 `\` 字符串。
- 时间：内部全部 UTC；展示用固定 `UTC+08:00`（`datetime.timezone(timedelta(hours=8))`），不依赖 `tzdata`。

### 零 cookie 的口径（必须明确）

本方案把“零 cookie”定义为 **不读、不存任何用户登录 cookie**，不是“进程内一个匿名 Cookie 都不能有”：

- **允许**：B站匿名访客 `buvid3/buvid4`——由 B站公开接口/首页 `Set-Cookie` 发给未登录访客，进程内 `http.cookiejar.CookieJar` 持有，进程结束即丢；不落盘、不读浏览器、不代表用户身份。
- **禁止**：`SESSDATA`、`z_c0`、`SUB`、`Login Data`、`Cookies` 文件、任何扫码/登录态；不把访客 cookie 写进配置或报告。
- **如果主管家把口径收紧到连匿名访客标识也不允许**：B站适配器改为 `enabled=false` / `skipped`，其他源不受影响；本方案默认按“允许匿名访客 buvid”实现，因为不这样做 B站公开搜索基本不可用。

---

## 2. 目录结构与模块边界

### 目录

```text
cn-pulse/
  PRD.md
  DECISIONS.md
  config.example.toml        # 只有默认值，没有任何 key
  .gitignore                 # config.toml / reports / state / __pycache__
  cn_pulse\
    __init__.py
    __main__.py              # python -m cn_pulse 入口
    cli.py                   # argparse、命令分发、退出码
    config.py                # 默认值 + tomllib + 环境变量 + 校验
    models.py                # Item / Engagement / SourceResult / Report
    http.py                  # urllib 封装：UA、超时、重试、cookie jar、响应大小上限
    timewin.py               # 30 天窗口、UTC/UTC+8、ISO/RFC822 解析
    doctor.py                # 只读静态检查，不联网
    score.py                 # 逐源权重、cap、recency、cluster score
    merge.py                 # URL 规范化、标题指纹、相似度、union-find 聚类
    discover.py              # 动量榜：种子/热榜 + 标签聚合 + 话题命名
    render.py                # Report -> markdown；不 import 任何 adapter
    state.py                 # state/seen.json 去重账本、原子写
    adapters\
      __init__.py            # REGISTRY: name -> adapter class
      base.py                # Protocol + FetchRequest / SourceResult
      juejin.py
      v2ex.py
      bilibili.py
      github.py
      rss.py                 # 一个适配器覆盖 4 个 feed
  tests\
    fixtures\
      http\...               # 录制的 JSON/RSS 响应
      config-*.toml          # 故障注入配置
      server.py              # 本地 http.server 夹具
    test_*.py
  reports\                   # 运行期产物，gitignored
  state\                     # 运行期去重账本，gitignored
```

### 适配器统一接口

`adapters/base.py` 只定义协议和数据结构；每个源只做“取数 + 映射”，不做打分、不做合并、不做渲染。

```text
SourceAdapter:
  name: str                       # juejin / v2ex / bilibili / github / 36kr / infoq / sspai / jiqizhixin
  kind: "engagement" | "editorial"
  doctor() -> SourceInfo          # 纯静态：是否启用、需要什么；不联网
  fetch(req: FetchRequest) -> SourceResult

FetchRequest:
  mode: "topic" | "discover"
  query: str | None               # topic 必填；discover 为空
  window_start: datetime          # UTC
  window_end: datetime            # UTC
  limit: int                      # 每源最多返回多少条
  timeout_s: float                # 单源总预算
  config: SourceConfig            # base_url / pages / etc.

SourceResult:
  source: str
  status: "ok" | "empty" | "timeout" | "rate-limited" | "skipped" | "error"
  items: list[Item]
  warnings: list[str]
  error: str | None               # 给用户看的中文原因；不含 token
  http_status: int | None
  request_count: int
  elapsed_ms: int
  partial: bool                   # 如第 2 页失败但第 1 页有数据
```

### 模块边界（硬约束）

- `adapters/*` 只能 import `models`、`http`、`timewin`、`config`；**不许** import `score`、`merge`、`render`、`cli`。
- `score.py` 只接收 `list[Item]`，不关心源怎么取。
- `merge.py` 只接收 `list[Item]`，输出 `Cluster`；不调用网络。
- `render.py` 只接收 `Report`（含 clusters、source results、metadata），不 import adapter。
- `cli.py` 负责：解析参数 -> 调 adapter（并行）-> 调 score/merge -> 调 state/render -> 写文件/打印。
- 源注册表 `adapters/REGISTRY` 是唯一知道“有哪些源”的地方；`--sources` 按名字过滤，未知名字退出码 2。

### 并行策略

- 源与源之间：`ThreadPoolExecutor(max_workers=5)` 并行；每个源有独立 deadline。
- 源内部：顺序请求（翻页/富化），避免对同一站点并发触发风控。
- 输出顺序：merge 后按 `cluster_score` 降序、`latest_at` 降序、`canonical_url` 升序做最终稳定排序；并行完成顺序不影响报告。

---

## 3. 统一数据结构

### Item（唯一跨源单位）

```text
Item:
  source: str                  # 固定枚举，见下
  source_kind: "engagement" | "editorial"
  source_id: str               # 源内稳定 id
  title: str                   # 原始标题，已去 HTML、trim
  url: str                     # 必须可点击的原始 URL
  canonical_url: str           # 去 tracking / 域名归一后的去重键
  published_at: str | None     # ISO8601 UTC，如 2026-12-01T12:00:00Z；缺失为 None
  author: str
  summary: str                 # 纯文本，≤500 字；HTML 已剥
  language: "zh" | "en" | "unknown"
  metrics: Engagement          # 统一互动字段
  metrics_raw: dict[str, int|float|str]  # 源站原始字段，原样保留
  raw_score: float             # 源内加权 0–100，未乘 recency
  score: float                 # raw_score * recency，0–100
  score_parts: dict[str, float]  # {"raw":..., "recency":..., "final":...}
  cluster_id: str | None       # merge 后填
  extra: dict                  # tags/node/bvid/repo/issue 等源特有字段
```

`source` 固定为：
`juejin`、`v2ex`、`bilibili`、`github`、`36kr`、`infoq`、`sspai`、`jiqizhixin`。

### Engagement（统一互动字段）

```text
Engagement:
  likes: int = 0        # 赞 / like / digg
  comments: int = 0     # 评论 / review / issue comments
  saves: int = 0        # 收藏 / collect / favorite
  views: int = 0        # 阅读 / 播放 / play / view
  replies: int = 0      # V2EX 回复（不与 comments 重复计）
  stars: int = 0        # GitHub star
  reactions: int = 0    # GitHub reactions total_count
  danmaku: int = 0      # B站弹幕
  forwards: int = 0     # 预留（v0 不启用微博/知乎，不用）
```

**逐源映射：**

| 源 | 原始字段 → 统一字段 |
|---|---|
| 掘金 | `digg_count→likes`、`comment_count→comments`、`collect_count→saves`、`view_count→views` |
| V2EX | `replies→replies`；不把 replies 同时写进 comments |
| B站 | `like→likes`、`review→comments`、`favorites→saves`、`play→views`、`video_review→danmaku`；ranking 的 `stat.like` / `stat.reply` / `stat.favorite` / `stat.view` / `stat.danmaku` 同义 |
| GitHub | 仓库：`stargazers_count→stars`、`forks_count→forks（放 extra）`；issue/PR：`comments→comments`、`reactions.total_count→reactions`；仓库没有 reactions/comments 就保持 0 |
| RSS | 全部 0；`source_kind=editorial` |

### 跨源合并靠什么字段

1. `canonical_url`：强去重键；同 URL 无条件合并。
2. `title` 的规范化指纹：`title_key`（NFKC、小写、去标点/空白/emoji）与 CJK 二元组集合。
3. `published_at`：合并时间窗口 + recency + 排序。
4. `source` / `source_kind`：算“来自 N 个源”，并决定是否进 discover。
5. `cluster_id`：合并后回填；报告按簇展示，不按单条平铺。

`metrics` 只用于打分/展示，**不直接把不同源的原始计数相加当主排序**（量纲不同，见第 4 节）。

### 示例（一条 B站视频）

```json
{
  "source": "bilibili",
  "source_kind": "engagement",
  "source_id": "BV1xx411c7mD",
  "title": "手把手实现一个 Agent 沙箱",
  "url": "https://www.bilibili.com/video/BV1xx411c7mD",
  "canonical_url": "https://bilibili.com/video/BV1xx411c7mD",
  "published_at": "2026-12-01T10:00:00Z",
  "author": "某UP",
  "summary": "……",
  "metrics": {"likes": 2100, "comments": 180, "saves": 900, "views": 320000, "danmaku": 450},
  "metrics_raw": {"like": 2100, "review": 180, "favorites": 900, "play": 320000, "video_review": 450},
  "raw_score": 71.4,
  "score": 65.2,
  "score_parts": {"raw": 71.4, "recency": 0.913, "final": 65.2},
  "cluster_id": null,
  "extra": {"bvid": "BV1xx411c7mD", "tname": "科技"}
}
```

---

## 4. 打分公式

### 4.1 单条分数

先对每个指标做 **log1p + 固定 cap** 归一化，避免 B站百万播放把 V2EX 十几条回复压成 0：

```text
norm(x, cap) = min(1, ln(1 + max(0, x)) / ln(1 + cap))
raw_score    = 100 * Σ (weight_i * norm(metric_i, cap_i))
recency      = 0.5 + 0.5 * max(0, 1 - age_days / 30)
score        = raw_score * recency
```

- `age_days = (window_end - published_at) / 1 天`；`published_at` 缺失时 `recency = 0.5`。
- `raw_score` 范围 0–100；`score` 范围 0–100（recency 最低 0.5）。
- 所有指标先 `max(0, x)`；非数字/负值按 0。
- cap 是**固定标尺**，不是每轮 min-max；同一份数据重跑结果一致，跨源可比。
- cap 和权重放 `score.py` 常量 + 配置可覆盖；初始值按 2026-12 的源站量级估，跑两周后按 P95 重新校准（未验证）。

### 4.2 逐源权重与 cap

| 源 | 指标 | 权重 | cap | 说明 |
|---|---|---:|---:|---|
| 掘金 | likes | 0.40 | 500 | 赞最贵 |
| 掘金 | comments | 0.25 | 100 | 评论 |
| 掘金 | saves | 0.15 | 300 | 收藏 |
| 掘金 | views | 0.20 | 50,000 | 阅读；掘金多数文章赞为 0，阅读是主信号 |
| V2EX | replies | 1.00 | 100 | 只有回复，没有点赞；只算一次 |
| B站 | likes | 0.30 | 50,000 | 点赞 |
| B站 | comments | 0.20 | 5,000 | 评论 |
| B站 | saves | 0.15 | 20,000 | 收藏 |
| B站 | views | 0.25 | 1,000,000 | 播放 |
| B站 | danmaku | 0.10 | 10,000 | 弹幕 |
| GitHub | stars | 0.50 | 10,000 | 仓库 star |
| GitHub | reactions | 0.25 | 500 | issue/PR reactions |
| GitHub | comments | 0.25 | 200 | issue/PR 评论 |
| RSS | — | 0 | — | 编辑信号，不参与热度排序；`score=0` |

> 掘金权重直接沿用参照实现的 `likes .40 / comments .25 / saves .15 / views .20`；V2EX 只有 `replies: 1.0`。B站/GitHub 是本方案新增，cap 是为了把“百万播放”和“十几条回复”放进同一把 0–100 尺子。

### 4.3 跨源簇分数

```text
cluster_raw_score = max(item.score for item in cluster)
cross_bonus       = min(10, 3 * (distinct_sources - 1))
cluster_score     = min(110, cluster_raw_score + cross_bonus)
```

- 用 `max` 不用 `sum`：同一件事在 3 个源出现，不应因为“重复 3 次”就线性膨胀。
- 跨源 +3/源，最多 +10；`cluster_score` 上限 110。
- 报告同时给 `互动分合计 = Σ item.raw_score`，以及逐源 `metrics_raw` 原始数；“互动分合计”是可比的 0–100 尺度，原始数只做证据，不跨源直接相加当主排序。

### 4.4 排序

- `topic`：`cluster_score` 降序 → `latest_at` 降序 → `canonical_url` 升序。
- `discover`：见 5.4 的 `discover_score`。
- RSS 单条：按 `published_at` 降序；若并入簇，不改变簇的 `cluster_score`（因为它 `score=0`），只在簇里标注“编辑源”。

### 4.5 一个量级校验（实现后单测断言）

- V2EX 10 条回复：`raw = 100 * ln(11)/ln(101) ≈ 51.9`。
- B站 10 万播放 / 1 千赞 / 100 评论 / 500 收藏 / 200 弹幕：
  `raw ≈ 0.25*0.833 + 0.30*0.639 + 0.20*0.540 + 0.15*0.632 + 0.10*0.576 ≈ 65.9`。
- 结论：十几条回复的 V2EX 热帖会接近、但不会无条件压过 10 万播放的 B站视频；100 条回复的 V2EX 帖才会到 100。这个关系要在 `test_score.py` 里断言方向，不靠感觉。

---

## 5. 跨源合并算法

### 5.1 URL 规范化（`canonical_url`）

步骤固定：

1. `urlsplit`；scheme/host 小写；去掉 fragment。
2. host 去 `www.`、`m.`；去默认端口 `:80/:443`。
3. 路径：去尾部 `/`（根路径除外）；保留大小写（GitHub 除外）。
4. query：删除所有 tracking 参数，包括
   `utm_*`、`spm`、`from`、`source`、`share_*`、`vd_source`、`bbid`、`wfr`、`timestamp`、`unique_k`。
   只保留白名单：B站 `p`（分P）、V2EX 无、GitHub 无、RSS 无。
5. 域名归一：
   - `www.v2ex.com` / `m.v2ex.com` → `v2ex.com`
   - `www.bilibili.com` / `m.bilibili.com` → `bilibili.com`
   - `www.github.com` → `github.com`
   - `36kr.com`、`www.36kr.com` 统一
   - `infoq.cn`、`www.infoq.cn` 统一
   - `sspai.com`、`www.sspai.com` 统一
   - `jiqizhixin.com`、`www.jiqizhixin.com` 统一
6. 源内优先用稳定 id 重建 canonical，避免短链/追踪参数：
   - 掘金：`https://juejin.cn/post/<article_id>`
   - V2EX：`https://v2ex.com/t/<id>`
   - B站：`https://bilibili.com/video/<bvid>`（有 bvid 就不使用 `arcurl` 的 query）
   - GitHub：`html_url` 去 query；owner/repo 路径小写化后再比较
   - RSS：`<link>` 去 tracking；无 link 用 `<guid>` 的 hash
7. `b23.tv` 短链：v0 **不解析**（不额外发请求）；有 bvid 时用 bvid，没有就按原 URL 保留，靠标题/时间合并。

### 5.2 标题规范化与相似度

```text
title_key:
  NFKC → 小写 → 去 URL → 去 emoji → 去标点/空白
  → 连续 CJK 取 2-gram 集合；连续 ASCII 取单词集合
  → 去掉停用词（的/了/是/在/和/与/一个/怎么/如何/教程/分享/视频/文章/项目/开源 等）
  → 集合 S

title_sim(A, B) = |S_A ∩ S_B| / |S_A ∪ S_B|   # Jaccard
```

- 纯 CJK 标题靠二元组；中英混合靠“CJK 二元组 + 英文单词”的并集。
- 空集合（标题只有一个字/全是标点）时 `title_sim=0`，不做标题合并。
- 不做拼音/同义词扩展；v0 接受“同义不同词”漏合并。

### 5.3 聚类规则（union-find）

对 30 天窗口内所有 item 两两比较；`n` 上限 300（超过则先按 `score` 截断到 300，避免 O(n²) 失控）：

1. `canonical_url` 完全相同 → 合并（无时间限制）。
2. `title_key` 完全相同，且 `|published_at 差| ≤ 14 天` → 合并。
3. `title_sim ≥ 0.70`，且 `|published_at 差| ≤ 10 天` → 合并。
4. 其他情况不合并。

实现用 union-find，路径压缩；最后按根聚合。**不做跨簇二次合并**，避免链式误合并。

### 5.4 Cluster 输出

```text
Cluster:
  cluster_id: str                  # 最短 canonical_url 的 sha1 前 12 位
  primary_title: str               # 簇内 score 最高的 item 的标题
  representative_url: str          # 同上 item 的 url
  sources: list[str]               # 去重后的 source
  source_count: int
  items: list[Item]                # 保留所有源条目，报告里链接全给
  latest_at: str
  cluster_score: float
  engagement_score_sum: float      # Σ item.raw_score
  metrics_totals: dict[str, int]   # 原始数分源汇总，供展示
```

报告里一个簇只占一条主行，主行下面列“来源 + 原始链接 + 原始互动数”；这样既合并又不丢证据。

### 5.5 discover 的“话题”算法

`discover` 不给用户话题，但工具需要一个起点；v0 采用 **源原生热榜优先 + 种子搜索兜底**：

1. **取数**
   - V2EX：先试 `GET https://www.v2ex.com/api/topics/hot.json`（公开 v1，未验证 2026-12 是否仍可用）；失败则用 SOV2EX 搜 6 个种子。
   - B站：先试 `GET https://api.bilibili.com/x/web-interface/ranking/v2?rid=188&type=all`（科技区排行，未验证；`rid=188` 是科技区）；失败则用 WBI 搜索 6 个种子。
   - 掘金：没有核实过的全站热榜接口，直接用 6 个种子搜索（`sort_type=1`，1 页/种子）。
   - 种子固定为：`AI`、`Agent`、`大模型`、`开源`、`前端`、`后端`（可配置；不向用户要话题）。
2. **合并**：按第 5.3 节聚类。
3. **话题命名**
   - 优先用簇内标签：掘金 `tags[].tag_name`、V2EX `node.name`、B站 `tname` / `tag`；取出现次数最多且不在通用停用表（科技/数码/编程/开发/计算机）里的标签。
   - 没有可用标签时，从簇内标题抽 2–4 字 CJK n-gram 或英文词，取“出现簇数 × 长度”最高的一个；仍没有就用 `primary_title` 前 24 字。
4. **动量**
   - `recent_ratio = 近 7 天 item 数 / 簇内 item 总数`（无日期按 0.5）。
   - `discover_score = cluster_score * (0.8 + 0.4 * recent_ratio)`。
   - 这只是“近 30 天内的近期加权热度”，**不是同比增速**；v0 没有历史快照，不假装算出了周环比（见第 10 节）。
5. **入选**
   - 只保留至少 1 个 engagement item 的簇；RSS/GitHub 不进 discover（PRD 明确只选掘金/V2EX/B站）。
   - 按 `discover_score` 降序，去重话题名，取 5–10 条；不足 5 条时放宽到单源簇并继续取，仍不足则退出码 3。

---

## 6. 降级状态机

### 6.1 六种状态

PRD 第 5 条列了 `ok / empty / timeout / rate-limited / skipped`；PRD 第 6 节第 4 条又要求失败时出现 `timeout` 或 `error`。因此本方案显式增加 **`error`** 作为第六态，不把非超时失败塞进 `empty`。

| 状态 | 何时置位 | 绝对不能用于 |
|---|---|---|
| `ok` | 请求完成、解析成功、窗口/相关性过滤后 ≥1 条 | 第 1 页就失败时不能标 `ok`；部分页失败必须带 `partial=true` 和 warning |
| `empty` | 请求完成、解析成功、窗口/过滤后 0 条 | 网络失败、超时、限流、解析失败 |
| `timeout` | 单请求或单源 deadline 到期，且没有完整响应 | 4xx/5xx、解析失败 |
| `rate-limited` | HTTP 429；GitHub `X-RateLimit-Remaining: 0`；B站 412/-352；V2EX 明确限流响应 | 普通 500、DNS 失败 |
| `skipped` | 配置 `enabled=false`、`--sources` 未选中、必需 URL 未配置（例如 RSS URL 为空） | 已尝试但失败 |
| `error` | 非超时/非限流的失败：DNS/连接拒绝、5xx、JSON/RSS 形状变化、WBI 签名失败、token 无效 | 0 条结果 |

补充：

- **B站 WBI 签名失败**：`error`，`error="WBI 签名不可用，B站适配器需更新"`；不放 `empty`，也不静默 `skipped`。如果用户主动在配置里 `enabled=false`，才是 `skipped`。
- **V2EX 回复富化失败**：搜索成功但 top 3 回复接口失败 → 整个源保持 `ok`，`warnings=["回复富化失败：..."]`；不把已有搜索结果丢掉。只有搜索本身失败才 `error`/`rate-limited`。
- **分页部分失败**：第 1 页成功、第 2 页失败 → `ok` + `partial=true` + warning；第 1 页失败 → `error`/`timeout`。
- **`empty` 的 note**：必须写“请求成功，窗口内 0 条（已过滤 X 条窗外/不相关）”，和失败区分。

### 6.2 超时与重试

| 项 | 决定 |
|---|---|
| 单请求超时 | 默认 10s；RSS 8s；WBI key 5s |
| 单源预算 | 默认 20s（Juejin 30s；V2EX 15s；GitHub 15s；RSS 15s） |
| 全局预算 | `--timeout` 默认 60s；到点后未完成的源标 `timeout` |
| 重试次数 | 2 次（共 3 次尝试），只对网络错误、超时、5xx 重试 |
| 退避 | 0.5s、1.5s + 0–250ms jitter；`Retry-After` 只接受 ≤2s，否则不重试 |
| 不重试 | 4xx（除 429）；B站 412/-352；GitHub 403 且 remaining=0；解析失败 |
| 限流处理 | 立即停止该源，标 `rate-limited`；不继续翻页/富化 |
| 并发 | 源间并行；源内顺序；每源独立 deadline |

### 6.3 状态机

```text
start
  ├─ config disabled / not selected / missing required URL -> skipped
  ├─ deadline exceeded before response -> timeout
  ├─ 429 / remaining=0 / 412 / -352 -> rate-limited
  ├─ connection/DNS/5xx/shape/WBI/token -> error
  └─ response ok
       ├─ 0 items after window+filter -> empty
       └─ >=1 item -> ok (partial? warning)
```

### 6.4 让 PRD 第 6 节第 4 条可测（具体命令）

**A. 失败（error）——最确定、无外部依赖**

`tests/fixtures/config-broken-juejin.toml`：

```toml
[sources.juejin]
enabled = true
base_url = "http://127.0.0.1:1"

[sources.v2ex]
enabled = false

[sources.bilibili]
enabled = false

[sources.github]
enabled = false

[sources.rss]
enabled = false
```

> 这是**故障注入夹具**：只让掘金指向坏地址，其他源关掉，保证测试不依赖外网；真实跑时其他源可照常启用。

运行：

```powershell
py -3.14 -m cn_pulse topic "Agent" `
  --config tests\fixtures\config-broken-juejin.toml `
  --out .\tmp\broken
```

期望：

- 报告写出，`## 源状态` 里掘金一行是 `error`，不是 `empty`；
- `stdout` 打印报告路径；退出码 **0**（报告已产出，其他源按配置禁用或由夹具提供）；
- 报告/JSON 里 `juejin.error` 含 `connection refused` 或等价连接错误；
- 掘金失败不阻塞其他源/报告。

**B. 超时（timeout）——本地慢服务器，确定性最高**

`tests/fixtures/server.py` 起一个 `http.server`，对 `/search_api/v1/search` 睡眠 3s；`tests/fixtures/config-timeout-juejin.toml` 把 `base_url` 指向 `http://127.0.0.1:<port>`，`timeout_s=0.5`。测试进程用 `subprocess` 起 CLI，或单元测试直接调 adapter；期望 `juejin: timeout`，`not empty`。

**C. 单元级**

`test_state.py` 里 mock `http.request` 抛 `TimeoutError` / 返回 500 / 返回 `{"err_no": 1}`，分别断言 `timeout/error/error`，并断言 `empty` 只在返回空列表时出现。

---

## 7. CLI 设计

### 7.1 通用

```text
py -3.14 -m cn_pulse <doctor|discover|topic> [options]
```

- stdout：只放结果（表格/路径/JSON）；所有日志、warning、traceback 走 stderr。
- 所有命令支持 `--config PATH`；默认 `%APPDATA%\cn-pulse\config.toml`，不存在则用内置默认值。
- 所有命令支持 `--json`：stdout 输出 JSON，便于测试；`topic` 仍写 markdown（`--out`），JSON 里给路径与统计。
- 所有命令支持 `--verbose`（stderr 详细日志）和 `--quiet`（只留错误）。
- Windows 中文路径用 `pathlib`；stdout UTF-8。

### 7.2 `doctor`

```text
py -3.14 -m cn_pulse doctor [--json] [--config PATH]
```

- **不发起任何真实检索**；只读配置、环境变量、Python 版本。
- 表格列：`源 | 类型 | 状态 | 需要什么 | 备注`。
- 状态只用于静态可用性：`ready` / `needs_config` / `disabled` / `unavailable`，不是网络健康检查。
- GitHub 未设 token：`ready (anonymous 60/h)`；设了：`ready (token env set)`，绝不打印 token。
- 退出码：0（即使某源不可用）；配置语法错误 2。

### 7.3 `discover`

```text
py -3.14 -m cn_pulse discover [--days 30] [--min-topics 5] [--max-topics 10]
  [--sources juejin,v2ex,bilibili] [--out FILE] [--json] [--timeout 60]
```

- 默认输出 markdown 表格到 stdout；`--out` 同时写文件；`--json` 输出 JSON。
- 每行：`排名 | 话题 | 源数 | 条数 | 互动分合计 | 原始互动摘要 | 代表链接`。
- 只使用掘金/V2EX/B站；GitHub/RSS 不进 discover。
- 退出码：0（≥5 条）；3（<5 条，仍打印已有结果）；2（参数/配置）。

### 7.4 `topic`

```text
py -3.14 -m cn_pulse topic "<词>" [--days 30] [--limit 50]
  [--sources ...] [--out DIR] [--json] [--strict] [--no-state]
  [--state-dir DIR] [--include-seen] [--depth quick|default|deep]
  [--no-merge] [--timeout 60]
```

- 默认写 `reports\YYYY-MM-DD-<slug>.md`，stdout **只打印绝对路径**（一行）。
- slug：ASCII 字母数字保留，空格/标点转 `-`；非 ASCII 主题用 `topic-<sha1(词)[:8]>`，避免 Windows/URL 兼容问题。
- `--out` 可给目录或文件；给目录时用默认文件名；给文件时按文件写。
- `--depth` 只影响取数深度：掘金 quick/default/deep = 1/3/5 页，V2EX 10/20/40 条，B站 1/2/3 页；默认 `default`。
- `--no-merge` 只做 URL 规范化去重，不做标题聚类；用于核对合并误判，不是常规模式。
- 报告固定结构：
  1. 标题、生成时间、窗口、配置 hash（不含 token）
  2. `## 本轮新增`（只给新增计数）
  3. `## 结果`（全部簇，逐条标「新增/已见」；第二次 `new=0` 也保留全部行）
  4. `## 历史已见`（`--include-seen` 时展开标题列表；默认只给计数）
  5. `## 源状态`（六态表 + 错误原因）
  6. `## 方法`（打分/合并/去重说明）
- 退出码：0（报告写出，哪怕部分源失败）；2（参数/配置）；4（`--strict` 且有源非 `ok`）；5（写文件失败）。

### 7.5 退出码总表

| 码 | 含义 |
|---:|---|
| 0 | 命令成功；`doctor` 静态完成；`discover` ≥5；`topic` 报告已写 |
| 1 | 未预期内部异常（只给 traceback 到 stderr） |
| 2 | 参数/配置错误（未知源、空 topic、坏 TOML、Python 版本不足） |
| 3 | `discover` 不足 5 条 |
| 4 | `--strict` 且有源不是 `ok` |
| 5 | 报告写入失败 |

---

## 8. 配置

### 8.1 位置与优先级

1. `--config PATH`（最高）
2. 环境变量 `CN_PULSE_CONFIG`
3. `%APPDATA%\cn-pulse\config.toml`（Windows 默认）
4. 内置默认值（最低；零 key 也能跑）

配置文件**可以不存在**；不存在时用默认值，`doctor` 显示 `config: built-in defaults`。这样“零配置开箱”和“故障注入”都不冲突。

### 8.2 配置项（`config.example.toml`）

```toml
[general]
days = 30
timeout_s = 60
report_dir = "reports"
state_dir = "state"
user_agent = "cn-pulse/0.1 (local; contact: none)"
display_tz = "+08:00"

[sources.juejin]
enabled = true
base_url = "https://api.juejin.cn"
pages = 3              # quick=1/default=3/deep=5

[sources.v2ex]
enabled = true
search_url = "https://www.sov2ex.com/api/search"
replies_url = "https://www.v2ex.com/api/replies/show.json"
enrich_top = 3

[sources.bilibili]
enabled = true
base_url = "https://api.bilibili.com"
search_pages = 2
order = "totalrank"      # 只允许 totalrank / click；绝不用 pubdate
ranking_rid = 188
wbi_timeout_s = 5

[sources.github]
enabled = true
base_url = "https://api.github.com"
per_page = 20
token_env = "CN_PULSE_GITHUB_TOKEN"   # 只读环境变量名，不存 token

[sources.rss]
enabled = true

[[sources.rss.feeds]]
name = "36kr"
url = "https://36kr.com/feed-article"
enabled = false          # 4 个 feed × 4 种 UA 均返回 HTML/WAF；有可用 URL 再开

[[sources.rss.feeds]]
name = "infoq"
url = "https://www.infoq.cn/feed"
enabled = true

[[sources.rss.feeds]]
name = "sspai"
url = "https://sspai.com/feed"
enabled = true

[[sources.rss.feeds]]
name = "jiqizhixin"
url = ""                # 未验证到官方 URL；留空 -> doctor 显示 needs_config，不阻塞其他源
enabled = false
```

> 机器之心 RSS 的官方地址在尽调里没有给出（只写了“有 RSS”），所以默认留空并 `enabled=false`；实现阶段用 `https://www.jiqizhixin.com/rss` 探测，若 404 再从站点首页 `<link rel="alternate" type="application/rss+xml">` 找，仍找不到就保持 disabled。**不把猜测的 URL 当已可用。**

### 8.3 GitHub token

- **只从环境变量读**：`CN_PULSE_GITHUB_TOKEN`，其次 `GITHUB_TOKEN`。
- 配置里只允许 `token_env = "..."`（变量名），**不允许**写 token 值；检测到 `token` 字段直接退出码 2，并提示“请用环境变量，不要把 key 写进配置文件”。
- 未设置 token：匿名模式，`doctor` 显示 `ready (anonymous 60/h)`；GitHub 适配器只用 search 端点（10/min），避免 core 60/h。
- token 无效/过期：GitHub 返回 401 → `error`，提示“token 无效”；**不静默降级为匿名**，避免用户以为 token 生效。
- 日志/报告/JSON 永不输出 token；`doctor` 只输出 `token env set/not set`。
- `.gitignore` 包含 `config.toml`、`reports/`、`state/`、`__pycache__/`；实际配置建议放 `%APPDATA%`，不在仓库。

### 8.4 故障注入

所有 adapter 的 URL 必须从 `config.base_url` 拼，不能硬编码；这样 PRD 第 6 节第 4 条才能用一份坏配置测试。`base_url` 只对测试/自建镜像开放，默认官方地址。

---

## 9. 测试策略（PRD 第 6 节逐条）

### 9.1 测试框架

- **标准库 `unittest`**，不引 pytest；`py -3.14 -m unittest discover -s tests -v`。
- 单元测试不联网：mock `cn_pulse.http.request`，或用 `tests/fixtures/http/*.json`。
- 契约测试：本地 `http.server` 夹具（`tests/fixtures/server.py`），返回固定 JSON/RSS，覆盖 200/429/412/500/慢响应。
- CLI 测试：`subprocess` 调 `sys.executable -m cn_pulse`，临时目录隔离 `--out`/`--state`，断言 stdout/文件/退出码。
- 真实网络 smoke 不进 CI：由用户在联网机器上跑，结果写验收记录。

### 9.2 PRD 6 条逐条命令

| # | 验收 | 命令 | 期望 |
|---:|---|---|---|
| 1 | `doctor` 逐源状态、退出 0、不发起真实检索 | `py -3.14 -m cn_pulse doctor --json`；同时 `test_doctor.py` 把 `http.request` mock 成 `AssertionError` | 退出 0；JSON 有 8 个源；`http.request` 从未被调用；某源 disabled 也不整体失败 |
| 2 | `discover` ≥5 条，每条有话题/源/互动/URL，零 key/cookie | 夹具：`py -3.14 -m cn_pulse discover --config tests\fixtures\config-fixture.toml --json`；真实：`py -3.14 -m cn_pulse discover` | 退出 0；`len(topics) >= 5`；每条含 `name/sources/engagement_score_sum/url`；URL 可点 |
| 3 | `topic "真实词"` 报告路径 + ≥3 个源 + 完整 URL | `py -3.14 -m cn_pulse topic "Agent" --out .\tmp\report` | 退出 0；stdout 一行绝对路径；文件存在；`distinct(source) >= 3` 且至少 1 个 engagement 源；每行 URL 以 `http` 开头 |
| 4 | 人为失败显示 `timeout`/`error`，不是 `empty` | 见 6.4：坏 `base_url` + 慢服务器 | 报告 `juejin: error` 或 `juejin: timeout`；断言 `!= empty`；退出 0 |
| 5 | 同话题跑两次不重复（URL 规范化） | 同一临时 state 连续跑两次：`topic "Agent" --state-dir tmp/state` ×2 | 第一次 `new>0`；第二次 stdout/JSON `new=0`；报告头 `本轮新增：0 条`；所有 URL 的 `canonical_url` 在报告内唯一 |
| 6 | 红线静态检查 | `py -3.14 -m unittest tests.test_redline -v`；辅助 `rg -n "Cookies|Login Data|chrome_cookies|SESSDATA|z_c0|SUB=" cn_pulse` | 0 处浏览器 cookie 路径；`config.example.toml` 无 token 值；`doctor` 不打印 token |

### 9.3 单元测试清单

- `test_score.py`：`norm` 边界；V2EX 10 回复 vs B站 10 万播放的方向；cap 不溢出；`recency` 0/30 天边界；`cluster_score` 上限 110。
- `test_merge.py`：同 URL、同标题 14 天、相似 0.70/10 天、时间超窗不合并、CJK 二元组、空标题不合并、union-find 链式。
- `test_rss.py`：RSS 2.0 / Atom、RFC822/ISO 时间、HTML 剥除、坏 XML -> `error`、空 feed -> `empty`。
- `test_state.py`：`ok/empty/timeout/rate-limited/skipped/error` 六态；partial；JSON 账本原子写；坏账本恢复。
- `test_cli.py`：三命令参数、stdout 只有路径/表格、退出码 0/2/3/4/5。
- `test_redline.py`：禁止字符串、配置无 key、token 不输出。

### 9.4 真实网络 smoke（用户验收时跑）

```powershell
py -3.14 -m cn_pulse doctor
py -3.14 -m cn_pulse discover
py -3.14 -m cn_pulse topic "Agent"
```

记录每源状态；若 B站/GitHub 因网络/限流失败，按第 6 节状态解释，不把失败当“没搜到”。真实网络结果**不算 CI 通过**。

---

## 10. 风险与退路

| 风险 | 触发/检测 | 退路 | 用户看到 |
|---|---|---|---|
| B站 WBI 签名变更 | 搜索返回 412/-352，或 `w_rid` 校验失败 | ① 重新取 `nav` 的 `wbi_img` 并重签一次；② 仍失败则整源 `error`，提示“B站签名失效，适配器需更新”；③ 配置可 `enabled=false`；④ 不用登录 cookie | `rate-limited` 或 `error`；其他源继续 |
| B站访客 buvid 拿不到 | `finger/spi` 失败 / 首页无 Set-Cookie | 仍尝试不带 buvid 的搜索；若 412 则 `error`；不读浏览器 cookie、不用 SESSDATA | `error`，原因写明“访客会话初始化失败” |
| V2EX 限流（120 vs 600 口径不明） | 429 / 403 rate 文本 | 按保守 120/h 做：每次 1 次搜索 + 最多 3 次回复富化；搜索成功但富化失败 -> `ok + warning`；搜索失败 -> `rate-limited` | `rate-limited` 或 `ok (partial)` |
| 掘金无日期过滤 | `ctime` 本地筛选；页内日期混 | 默认 3 页、`--depth deep` 5 页；整页都早于窗口才停；不够就 `empty` 并提示“可加 --depth deep”；不伪造结果 | `empty` + note，或较少条目 |
| GitHub 匿名 60/h | 403 + `X-RateLimit-Remaining: 0`，或 429 | 只用 search 端点（10/min）；撞限立即 `rate-limited`；token 走环境变量提到 5000/h；token 无效 -> `error`，不静默匿名 | `rate-limited` / `error` |
| GitHub“中文圈”圈不准 | 关键词/语言近似 | 接受漏；报告标注“GitHub 不是中文分区，结果按关键词近似”；不承诺全覆盖 | 报告 note |
| RSS 地址变化/机器之心无 URL | 404 / 解析失败 / 空 URL | 每个 feed 独立状态；一个坏 feed 不拖垮其他；机器之心先探测 `https://www.jiqizhixin.com/rss`，失败找首页 alternate，仍失败保持 disabled | run 时 `error` / `skipped`；doctor 显示 `needs_config` |
| 标题合并误判 | 两个不同事件被并成一簇 | 阈值 0.70 + 10 天；同 URL 强合并；报告保留所有原始链接，人工可核对；提供 `--no-merge` 只做 URL 去重（调试用） | 簇内多链接，可点开判断 |
| “在涨”没有历史 | v0 无快照 | 用近 7 天占比做近期加权，**明确写“近 30 天近期热度，不是同比增速”**；不伪造周环比 | 报告方法段写明 |
| Windows 中文乱码 | 默认 GBK 控制台 | 启动时 UTF-8 reconfigure；文件显式 `encoding="utf-8"`；报告 `\n` | 无乱码 |
| Python 版本不足 | `<3.11` 无 `tomllib` | `doctor` 显示 `unavailable`；命令退出 2；提示用 3.14.3 | 明确错误 |
| XML 实体攻击/超大响应 | RSS 坏 XML / 超大 body | 拒绝 `<!DOCTYPE`/`<!ENTITY`；响应上限 2 MB（RSS）/5 MB（JSON）；超限 `error` | `error`，不影响其他源 |
| 并发/重复运行 | 两个 `topic` 同时写 state/report | state 原子写（临时文件 + `os.replace`）；报告文件名带 slug，冲突时加 `-2`；v0 不做跨进程锁，文档标注“单用户顺序运行” | 文件不损坏；极端并发可能后写覆盖 |

---

## 11. 工作量拆解（按模块、按顺序）

估算按“能跑 + 有测试”算，不含 UI；单位：行（Python，含空行/注释）。

| 顺序 | 模块 | 估算行数 | 说明 |
|---:|---|---:|---|
| 0 | **B站 WBI spike** | 80–120 | 先写一个一次性脚本/单测验证 WBI + buvid；不通就早停，别等架构搭完才发现 |
| 1 | `models.py` + `config.py` + `timewin.py` | 180–240 | 数据结构、TOML、时间窗口、UTC+8 |
| 2 | `http.py` | 120–160 | urllib、UA、超时、重试、CookieJar、响应上限、错误分类 |
| 3 | `adapters/juejin.py` | 140–180 | 搜索分页、`ctime` 过滤、字段映射 |
| 4 | `adapters/v2ex.py` | 150–200 | SOV2EX + top 3 回复富化、限流 |
| 5 | `score.py` + `merge.py` | 260–340 | 公式、URL 归一、CJK 相似度、union-find |
| 6 | `render.py` + `cli.py` + `doctor.py` | 350–450 | 报告、三命令、退出码、UTF-8 |
| 7 | `adapters/bilibili.py` | 250–320 | WBI、访客 buvid、搜索、ranking、字段映射 |
| 8 | `adapters/github.py` | 150–200 | repo/issue search、rate-limit、token env |
| 9 | `adapters/rss.py` | 120–170 | RSS/Atom、4 feed、XML 安全 |
| 10 | `discover.py` + `state.py` | 220–300 | 热榜/种子、标签聚合、话题命名、去重账本 |
| 11 | `tests/` | 450–600 | 单元 + 夹具 + CLI + 红线 |
| 12 | 真实网络调试/收尾 | 100–150 | B站/GitHub/RSS 真实响应修正 |

合计约 **2,500–3,400 行**（含测试），**3.5–4.5 个工作日**。调研文档估的 2.5–3 天偏乐观，主要差在 B站 WBI、跨源合并测试、去重账本和 6 条验收的夹具。

### 最容易翻车的三步

1. **B站 WBI + 访客 buvid（最高）**：非官方契约，签名/风控随时变；必须 day 0 spike，失败就保留 `error` 降级，不要把整个项目卡死。
2. **跨源标题合并（第二）**：CJK 相似度阈值太松会误并不同事件，太紧会漏跨源；用固定夹具 + 真实样本各跑一遍，报告保留原始链接兜底。
3. **V2EX 限流/回复富化（第三）**：搜索成功但富化失败要 `ok+warning`，不能把已有结果丢掉；预算按 120/h 保守值做。

---

## 12. 未验证清单（实现前/实现中逐条验）

1. B站 WBI 签名与访客 buvid 在 2026-12 是否仍有效；`finger/spi` / `nav` 的返回形状。
2. B站 `ranking/v2?rid=188` 是否仍是科技区排行、是否要 WBI/buvid。
3. V2EX `topics/hot.json` 是否仍可用、字段是否含 `replies/created`。
4. V2EX 回复接口到底是 120 次/时还是 600 次/时；按 120 保守。
5. 掘金搜索的 QPS 限制；3 页/5 页是否会被风控。
6. GitHub issue search 的 `reactions.total_count` 是否在当前 API 版本直接返回；`sort=comments` 是否可用。
7. GitHub “中文圈”关键词/语言近似能否稳定圈出；接受漏。
8. 机器之心 RSS 的真实 URL；36氪 4 个 feed 的实际可用性。
9. 中文/英文技术词在 V2EX/掘金/B站的覆盖差异；v0 以中文关键词为主，AI/Agent/Rust 等英文词也接受，但覆盖未验证。
10. 评分 cap 是否符合真实分布；跑两周后按 P95 重标。
11. 标题相似度 0.70/10 天在真实样本上的误合并率；需要用 30–50 条人工标注校准。
12. Python 3.14.3 上 `tomllib`/`urllib`/`ElementTree` 的实际行为（预期可用，但未在本轮跑过真实网络）。

### 验证命令（方案阶段不执行，实现时执行）

```powershell
py -3.14 --version
py -3.14 -m cn_pulse doctor
py -3.14 -m unittest discover -s tests -v
```

- B站：实现时先跑一次性 `wbi` 单测 + 真实 `topic "Agent" --sources bilibili`；412/-352 就记 `rate-limited`，签名异常记 `error`。
- V2EX：`topic "Agent" --sources v2ex` 连跑 2 次，观察 429 与 `X-RateLimit-*`。
- 掘金：`topic "Agent" --sources juejin --depth deep` 翻 5 页，记录耗时与 `ctime` 分布。
- GitHub：`curl -sS -D - https://api.github.com/rate_limit` 看 `remaining`；再跑 `topic "Agent" --sources github`。
- RSS：逐个 `curl -sS -o NUL -w "%{http_code}" <feed>`；机器之心先试 `https://www.jiqizhixin.com/rss`，404 就查首页 alternate。

---

## 13. 方案阶段边界（W19 v0 收口）

- 本文件原为方案稿；W19 已实现 `doctor` / `discover` / `topic`、掘金 / V2EX / RSS / B站 / GitHub 适配器、打分 / 合并 / 报告 / state，见 `PROGRESS.md`。
- B站/GitHub 已从 `skipped` 变为可用；36氪因 4 个 feed 都是 HTML/WAF 默认 `disabled`，doctor 写明原因，不伪装成 ok/empty。
- 实现没有引入第三方依赖；配置示例不含 token 值；没有 commit。

---

## 14. B站 spike 结论（2026-12-07，W19 实现落地）

> spike 脚本/证据：`spike/bilibili_wbi_probe.py`、`spike/SPIKE-BILIBILI.md`、本地临时证据目录（未入库）。
> W19 已按这些结论实现 `cn_pulse/adapters/bilibili.py`，不是“下一轮”了。

- **`order=pubdate` 不能当热度**：spike 第一次用 `pubdate` 时 20 条几乎都是 0–1 播放的新投稿；换 `order=totalrank` 才拿到 2 万–202 万播放的条目。B站适配器将来用 `totalrank` 或 `click`。
- **短 UA 是软拒绝**：同一搜索 URL、同一 `wts/w_rid`，完整 UA 返回 5 条；短 UA `cn-pulse-spike/0.1` 返回 HTTP 200 + `code=0`，但 `data` 只有 `v_voucher`、`result=0`。**成功判定必须看有没有真实条目，不能只看 HTTP 状态/`code`。** 只有 `v_voucher` 要标 `rate-limited` 或 `error`，绝不能标 `empty`。
- **`rid=188` 是科技区不是开发者区**：spike 排行里混有硬件、游戏、影视团建等泛科技内容；将来 `discover` 不能直接全收，要按标签/关键词过滤，或换成更窄的科技分区。
- **搜索有噪声**：结果里会混入不带 `bvid` 的课程/广告（如 `cheese/play/...`）；适配器要过滤 `bvid` 为空或 URL 不是 `/video/` 的条目，或标记为课程、不计入视频热度。
- **本次实测**：`finger/spi` 拿到匿名 buvid3/buvid4；`nav` 返回 `-101` 但 `wbi_img` 可用；`w_rid` 被接受；搜索 20 条、排行 97 条；6 请求/1.27s，无 412/-352。**短期能通，不等于长期稳定；B站仍按可选源 + `rate-limited`/`error` 降级。**
- W19/W21 `doctor` 里 B站/GitHub 已变为 `ok/ready`；36氪因 4 个 feed 均返回 HTML/WAF 默认 `skipped/disabled`，不是永久不可用。
- **W21 返工补充**：排行候选不能只看标题/标签；逐条请求 `x/web-interface/view` 取 `desc`，硬黑名单（游戏/卡牌/硬件/显卡/CPU/装机/笔记本评测/影视/短剧…）优先于任何「开发/模型」词。`desc` 缺失的候选不纳入；`BV1scZpY9EHr`（游戏卡牌）和 `BV1W5fAYTEMk`（AMD 笔记本）已加回归测试。
