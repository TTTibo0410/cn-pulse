# ACCEPTANCE · cn-pulse v0

> W21 更新：本文件记录的严重项「B站 discover 过滤」已修复（desc + 硬黑名单 + 两条回归）；下面保留验收当时的原始判定，不作为当前状态。

> 日期：2026-12-07 · 审查：验收 · 只读（不改代码、不 commit；本文件是唯一写入）
> 依据：`PRD.md`（§6 九条）、`DECISIONS.md`、`REVIEW-PRD.md`、`PROGRESS.md`
> 环境：Windows / Python 3.14.3 / 项目目录 `cn-pulse`

## v0 交付对账

### 1. PRD §6 九条逐条

| # | PRD §6 条目（摘要/原话） | 判定 | 证据 |
|---:|---|---|---|
| 1 | **`doctor` 不联网**：逐源输出六态之一，退出码 0；单测 stub HTTP，断言网络调用 0 次。 | **通过** | 实跑 `py -3.14 -m cn_pulse doctor`：8 个源，`36kr skipped/disabled`、`jiqizhixin skipped/disabled`，其余 `ok`，退出 0。`cn_pulse/doctor.py:1-16` 只读配置、不 import http；`tests/test_cn_pulse.py:283-292` 将 `cn_pulse.http.request` mock 成 `AssertionError`，断言 8 个源、退出 0；全量单测 16 OK 包含此测试。 |
| 2 | **`discover` 零 key**：不用 API key/登录态，≥5 条话题，每条含话题/源/互动数明细/完整 URL；至少 1 条来自掘金/V2EX/B站；退出 0。 | **不通过** | 零 key/退出 0/10 条/字段都满足，但 **B站 6 条中混入非技术内容**：① `BV1scZpY9EHr`「【开发者日志】全新卡面来袭…」，B站 view 接口 desc 明确是「拳头游戏…《符文战场：英雄联盟对战卡牌》」——**游戏**；② `BV1W5fAYTEMk`「苏妈杀疯，AMD笔记本跑爆236B大模型！」——**硬件**；③ `BV11PZsY8EtB` 脑机接口——科技边缘，不是开发者核心。剩余 3 条（DeepSeek、为什么代码总有 Bug、手机写代码）是技术/开发。过滤代码 `cn_pulse/adapters/bilibili.py:43-56`（`DEV_TERMS`/`BLOCK_TERMS`/`DEV_OVERRIDE`）、`:173-182`（`_is_tech_topic`）：游戏标题含「开发」命中 `DEV_OVERRIDE`，游戏 tname 是「计算机技术」不在 `BLOCK_TAGS`；AMD 标题含「模型」命中 `DEV_OVERRIDE`，反把「笔记本」的 `BLOCK_TERMS` 绕开。discover 输出把这两个分别命名为「开发」「大模型」，代表链接就是上述视频。 |
| 3 | **`topic` 出报告**：stdout 打印路径；文件含 ≥3 个不同源、至少 1 个互动源，每条都有完整可点 URL；退出 0。 | **通过** | 实跑 `py -3.14 -m cn_pulse topic "Agent" --out <临时目录> --state-dir <临时目录>`：stdout 一行路径，退出 0。run1：140 条、6 个源（B站/GitHub/InfoQ/掘金/少数派/V2EX）、4 个互动源、140/140 条各自恰有 1 个 `[打开]` canonical URL。run2：130 条、同样 6 源/4 互动源、130/130 条各自有 1 个 canonical URL。现有开发报告 `reports/2026-12-07-agent.md`：130 条、130 个 `[打开]` URL（每条 1 个）、6 源/4 互动源。全文 134 个唯一 URL 是 4 个摘要正文 URL，不是条目 URL（见 §4）。 |
| 4 | **降级可验证**：坏配置把某源搜索 URL 指向不可路由地址，该源状态必须是 `timeout` 或 `error`（不得 `empty`），其余源照常出结果，`topic` 退出 0；加 `--strict` 才退 4。 | **通过** | 自建临时配置（仅把 `[sources.juejin].base_url` 改成 `http://127.0.0.1:1`，其余同 `config.example.toml`）跑 `topic "Agent"`：掘金 `error`、0 条、原因 `URLError [WinError 10061] 目标计算机积极拒绝`；B站/GitHub/InfoQ/少数派/V2EX 均 `ok`；报告 110 条；退出 0。同配置加 `--strict --no-state`：退出 4，stderr `--strict：存在非 ok 源`。36氪在 doctor 是 `skipped/disabled`（WAF），不是 `ok`；V2EX 报告 `ok`、20 条、warning「1255903 回复富化失败: 请求超时」，搜索到的 20 条保留。 |
| 5 | **去重可验证**：同一话题连跑两次，报告内按 `canonical_url` 唯一；第二次 `new = 0`。 | **通过** | 同一临时 state 连跑两次：run1 `本轮新增：140`；run2 `本轮新增：0；历史已见：130`；run1 140 个/run2 130 个 `[打开]` URL 均唯一；两次公共的 130 条顺序完全一致（公共 URL 序列相等）。注意：run1 的 10 条本次网络未再返回，run2 只有 130 条，这是实时源波动，不是 state 重复；PRD 只要求 canonical 唯一且 new=0，均满足。 |
| 6 | **打分排序可验证**：固定夹具三源/互动数已知，输出顺序严格按 `raw_score × recency` 降序；同分按 URL 稳定。 | **通过** | 全量 `py -3.14 -m unittest discover`：16 tests OK、退出 0；`tests/test_cn_pulse.py:347` `test_score_order_and_stable_tie`、`:448` `test_cluster_score_bonus_and_cap`。实跑报告 130 条的「簇分」解析后严格非增（最高 53.38、最低 0.0）；报告头写明排序规则 `cluster_score` 降序 → `latest_at` 降序 → `canonical_url` 升序。 |
| 7 | **跨源合并可验证**：两条不同源、标题相似度 ≥0.70、10 天内 → 1 条并标「来自 2 个源」；0.69 → 不合并。 | **通过** | 全量单测 16 OK；`tests/test_cn_pulse.py:367` `test_merge_threshold_070_and_069` 覆盖 0.70→1 簇 2 源、0.69→2 簇；`:392` URL 归一化测试。方案/实现见 `cn_pulse/merge.py`。 |
| 8 | **红线静态检查**：扫描仓库内所有 `.py` 与配置示例，禁词零命中；允许 B站进程内 `buvid`、环境变量名 `token_env`。 | **通过（生产代码）** | `cn_pulse/**/*.py` + `config.example.toml` 扫描 `Cookies|Login Data|chrome_cookies|cookie_extract|from_browser|browser_cookie|token 赋值`：**0 命中**。全仓库 `.py` 只有 `tests/test_cn_pulse.py:405-406` 命中——这两行是测试自己的禁词清单，不是读取浏览器 cookie 的代码。B站 `buvid`：`cn_pulse/adapters/bilibili.py:72` `CookieJar()`、`:76-118` 只 `set_cookie` 进内存，无 `save`/文件写入；`:1-7` 明确不读浏览器、不用 `SESSDATA`。GitHub token：`cn_pulse/adapters/github.py:25-34` 只从 `CN_PULSE_GITHUB_TOKEN`/`GITHUB_TOKEN` 读；`cn_pulse/config.py:211-216` 拒绝配置里的 `token` 值；`config.example.toml` 只有 `token_env` 名。设一个假哨兵值跑 doctor：输出 `token env set`，哨兵未出现。 |
| 9 | **最小源集**：v0 可用源按 §5（机器之心默认 disabled，36氪 disabled）；任一源失败不得整体失败；但 ≥3 个源不可用时 `topic` 必须退出 4。 | **通过（按实现「结果集」口径）** | 单测 `tests/test_cn_pulse.py:425` `test_three_unavailable_exit_4`：坏掘金+坏 V2EX+36氪不可用 → 退出 4；16 tests OK。我自建的坏配置（掘金 error + 36kr/机器之心 disabled）实际 `topic` 退出 0，因为 disabled 的 36kr/机器之心不在本次 adapters/结果集里，只有 1 个「结果集内」不可用；这与 PRD 的「v0 可用源按 §5」一致，但「≥3 个不可用」是否把 disabled 计入，PRD 措辞有歧义（见 §3 一般项）。 |

