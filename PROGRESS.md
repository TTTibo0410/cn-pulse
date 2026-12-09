# PROGRESS.md — cn-pulse

## 2026-12-08 · W25 恢复测试套件

- 事实：`Get-ChildItem tests -Recurse -Force` 无输出；`py -3.14 -m unittest discover` 为 `Ran 0 tests` / `NO TESTS RAN` / 退出 5。
- 根因：上一轮 W24 的清理命令把 `tests\__pycache__`、`tests\tmp-run` 纳入 `Remove-Item -Recurse -Force`；这是唯一触达 `tests` 的步骤。`.gitignore` 的 `.test-*/`、`test-i*/` 只忽略，不删除文件，排除。
- 恢复：重建 `tests/__init__.py` + `tests/test_cn_pulse.py`，覆盖 PRD #1/#3/#4/#5/#6/#7/#8/#9、B站两条回归、discover 空 seed 备注，共 19 条。
- 临时目录：系统 temp 根下用唯一普通目录（`tempfile.gettempdir()` + `Path.mkdir`）；`tempfile.mkdtemp()` 在当前 sandbox 创建的 ACL 目录不可写。测试结束 `shutil.rmtree` 清理；系统 temp 不可用时才回退到仓库外 workspace 目录。
- 结果：`Ran 19 tests in 5.807s / OK / exit 0`；仓库根 `.test-*` 12 个、`test-i*` 1 个，测试前后不变，没有新增。

## 2026-12-07 · W23 修 discover 空 seed 备注

- 问题：掘金 `ok 39 条` 的备注却写「第 1 页窗口内 0 条…窗口内 0 条」，是 `_fetch_seeded` 把空 seed 的 warnings 直接拼进整源备注。
- 修复：
  - `_fetch_seeded` 给所有 warnings 加 `seed=<seed>: ` 前缀；空 seed 只留 `seed=<seed>: empty`；
  - `_aggregate` 在该源 `items > 0` 时过滤 `窗口内 0 条` 的整体陈述，保留空 seed 短标记。
- 新增单测 `test_discover_seed_empty_warning_is_scoped`：6 个 seed 中 `Agent` 空、其余 5 个有数据 → 源 `ok`、备注含 `seed=Agent: empty`、不含「窗口内 0 条」。
- 真实 discover 源备注：`掘金 | ok | 39 | seed=AI: empty；seed=Agent: empty`（不再写整体 0 条）。
- 测试：19 tests OK，退出 0。

## 2026-12-07 · W21 返工（B站 desc 过滤 + 自报更正 + README）

**修了什么**

- **严重：B站 discover 漏游戏/硬件。**
  - 之前只看标题/标签，并用 `DEV_OVERRIDE`（开发/模型）绕过黑名单；`BV1scZpY9EHr`（拳头游戏《符文战场：英雄联盟对战卡牌》）被「开发者日志」放过，`BV1W5fAYTEMk`（AMD 笔记本跑 236B 大模型）被「模型」放过。
  - 现在 `cn_pulse/adapters/bilibili.py`：
    - 排行候选先按标题/标签初筛，再逐条请求 `x/web-interface/view?bvid=...`，把 `data.desc` / `data.tname` 纳入判断；
    - 硬黑名单（游戏/卡牌/英雄联盟/符文战场/影视/短剧/小说/综艺…）**优先于**任何开发词；
    - 硬件词（笔记本/显卡/CPU/装机/手机/电脑/评测/续航/跑分…）只有同时出现 `DEV_ACTION`（编程/代码/开发/部署/训练/推理/算法/架构/接口/API/框架/运维）才放行；
    - 无 `desc` 的候选不纳入（避免标题误导）。
  - 新增两条回归测试 `test_bilibili_desc_blocks_game_bv1sczp` / `test_bilibili_desc_blocks_hardware_bv1w5f`，直接用这两条的特征标题+desc，断言都返回 False；并补一条「手机写代码」正向用例避免误杀。
- **一般 1：PRD #8 扫描范围。**
  - 新版 PRD 明确「生产代码 `cn_pulse/**/*.py` + `config.example.toml`，不含测试文件」；`test_redline_scan` 当前正是这两个路径，未改代码，已对齐。
