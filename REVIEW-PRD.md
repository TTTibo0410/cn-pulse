# REVIEW-PRD · cn-pulse v0（方案阶段挑刺）

> 日期：2026-12-07 · 审查：验收 · 只读（未改 PRD / DECISIONS / 代码，未 commit）
> 依据：`PRD.md`、外部调研文档（未随仓库发布）；同时读了 `DECISIONS.md`（0:38 版），用来区分「PRD 漏洞」和「方案已补但 PRD 没引用」。DECISIONS 不是本轮要审的对象，只在需要时作证据。
> 结论先行：PRD 的源、三命令、六条验收骨架是清楚的，但 **红线段自相矛盾**、**§6 多条无法只靠命令判定**、**打分/合并没有验收**、**源可行性没有开工门槛**。这 4 条不补，实现完会出现「能跑但没法验收」或「验收过了但核心没做」。

## 1. 问题表（主表）

| # | 问题 | 严重度 | 依据 | 建议怎么改 |
|---:|---|---|---|---|
| 1 | **红线自相矛盾**：PRD §6.2 要求 discover「零 API key、零 cookie」，但 §5 的 B站取数明确要「访客 buvid」，GitHub 又写「token 可选」。按 PRD 字面，B站用了 buvid 就是违约；不用 B站，discover 的 5 条又少一个源。实现者「顺手」加 `SESSDATA`/浏览器 cookie 算不算违约，PRD 没有判据。 | **阻断** | PRD.md:34「不读浏览器 cookie、不存登录态」、:46 B站「访客 buvid」、:47 GitHub「token 可选」、:53「零 API key、零 cookie」；DECISIONS.md:61-67 已把「零 cookie」重新定义为「不读/不存用户登录 cookie，允许进程内匿名访客 buvid」，并备注「如果主管家收紧到连匿名访客标识也不允许，B站改 disabled」。 | 在 PRD 加一小节「红线实现规则」，逐字写死：①零 cookie = 不读/不存用户登录 cookie 和浏览器 profile；允许进程内匿名 `buvid3/buvid4`，不落盘、不进配置/报告；②零 key = 不要求 key；GitHub token 只从环境变量 `CN_PULSE_GITHUB_TOKEN`/`GITHUB_TOKEN` 读，配置文件不得出现 token 值，验收在 env 清空下跑；③禁止 `SESSDATA`/`z_c0`/`SUB`/`Login Data`/`chrome_cookies`，违者按红线处理；④如果连匿名 buvid 也不允许，B站默认 disabled，并先补「discover 少一个源时怎么达到 5 条」的规则（见 #4）。 |
| 2 | **PRD §6 六条验收里，至少 4 条不能只靠命令+输出+退出码判定，或者能被钻空子**：①#1「不得发起真实检索」无法从 CLI 输出观察；②#3「≥3 个不同源」可以被 3 个 RSS 源满足（RSS 无互动数），与「真实互动数」目标冲突；③#4 只给「例如把 base URL 指向不可路由地址」，没有故障注入命令，V2EX/RSS 也没有单一 base_url；④#5「第二次不产生重复条目」没定义是「同一份报告 URL 唯一」还是「跨运行 state 新增 0」；⑤#6 只给示例词，没给扫描范围/allowlist，`CookieJar`/`buvid`/`token_env` 会误报或漏报；⑥#2「可点开的 URL」「话题名」「互动数」都没定义。 | **严重** | PRD.md:52-57 全文；DECISIONS.md:461-509 已给 #4 的坏 `base_url` 夹具、:681-690 已给 §6 六条命令，但 PRD 没有引用；:408/547 discover 只认掘金/V2EX/B站；:687 #3 只测 `distinct(source)>=3`，没有要求互动源。 | 把 §6 重写为「命令 + 期望输出 + 退出码」六行，引用 DECISIONS §6.4/§9.2 的夹具，并补硬条件：#3 至少 1 个互动源（掘金/V2EX/B站/GitHub），否则纯 RSS 3 源不算通过；#4 写成 `topic "Agent" --config tests\fixtures\config-broken-juejin.toml`，断言 `## 源状态` 中掘金为 `error`、不为 `empty`、退出 0；#5 写明用 `--state-dir` 跑两次，第二次 `new=0`；#6 写成 `py -3.14 -m unittest tests.test_redline` + 明确 denylist/allowlist；#1 用 `doctor --json` + `http.request` mock/断网断言，不能只看退出码。 |
| 3 | **打分与跨源合并没有验收**：PRD §3.2/§3.3/§3.4 只有「按互动量排序」「标题相似度 + 链接域名归一」，§6 没有一条测排序或合并；§6.5 只测「URL 规范化去重」。结果：一个只做 URL 去重、完全不做标题聚类/不做打分的实现，可以过 §6。 | **严重** | PRD.md:26-28（discover/排序/合并）、:55-56（验收 4/5）；DECISIONS.md:250-315 已有 log1p/cap/权重/recency/cross bonus 公式，:317-388 已有 URL 规范化/0.70/10 天/14 天/union-find，:694-695 有单元测试清单——但 PRD 的验收没有接上。 | 在 PRD §6 加 3 条可执行验收（公式仍放 DECISIONS，不搬进 PRD）：①**打分**：固定夹具中同源 A/B 两条（一条 100 互动、一条 10 互动），断言 A 在 B 前；跨源簇分数包含 +3/源、上限 110；RSS `score=0` 且不进热度排序。②**合并**：同 URL 不同源 → 1 簇且 `sources=2`；标题相似 ≥0.70 且 ≤10 天 → 1 簇；相似但 >10 天 → 2 簇；不同标题 → 2 簇；`--no-merge` 只做 URL 去重。③**稳定排序**：同一夹具跑两次/并行完成顺序不同，输出顺序一致（`cluster_score` 降序 → `latest_at` 降序 → `canonical_url` 升序）。开发写 fixture/单测，主管家把命令写进 PRD，验收跑。不要要求 PRD 写死浮点公式，只断言方向和簇数。 |
| 4 | **源可行性没有开工门槛**：B站 WBI/412、V2EX 120 vs 600、机器之心 RSS 无 URL、36氪 4 个 feed 未抓、GitHub 中文圈近似、所有互动数未端到端——这些尽调已列为「未验证」，但 PRD 的 §6.2/§6.3 直接假设「能拿到 ≥5 条 / ≥3 源」。实现完才发现 B站拿不到、机器之心没 URL，就会卡在验收。 | **严重** | 尽调:76/79/86（B站/V2EX/GitHub 的公开路径与限制）、:144-157（12 条未验证清单，其中 #3/#4/#5/#8/#9/#10/#12 在 v0 范围内）；PRD.md:46-48/53-54 直接把它们当可用源；DECISIONS.md:739-751 已把 B站 WBI spike 放第 0 步、:763-790 有 12 条验证命令，但 PRD 没有「源探测通过才进入实现/验收」的门槛。 | 开工前加一道 **source probe gate**（各源一次性真实探测，记录状态/字段/限流）：①B站：`wbi` + buvid + `topic "Agent" --sources bilibili`；412/-352 → `rate-limited`，签名异常 → `error`，不可用则 B站 disabled。②V2EX：连跑 2 次看 `429`/`X-RateLimit-*`，按 120/h 保守。③机器之心：先探 `https://www.jiqizhixin.com/rss`，再找首页 `<link rel="alternate">`；仍无 URL 就 disabled，PRD 把「4 个 RSS」改成「3 个已验证 RSS + 机器之心 best effort」。④36氪：逐个探 4 个 feed，选可用的。⑤GitHub：`/rate_limit` + 中文关键词样本，接受漏。⑥定义**最小源集**：例如「掘金 + V2EX + 至少 1 个 B站/GitHub/RSS」；若 B站/GitHub 都不可用，discover 是否还能 ≥5、topic 是否还能 ≥3，PRD 要先写清退出码/降级，而不是到时再吵。探测结果写进验收记录。 |
| 5 | **状态枚举三套口径**：§3.5 只有 `ok/empty/timeout/rate-limited/skipped`，§6.4 又要求 `error`，§7 又说 B站签名失败降级为 `unconfigured`；DECISIONS 实际是六态（加 `error`），doctor 又是另一套 `ready/needs_config/disabled/unavailable`。验收时「该显示什么状态」没有唯一答案。 | 一般 | PRD.md:29、:55、:63；DECISIONS.md:415-433（六态）、:526-536（doctor 四态）。 | PRD §3.5 补 `error`；把 `unconfigured` 统一映射为 `skipped` 或 `error`（B站签名失败建议 `error`）；明确 doctor 的 `ready/needs_config/disabled/unavailable` 是**静态可用性**，与运行态六态分开；§6.1 断言 doctor JSON 里 8 个源都在。 |
| 6 | **discover 的边界没定死**：§3.2 说 5–10 条，§6.2 只验 ≥5，没验 ≤10；「话题名」没有定义；「可点开的 URL」没说是 http(s) 语法有效还是必须 200。一个输出 50 条、话题名是随机串、URL 是 `javascript:` 的实现也能过。 | 一般 | PRD.md:26、:53；DECISIONS.md:541-548（discover 输出字段/退出码）。 | §6.2 加 `5 <= n <= 10`；URL 必须 `http(s)://` 开头（「可点开」= 语法可点，不要求 200，200 放真实 smoke）；字段 schema 固定为 `name/sources/engagement_score_sum/url`；话题名至少有 2 个字/非纯数字，或明确允许 fallback 标题。 |
| 7 | **「互动数合计」「按互动量排序」与方案里的归一化分数不是一回事**：PRD 让读者以为是原始赞/评/播放相加；DECISIONS §4 明确原始计数不能直接跨源相加，实际用 0–100 `raw_score`×recency 和跨源 bonus。验收时按哪个断言没定义。 | 一般 | PRD.md:26-28；DECISIONS.md:250-315（公式/量纲）、:300（报告同时给「互动分合计」和原始 `metrics_raw`）。 | PRD 把「互动数合计」改成「互动分合计（0–100）+ 原始互动摘要」；排序明确写「按 `cluster_score`（含 recency 和跨源 +3/源，上限 110），不是原始计数相加」；原始赞/评/播放只作证据，不参与主排序。 |
| 8 | **GitHub 有真实互动数，却被 discover 排除，§3.2 没解释**：§3.2 说「只从带真实互动数的源里选（掘金 / V2EX / B站）」，但 §5 的 GitHub 也有 star/reactions/comments；§4:38 只解释了「不做 GitHub 中文圈精确圈定」，没有把「所以不进 discover」连起来。验收时无法判断 GitHub 该不该出现在 discover。 | 一般 | PRD.md:26（只列三个）、:38（不做精确圈定）、:47（GitHub star/reactions/comments）；尽调:86/103；DECISIONS.md:408、:547（明确 GitHub 不进 discover）。 | 在 §3.2 补一句理由：「GitHub 不进 discover，因为没有官方中文分区、repo/issue 不是话题级，v0 只用于 topic 的补充证据」；或者把 GitHub 加入 discover 但标「关键词近似、会漏」。不要只留一个不完整的括号。 |
| 9 | **doctor 的验收没有「逐源」断言**：§6.1 只要求退出 0、不因某源失败整体失败；没有要求 8 个源都出现、每个源的状态字段是什么。一个只打印 `ok` 就退出的 doctor 也能过。 | 一般 | PRD.md:25、:52；DECISIONS.md:526-536（表格列/状态）、:685（JSON 8 个源）。 | §6.1 加：`doctor --json` 的 `sources` 长度=8，每项含 `name/type/status/needs`，`status ∈ {ready,needs_config,disabled,unavailable}`；「不发起真实检索」用 `http.request` mock 为 `AssertionError` 的单测证明（CLI 输出本身证明不了）。 |
| 10 | **退出码/`--strict` 没有进 PRD**：§6.3 说 topic 产出文件、§6.4 说源失败显示 timeout/error，但没说源失败时 topic 的退出码是 0 还是 4；DECISIONS 有 0/2/3/4/5 和 `--strict`，PRD 没引用。验收时「退出码 0」和「有源失败」会打架。 | 一般 | PRD.md:52-57；DECISIONS.md:570、:572-581（退出码表）、:580（`--strict` 4）。 | §6 加一行退出码约定：topic 报告写出即 0（哪怕部分源失败）；`--strict` 且有源非 `ok` 才 4；discover <5 为 3；配置/参数 2；写文件失败 5。或明确「验收按 DECISIONS §7.5」。 |
| 11 | **topic 的「≥3 个不同源」在源故障/限流下没有前置条件**：§6.3 用真实网络跑，B站/GitHub/V2EX 任一限流都可能让实际源数 <3；PRD 没有「全源健康」前置或固定夹具，验收会 flaky。 | 一般 | PRD.md:54；DECISIONS.md:548（discover <5 退出 3）、:687（topic 真实网络 + `distinct(source)>=3`）、:709（真实 smoke 不算 CI）。 | 主验收用**夹具配置**跑（固定 JSON/RSS，源数可控），真实网络 smoke 单独记为「环境相关，不作为硬验收」；或者明确「≥3 源」只在全源 `ok` 时要求，源失败时按降级状态验收。配合 #4 的最小源集。 |
| 12 | **「4 个 RSS」与实际可交付不一致**：PRD §5 写 36氪/InfoQ/少数派/机器之心 4 个 RSS；尽调 #8 说机器之心 RSS 的 URL 没给出；DECISIONS 默认把机器之心 `enabled=false`、URL 留空。v0 实际只有 3 个 RSS 可用，PRD 的「4 个」是未兑现的承诺。 | 一般 | PRD.md:48；尽调:153（#8 机器之心 URL 未给出）、:154（#9 36氪 4 feed 未逐抓）；DECISIONS.md:648-654（默认空 URL/disabled）。 | PRD 改成「v0 交付 3 个已验证 RSS（36氪/InfoQ/少数派）+ 机器之心 best effort（URL 探测到就启用，否则 disabled，不阻塞）」；36氪明确用 `feed-article`（或探测后选一个），不要写「4 个 RSS 都可交付」。 |