### 2. 必须退回开发的问题（按严重度）

| 严重度 | 问题 | 依据 | 建议怎么改 |
|---|---|---|---|
| **严重** | **B站 discover 过滤漏掉游戏/硬件**：6 条 B站条目里，`BV1scZpY9EHr` 是拳头游戏《符文战场：英雄联盟对战卡牌》（游戏），`BV1W5fAYTEMk` 是 AMD 笔记本跑 236B 大模型（硬件）；discover 仍把它们命名为「开发」「大模型」并放进 top 10。PRD §3.2/§6.2 要求「国内技术圈」技术/开发话题，这是核心范围错误。 | 实跑 discover 输出（top 10）；B站 adapter 直取 6 条 JSON；`cn_pulse/adapters/bilibili.py:43-56`（`DEV_OVERRIDE` 含「开发/模型」）、`:173-182`（先判 BLOCK，再用 DEV_OVERRIDE 旁路）；游戏 tname 为「计算机技术」、AMD 标题含「模型」触发旁路。 | 1）不要用「开发/模型」单个词旁路所有 BLOCK_TERMS；硬件/游戏词（笔记本/显卡/装机/游戏/卡牌/英雄联盟等）应优先阻断。2）标题/标签/描述一起判：`desc` 已含「英雄联盟/卡牌」，应纳入过滤。3）给这两条 BVID 加回归测试，断言 `_is_tech_topic` 返回 False；再跑 30 天排行全量，统计漏放。 |
| **一般** | **PRD #8 的「所有 `.py` 零命中」与实现测试范围不一致**：实现 `test_redline_scan` 只扫 `cn_pulse/**/*.py` + config，PRD 写的是「仓库内所有 `.py`」；全仓库直扫会命中测试文件自身禁词清单 2 行。实际生产代码没有浏览器 cookie 读取，红线意图成立，但按 PRD 字面 #8 会判不通过。 | `tests/test_cn_pulse.py:403-412` 的 `paths = Path("cn_pulse").rglob("*.py") + config.example.toml`；`:405-406` 禁词清单；全仓库 `.py` 扫描命中这两行。 | 二选一：①把 PRD #8 改成「生产代码 `cn_pulse/` + `config.example.toml`」，并注明测试/spike 的自身禁词清单 allowlist；②让测试扫描全仓库，但 allowlist `tests/test_cn_pulse.py` 的禁词清单行，并显式证明不是 cookie 读取。建议①，口径更干净。 |
| **一般** | **开发自报「B站 6 条技术性人工确认」不准确**：PROGRESS 说 6 条里接口是科技边缘、其余技术，但实际 2/6 是游戏/硬件（见上），且 discover top 10 的「开发」「大模型」就是这两个误放条目。 | `PROGRESS.md:76-78`；实跑 discover/B站直取数据。 | 修正 PROGRESS/验收记录；修好过滤后重新做一次 B站 6 条人工核对，把「游戏/硬件/影视」明确列入拒绝并写回归。 |
| **一般** | **两次 topic 的结果集不稳定**：run1 140 条、run2 130 条；new=0、公共 130 条顺序一致，但 10 条本次没再返回。不是 state 重复，但「可复现」若指同一结果集，需要说明这是实时源波动。 | 两次 `topic "Agent"` 实跑（同一 state）：run1 140、run2 130；`new=0`、公共顺序一致。 | 在 README/验收里写明「实时源每次返回集合可能波动；可复现指排序/去重/new 语义，不保证条目集合逐字相同」；如需严格可复现，加 fixture 模式/快照。 |