- **一般 2：上一轮自报更正。**
  - 上一轮 W19 说「B站 6 条都是技术话题」**不准确**；实际 6 条里有 2 条游戏/硬件（见上），已删除该说法。
  - 本轮修复后 B站 discover 剩 4 条：`接口`（脑机接口，科技边缘）、`DeepSeek`、`代码`、`开发`（手机写代码/AppStore 上架，开发内容）；没有游戏/硬件。
- **README**：新增 `README.md`，写明「可复现」只指排序、去重、`new=0`，不保证条目集合逐字相同；两次 140 vs 130 是实时源波动，不是 bug。

**PRD §6 九条验收表（W21 重跑）**

| # | 命令 | 期望 | 实际 |
|---:|---|---|---|
| 1 | `py -3.14 -m cn_pulse doctor`；`py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_doctor_does_not_touch_network` | 8 源逐项；退出 0；网络调用 0 | 8 源，退出 0；测试 OK，`http.request` 0 次 |
| 2 | `py -3.14 -m cn_pulse discover` | 5–10 条；含话题/源/互动/URL；印「近 30 天近期热度，不是同比增速，v0 无历史快照」；退出 0；无游戏/硬件 | 10 条，退出 0；B站 4 条（接口/DeepSeek/代码/开发）、掘金/V2EX 均 ok；两个坏 BV 已不在结果；note 原文存在 |
| 3 | `py -3.14 -m cn_pulse topic "Agent"` | stdout 只路径；报告 ≥3 源、≥1 互动源、每条完整 URL；退出 0 | stdout 一行路径；130 条 URL；6 个 ok 源（掘金/V2EX/B站/GitHub/InfoQ/少数派）；4 个互动源；退出 0 |
| 4 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_one_broken_source_is_error_not_empty` | 坏源 `timeout`/`error`，不是 `empty`；topic 退 0；`--strict` 4 | OK；坏掘金 timeout/error；`test_strict_exit_4_on_any_non_ok` 也 OK |
| 5 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_second_run_new_is_zero_and_report_still_has_rows` | 第二次 `new=0`，报告仍有全部行 | OK；第二次 `本轮新增：0 条`，`## 结果` 保留全部结果 |
| 6 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_score_order_and_stable_tie` | `raw×recency` 降序；同分按 URL 稳定 | OK |
| 7 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_merge_threshold_070_and_069` | 0.70 合并；0.69 不合并 | OK；0.70 → 1 簇 2 源；0.69 → 2 簇 |
| 8 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_redline_scan` | 生产代码 + config 示例禁词 0 命中；不含测试 | OK；扫描 `cn_pulse/**/*.py` + `config.example.toml` |
| 9 | `py -3.14 -m unittest tests.test_cn_pulse.CnPulseTests.test_three_unavailable_exit_4` | ≥3 源不可用 → 退出 4 | OK；坏掘金 + 坏 V2EX + 36氪 HTML → 3 个不可用，退出 4 |

**W21 discover 真实输出（top 10）**

```text
# cn-pulse · discover

> 近 30 天近期热度，不是同比增速，v0 无历史快照