## 2. PRD §6 六条逐条：能不能只靠命令 + 输出 + 退出码判定

| # | PRD 原文（摘要） | 判定 | 缺什么 / 具体补法 |
|---:|---|---|---|
| 1 | `doctor` 逐源状态、退出 0；不得发起真实检索；不得因某源不可用整体失败。 | **部分不能** | 退出 0 / 逐源状态可以；「不得发起真实检索」是负向断言，CLI 输出证明不了。补：`doctor --json` 断言 8 源 schema + `test_doctor.py` 把 `http.request` mock 成 `AssertionError`（DECISIONS §9.2 #1 已有，PRD 没引用）。 |
| 2 | `discover` 零 key/零 cookie，≥5 条，每条含话题/源/互动数/可点 URL，退出 0。 | **部分不能** | ≥5/字段/退出 0 可以；「零 cookie」与 B站 buvid 冲突（见 #1），「可点 URL」未定义，话题名/互动数口径未定，5–10 上限没验。补：env 清空跑、URL `http(s)`、字段 schema、`5<=n<=10`、B站 buvid 的白名单。 |
| 3 | `topic "<真实词>"` 产出报告文件（stdout 路径），含 ≥3 个不同源，每条有完整 URL，退出 0。 | **部分不能** | 路径/文件/源数/URL/退出码可以；但 ≥3 源可被 3 个 RSS 满足（无互动），「按互动量排序」没测，真实网络源故障会 flaky。补：至少 1 个互动源、固定夹具、排序断言、源失败前置。 |
| 4 | 人为让某源失败，报告显示 `timeout` 或 `error`，不能算 `empty`。 | **不能（按 PRD 原文）** | 「例如把 base URL 指向不可路由地址」不是命令；V2EX 用 `search_url`、RSS 用 feed URL，没有统一 `base_url`；报告里「显示」在哪个字段/表格没定义。补：`topic "Agent" --config tests\fixtures\config-broken-juejin.toml`（DECISIONS §6.4），断言 `## 源状态` 掘金=`error`、≠`empty`、退出 0；再加慢服务器夹具测 `timeout`。 |
| 5 | 同一话题连续跑两次，第二次不产生重复条目（按 URL 规范化去重）。 | **不能（按 PRD 原文）** | 没定义「第二次」是同一份报告 URL 唯一，还是跨运行 state/seen 新增 0；没定义 state 文件/位置/是否允许。补：明确用 `--state-dir` 连跑两次，第二次 `new=0`；或改成「同一输入两次输出 URL 集合一致」。DECISIONS §7.4/§9.2 #5 已按 `new=0` 设计，PRD 要引用/写死。 |
| 6 | 代码里搜不到浏览器 cookie 路径读取；配置文件不含任何 key。 | **不能（按 PRD 原文）** | 只给 `Cookies/Login Data/chrome_cookies` 之类示例，没给扫描范围/allowlist；B站合法 `CookieJar`/`buvid` 会误报，`token_env` 变量名 vs token 赋值会混淆。补：`test_redline` + `rg` 明确 denylist（`SESSDATA|z_c0|SUB=|Login Data|chrome_cookies`）+ allowlist（`http.cookiejar`/`buvid3/4` 仅内存）；扫 `cn_pulse/` + `config.example.toml`；验收在 env 清空下跑、`doctor` 不打印 token。 |