### 3. 必须装/联网才能验的项

1. **长时间源稳定性**：B站 WBI/412、V2EX 120 vs 600、GitHub 60/h、36氪 WAF、机器之心 RSS——本次只跑了 1 个会话，需多天/多次跑观察 `rate-limited`/`error` 和降级是否仍正确。
2. **B站过滤的更大样本**：本次 6 条里已发现 2 条非技术；需用 30 天排行全量回归，确认修完后不再漏游戏/硬件/影视，且不误杀真开发内容。
3. **36氪可用 RSS**：当前 4 个 feed 均 HTML/WAF，默认 disabled；若以后找到可用 URL，需要重新验 RSS 解析/状态。
4. **机器之心 RSS**：URL 未验证，默认 disabled；找到官方 URL 后需验。
5. **长期 state/seen**：多次运行后 `state/seen.json` 增长、`new=0` 是否仍成立；并发/多窗口无锁写（v0 声明单用户顺序）。
6. **不同网络/终端/日期**：本次仅 Windows PowerShell、Python 3.14.3、`Agent` 一个词；换网络/日期/中文词可能改变源结果和排序输入。
7. **B站 WBI 长期稳定性**：本次 live 成功，不代表算法以后不变；需持续观察 `error`/`rate-limited`。
8. **报告的真实性抽检**：本次抽了 B站 6 条和报告 URL 计数；更长报告（140 条）逐条人工核标题/链接的成本高，建议抽样 + 自动规则。