| # | 话题 | 源 | 条数 | 互动分合计 | 原始互动摘要 | 代表链接 |
|---:|---|---|---:|---:|---|---|
| 1 | 接口 | B站 | 1 | 100.00 | 赞 158969 / 评 7744 / 藏 29670 / 阅/播 1475458 / 弹幕 39377 | https://www.bilibili.com/video/BV11PZsY8EtB |
| 2 | DeepSeek | B站 | 1 | 89.40 | 赞 33230 / 评 796 / 藏 24384 / 阅/播 392419 / 弹幕 410 | https://www.bilibili.com/video/BV1cUoDYaEdb |
| 3 | 前端 | 掘金 | 1 | 48.67 | 赞 10 / 评 9 / 藏 11 / 阅/播 2216 | https://juejin.cn/post/7712564916964065299 |
| 4 | AI | V2EX | 1 | 30.04 | 回复 3 | https://v2ex.com/t/1260849 |
| 5 | 代码 | B站 | 1 | 73.54 | 赞 7072 / 评 232 / 藏 271 / 阅/播 649105 / 弹幕 23 | https://www.bilibili.com/video/BV1XhZBYEEp3 |
| 6 | Agent | 掘金 | 1 | 41.55 | 赞 7 / 评 4 / 藏 9 / 阅/播 1409 | https://juejin.cn/post/7713004894899470390 |
| 7 | 开发 | B站 | 1 | 70.83 | 赞 7376 / 评 79 / 藏 639 / 阅/播 173546 / 弹幕 48 | https://www.bilibili.com/video/BV1S8ZCYsEB9 |
| 8 | 后端 | V2EX | 1 | 15.02 | 回复 1 | https://v2ex.com/t/1261276 |
| 9 | 微信小程序 | 掘金 | 1 | 13.45 | 赞 1 / 评 1 / 阅/播 16 | https://juejin.cn/post/7714974256610623542 |
| 10 | 开源 | V2EX | 1 | 23.80 | 回复 2 | https://v2ex.com/t/1259356 |

源状态：
B站 `ok` 4 条：过滤 93 条非开发/硬件游戏影视内容
掘金 `ok` 59 条：第 1 页窗口内 0 条重试后拿到
V2EX `ok` 60 条
DISCOVER_EXIT=0
```

**逐条人工确认（W21 top 10）**

- `接口`：B站 `BV11PZsY8EtB`，脑机接口/科技新闻，科技边缘，保留但不作为开发者核心。
- `DeepSeek`：B站 `BV1cUoDYaEdb`，DeepSeek 工具/模型使用，技术。
- `前端`：掘金文章，前端技术。
- `AI`：V2EX 讨论，技术。
- `代码`：B站 `BV1XhZBYEEp3`，代码/Bug 主题，开发。
- `Agent`：掘金文章，Agent 开发。
- `开发`：B站 `BV1S8ZCYsEB9`，手机写代码/AppStore 上架，开发。
- `后端`：V2EX 讨论，后端技术。
- `微信小程序`：掘金文章，开发。
- `开源`：V2EX 讨论，开源技术。

**被过滤掉的两条（回归）**

- `BV1scZpY9EHr`「【开发者日志】全新卡面来袭…」：view desc 明确为拳头游戏《符文战场：英雄联盟对战卡牌》，硬黑名单命中，不纳入。
- `BV1W5fAYTEMk`「苏妈杀疯，AMD笔记本跑爆236B大模型！」：硬件词「笔记本」+ 无开发动作，不纳入。

**测试**

```text
PS cn-pulse> py -3.14 -m unittest discover
Ran 19 tests in 5.807s
OK
UNITTEST_EXIT=0
```

**未验证 / 留给后续**

- B站 WBI 长期稳定性、412/-352 在更大样本下的表现；本次只跑了一个会话。
- B站 desc 过滤对全部 30 天排行的漏放率，需要多天/更大样本抽样；本轮已用两个坏 BV 回归 + 当前 discover 4 条人工核对。
- V2EX 120 vs 600 限流、GitHub 60/h 的真实阈值；本次未撞限，只验证了代码映射。
- 36氪 RSS 仍无可用 URL，默认 disabled；机器之心 URL 未验证。
- 实时源集合波动：两次 topic 140 vs 130 是正常波动；README 已写「可复现」只指排序/去重/new=0。

## 2026-12-07 · W19 v0 收口（discover + B站 + GitHub + 36氪）

- 新增 discover、B站、GitHub；36氪默认 disabled；当时 16 条测试、topic 130 条/6 源。
- 当时 B站 discover 自报「6 条都技术」不准确，W21 已更正为 4 条并加 desc 过滤。

## 2026-12-07 · W18 首个可跑报告（doctor + topic）

- 建包、三适配器、打分/合并/state/render、doctor/topic；13 条测试；真实报告 70 条 / 4 源。
- 当时 B站/GitHub 还是 next round，36氪还按 enabled=true 跑出 error；W19 已收口。