## 3. 范围与验收的冲突（逐条）

1. **discover 只选互动源 vs RSS**：PRD §3.2 已把 RSS 排除，这一条本身不矛盾；矛盾在 §6.3 的「≥3 个不同源」没有排除 RSS——3 个 RSS 就能过，和「真实互动数」目标冲突。见主表 #2。
2. **≥3 源 vs 限流/故障**：B站 412、V2EX 429、GitHub 60/h 都可能让实际源数 <3；PRD 没有「全源健康」前置或夹具。见主表 #2/#11。
3. **5–10 条 vs ≥5**：§6.2 只验下限，没有上限；「话题名」无定义。见主表 #6。
4. **4 个 RSS vs 机器之心无 URL**：§5 写 4 个，尽调 #8 说机器之心 URL 未给出，方案默认 disabled。见主表 #12。
5. **状态枚举**：§3.5 五种 vs §6.4 `error` vs §7 `unconfigured`；方案六态 + doctor 四态。见主表 #5。
6. **「互动数合计」vs 归一化分数**：PRD 像原始计数相加，方案明确不能跨源直接相加。见主表 #7。
7. **「按互动量排序」vs `cluster_score`**：方案里含 recency 和跨源 bonus，PRD 没有写；验收按哪个没定义。见主表 #7。
8. **GitHub 有互动但被 discover 排除**：PRD §3.2 括号只列三个源；§4:38 有「不做精确圈定」的原则，但没解释「所以不进 discover」。见主表 #8。