### 4. 我实测发现的与开发自报不一致的地方

1. **B站 6 条不是全技术**：开发 PROGRESS 说 6 条技术性（接口为科技边缘），但实测 `BV1scZpY9EHr` 是拳头游戏卡牌、`BV1W5fAYTEMk` 是 AMD 笔记本硬件；discover 的「开发」「大模型」两条就是它们。开发自报漏了这两条。
2. **URL 计数**：开发说「130 条 / 130 个完整 URL」——按条目行判这是对的（现有报告 130 条、130 个 `[打开]`，每条恰 1 个）；但全文有 **134 个唯一 URL**，多出 **4 个**摘要正文 URL，不是 2 个：`discord.gg/reatools`（条目 4）、`personaside.com`（条目 34）、`github.com/hungngodev/desk-robot-remix/actions/runs/...`（条目 61）、`github.com/agenttower-ai/agent-connector`（条目 114）。每条自身的 canonical URL 都完整，134/130 不是条目缺 URL。
3. **两次 topic 结果集**：开发说「第二次 new=0，报告仍有全部行」；实测 run1 140、run2 130，new=0 且公共 130 条顺序一致，但 10 条本次未返回——「全部行」指本次结果，不是 140 条全保留。
4. **discover top 10 与自报**：开发自报 top 10 含「开源」等；本次 live 输出是「接口/DeepSeek/前端/开发/AI/大模型/代码/Agent/后端/微信小程序」，没有「开源」；实时数据变了，不是代码 bug，但自报已过时。
5. **一致项**：doctor 8 源/退出 0、36氪 disabled、V2EX 20 条 + 富化 timeout warning、单测 16 OK、B站 30 条/4 请求/过滤 4 条、报告 6 源/4 互动源——这些与自报一致。

计数口径：阻断交付的严重项 1 条（B站 discover 过滤）；上表 2 条一般项（PRD #8 扫描范围、自报 B站技术性不实）需同批修正，但不单独计返工。

v0 状态：需返工 1 条

---

## v0 返工复核（2026-12-07）

### 复核 1：B站 discover 过滤（上次严重项）——通过

- 自己跑两次 `discover`（d1/d2，均退出 0，均 10 条）：两次 B站都是 **4 条**，话题/链接完全一致：`接口`（BV11PZsY8EtB）、`DeepSeek`（BV1cUoDYaEdb）、`代码`（BV1XhZBYEEp3）、`开发`（BV1S8ZCYsEB9）；B站源状态 `ok` 4，备注「过滤掉 93 条非开发/硬件游戏影视内容」。
- 逐条用 B站 `x/web-interface/view` 拿 title/desc 复核：`BV11PZ` 脑机接口（科技/医学边缘，不是游戏/硬件/装机/影视）；`BV1cUoD` DeepSeek 工具/模型；`BV1XhZ` 为什么代码总有 Bug；`BV1S8Z` 手机写代码/AppStore 上架（开发）。**没有游戏、卡牌、硬件、装机、影视**。
- `BV1scZpY9EHr`（拳头游戏《符文战场：英雄联盟对战卡牌》）和 `BV1W5fAYTEMk`（AMD 笔记本跑 236B 大模型）在 d1/d2 中 **0 出现**（`Select-String` 两次都无命中）。view 接口仍分别显示它们是游戏/硬件，但已被过滤；过滤代码 `cn_pulse/adapters/bilibili.py:183-196` 硬黑名单优先、硬件词需 `DEV_ACTION` 才放行，`_fetch_ranking` 还拒绝空 desc（`:417-419`）。
- 两条回归测试断言体（`tests/test_cn_pulse.py:473-501`）：`test_bilibili_desc_blocks_game_bv1sczp` 用真实标题「【开发者日志】全新卡面来袭…」+ 真实 desc「拳头游戏《符文战场：英雄联盟对战卡牌》…」断言 `False`；`test_bilibili_desc_blocks_hardware_bv1w5f` 用真实标题「苏妈杀疯，AMD笔记本跑爆236B大模型！」+ 硬件特征 desc 断言 `False`，并加「手机写代码」正向断言 `True`。不是宽泛字符串；BV 号只作断言消息，测试不联网。**注**：`BV1W5f` 的真实 view desc 为空，测试里用的是该 BV 的硬件特征 desc；生产对空 desc 也会拒绝（`bilibili.py:417-419`），所以 live 仍挡得住；建议以后补一条「空 desc」回归，不阻断。
- **判定：通过（上次严重项已真修）。**