## 4. 尽调「未验证清单」12 条的处置

| # | 未验证项（尽调原话/摘要） | v0 是否用到 | 必须在方案阶段定死什么 | 建议验证方式 / 退路 |
|---:|---|---|---|---|
| 1 | 微博移动端匿名是否仍 `ok=-100` | 否（v0 明确不碰微博） | 不需要 | — |
| 2 | 知乎匿名 `search_v3` 是否仍 400/403 | 否（v0 明确不碰知乎） | 不需要 | — |
| 3 | B站 WBI 签名 2026-12 是否仍有效 | 是 | 必须先 spike；失败时状态是 `error` 还是 `rate-limited`，B站能否 disabled 而不拖垮 discover 5 条 | 开工第 0 步一次性 WBI+buvid 脚本；`topic "Agent" --sources bilibili`；412/-352 → `rate-limited`，签名异常 → `error`；不可用则 disabled，并确认 discover 仍能从掘金/V2EX 凑 5 条 |
| 4 | 掘金搜索限流/QPS（源码只写 20 条/页） | 是 | 3/5 页是否会触发风控；`rate-limited` 的判定 | `--depth deep` 翻 5 页记录耗时/状态；撞限 → `rate-limited`，降 `--depth` |
| 5 | V2EX 120 次/时 还是 600 | 是 | 按保守 120 做；429/403 的判据 | 连跑 2 次 `--sources v2ex`，看 `429`/`X-RateLimit-*`；搜索成功富化失败 → `ok+warning` |
| 6 | SegmentFault 是否仍无公开 API | 否（不在 v0 源表） | 不需要 | — |
| 7 | CSDN 匿名搜索稳定性 | 否（不在 v0 源表） | 不需要 | — |
| 8 | 机器之心 RSS 的具体 URL | **是（PRD 列为 4 RSS 之一）** | 要么定死 URL，要么 PRD 改成「3 RSS + 机器之心 best effort/disabled」 | 先探 `https://www.jiqizhixin.com/rss`，再查首页 `<link rel="alternate" type="application/rss+xml">`；仍无则 disabled，不阻塞其他源 |
| 9 | 36氪 4 个 RSS 实际可用性 | 是 | 选哪个 feed（`feed-article` 还是别的） | 逐个 `curl`/适配器探 4 个；选可用的；全坏 → `error`/disabled |
| 10 | GitHub「中文圈」能否用关键词/语言稳定圈定 | 是 | 查询词/language 口径；接受漏的边界 | 真实 `search/issues` 样本；报告标「不是中文分区、关键词近似」；不承诺全覆盖 |
| 11 | 第三方 dataxapi/ScrapeCreators/TikHub 实时可用性/价格 | 否（v0 不买第三方） | 不需要 | — |
| 12 | 所有「互动数」未做端到端抓取验证 | **是（discover/topic 的根基）** | 每个源的互动字段是否真的能拿到；拿不到时该源是否 disabled | 开工前每源一次真实 `topic`/`discover` probe，记录字段；拿不到就 disabled，PRD 的最小源集要能兜底 |

> 结论：12 条里 v0 真正要现在定死的是 **#3、#4、#5、#8、#9、#10、#12**；#1/#2/#6/#7/#11 是 v0 明确不做的源，不需要为它们加验证。

## 5. 打分与合并：该由谁补、补到什么程度

**先说事实**：PRD 确实只写了「按互动量排序」「标题相似度 + 链接域名归一」，没有公式/阈值；但 `DECISIONS.md` §4-§5 已经给了比较完整的公式（log1p、逐源 cap/权重、recency、跨源 +3/源上限 110；URL 规范化、标题 Jaccard ≥0.70、10 天/14 天、union-find、300 条上限），§9.3 也有 `test_score.py`/`test_merge.py` 清单。所以这不是「完全没有公式」，而是 **「公式在方案里，PRD 的验收没接上」**。

**算不算「没有验收标准就开工」**：**算半个**。如果只看 PRD §6，一个只做 URL 去重、不做标题聚类、不实现打分的实现可以过全部 6 条；这等于核心功能没有验收。可以开工，但必须先把验收接上，否则「跨源合并/按互动排序」这两条卖点无法对账。

**该由谁补**：
- **开发**：在 DECISIONS §9.3 把公式变成固定夹具/单测（`test_score.py`、`test_merge.py`），给出 1 个 golden report；公式的浮点细节留在 DECISIONS，不搬进 PRD。
- **主管家**：在 PRD §6 加 3 条验收（打分、合并、稳定排序），引用 DECISIONS §4/§5 和测试命令；不要求 PRD 重写公式。
- **验收**：用固定夹具跑，断言「方向/簇数/源数/顺序」，不断言精确分数（除非有 golden）。