### 复核 2：掘金 discover 备注自相矛盾——属实，一般

- 复现：d1 掘金 `ok` **39 条**，备注却是「第 1 页窗口内 0 条，重试 1/4；…；重试 4/4；请求成功，2026-11-06 至 2026-12-06 窗口内 0 条」；同报告确实有 3 个掘金话题（前端 / Agent / 微信小程序）。d2 掘金 59 条，备注只有重试 1/4..3/4，没有「0 条」。
- 逐 seed 探测（`AI`/`Agent`/`大模型`/`开源`/`前端`/`后端`）：`Agent` seed 是 `empty`、0 条，warnings 为「重试 1/4..4/4」+「请求成功…窗口内 0 条」；其余 seed 均 `ok` 有 7–10 条。结论：**备注描述的是另一个子查询（Agent seed），不是「最后一次尝试覆盖成功结果」**。`discover._fetch_seeded`（`discover.py:103-123`）把 6 个 seed 的 warnings 直接合并；`_aggregate`（`:69-100`）拼接 warnings 且不标 seed；`juejin.py:148-166` 对空 seed 追加「窗口内 0 条」。所以同一行出现「39 条 + 0 条」。
- 影响：数据正确（掘金确实有 39 条），但用户会误以为掘金没数据；是**可信度**问题，不是数据错误。**严重度：一般**，不阻断交付。
- 修法：`_fetch_seeded` 给每条 warning 加 `seed=<seed>` 前缀；或 `_aggregate` 在 aggregate items>0 时不要把空 seed 的「0 条」拼进源备注；或在 discover 源状态里写「Agent seed 空，其余 seed 有数据」。不要只改文案掩盖。

### 复核 3：其余八条回归——通过

- 全量 `py -3.14 -m unittest discover`：**18 tests OK，退出 0**（含 W21 新增的 2 条 B站回归，以及 doctor/降级/去重/排序/合并/红线/最小源集）。
- `doctor`：8 源、退出 0；36kr/机器之心 `skipped/disabled`，无回归。
- `topic "Agent"`（临时 out/state）：110 条、5 个有数据源（B站/GitHub/InfoQ/少数派/V2EX）、3 个互动源、110/110 条各自有 canonical URL；源状态 6 行含掘金 `empty`（本次 topic 的 Agent 查询确实 0 条），仍满足 PRD ≥3 源/≥1 互动源。上次 6 源/4 互动源是实时候选波动，不是回归。
- `discover` d1/d2：退出 0、10 条、B站 4 条、无游戏/硬件，`BV1scZ/BV1W5f` 0 出现。
- 红线：`cn_pulse/**/*.py` + `config.example.toml` 禁词 0 命中；B站 `buvid` 仍只在进程内 `CookieJar`（`bilibili.py:82,86-126`）；GitHub token 只从环境变量（`github.py:25-34`）；无回归。
- 最小源集/降级：18 tests 中 `test_three_unavailable_exit_4`、`test_one_broken_source_is_error_not_empty`、`test_strict_exit_4_on_any_non_ok` 通过；无回归。
- **判定：通过。**

### 结论

- 上次严重项（B站 discover 漏游戏/硬件）**已真修**：两次 discover 的 B站 4 条都是接口/DeepSeek/代码/手机写代码，两个坏 BV 不再出现；两条回归断言用真实标题+特征 desc，不是宽泛字符串。
- 新发现 **1 条一般**：掘金 discover 备注把 `Agent` seed 的空结果拼到源备注，39 条旁边写 0 条；数据正确，属可信度问题；建议加 seed 标签/去噪，不阻断交付。
- 其余八条：18 tests / doctor / topic / discover / 红线 / 最小源集均通过。
- 计数：0 阻断、0 严重；1 条一般（掘金备注）不阻断。

v0 状态：可交付