**补到什么程度（最小可验收集）**：
1. **打分**：同源两条（100 vs 10 互动）→ 前者在前；跨源簇有 +3/源、上限 110；RSS `score=0` 且不进热度排序；报告同时有「互动分合计（0–100）」和原始 `metrics_raw`。
2. **合并**：同 URL 不同源 → 1 簇 `sources=2`；标题相似 ≥0.70 且 ≤10 天 → 1 簇；相似但 >10 天 → 2 簇；不同标题 → 2 簇；`--no-merge` 只做 URL 去重。
3. **稳定排序**：同一夹具跑两次/并行完成顺序不同，输出顺序一致（`cluster_score` 降序 → `latest_at` 降序 → `canonical_url` 升序）。
4. **误合并兜底**：报告保留簇内所有原始链接，`--no-merge` 可用于人工核对；0.70/10 天在真实样本上的误合并率作为实现期校准项（尽调 #11），不作为 v0 开工门槛。

## 6. 红线：B站 412、GitHub 限流，实现「顺手」加 cookie/token 算不算违约

**按当前 PRD 字面，算。** PRD §6.2 写的是「零 API key、零 cookie」，§4 写「不读浏览器 cookie、不存登录态」。B站公开搜索要访客 `buvid`，它虽然不是登录态，但也是 cookie；如果实现里出现 `CookieJar`/`buvid`，验收按字面可以判违约。反过来，如果不允许 buvid，B站基本不可用，discover 的 5 条就少一个源——这是 PRD 自己没定义清楚，不是实现者的问题。

**按 DECISIONS 的口径，不算**：DECISIONS §1 把「零 cookie」定义为「不读、不存任何用户登录 cookie」，允许进程内匿名 `buvid3/buvid4`，不落盘、不读浏览器、不代表用户身份；并明确禁止 `SESSDATA`/`z_c0`/`SUB`/`Login Data`/`chrome_cookies`。这个口径是合理的，但 **PRD 必须把它写进去**，否则验收只能按字面判。

**具体判定规则（建议照抄进 PRD）**：
- **允许**：B站匿名访客 `buvid3/buvid4`；进程内 `http.cookiejar.CookieJar`；不落盘、不进配置/报告；GitHub token 只从环境变量 `CN_PULSE_GITHUB_TOKEN`/`GITHUB_TOKEN` 读，不写配置文件。
- **禁止**：`SESSDATA`、`z_c0`、`SUB`、浏览器 profile/`Cookies`/`Login Data`/`chrome_cookies`、扫码登录、把 token 写进 `config.toml`/报告/日志。
- **B站 412/-352**：`rate-limited` 或 `error`；绝不为了绕过 412 加 `SESSDATA`/浏览器 cookie；WBI 失效 → `error`，B站 disabled，不静默。
- **GitHub 60/h**：`rate-limited` 是合法结果，不是失败；不要为了「让报告好看」偷偷加 token/代理/多 IP；token 只能是用户显式提供的 env，验收在 env 清空下跑。
- **如果主管家要更严**：连匿名 buvid 也不允许 → B站 `enabled=false`/`skipped`，并在 PRD 先定义「discover 少一个源时如何达到 5 条」；不能既要求 B站数据又禁止 buvid。

## 7. 结论

**这 4 条不补，不建议开工：**
1. **阻断**：红线定义（零 cookie/零 key 与 B站 buvid、GitHub token 的边界）——见主表 #1、§6。
2. **严重**：PRD §6 验收可执行化（#1 不联网证明、#2 URL/话题/零 cookie、#3 互动源、#4 故障注入、#5 跨运行语义、#6 静态检查 allowlist）——见 §2。
3. **严重**：打分/合并验收（3 组 fixture + 稳定排序，公式留 DECISIONS）——见 §5。
4. **严重**：源可行性门槛/最小源集（12 条中 7 条 in-scope 的 day-0 probe、机器之心 4→3 RSS）——见 §4。

主表其余 8 条（状态枚举、discover 上限、互动分口径、GitHub 排除理由、doctor 逐源、退出码、topic 源数前置、4 RSS）可在实现中修，不阻塞开工。

PRD 状态：需先补 4 条
