# cn-pulse

[English](README.en.md) | 简体中文

cn-pulse is a zero-dependency CLI for recent Chinese tech-community signals.
It collects public data from Juejin, V2EX, Bilibili, GitHub and RSS, then renders a markdown report.
Python 3.12+; no API key or login required.

## 定位

给雷达、点子两条线一条「国内技术社区近 30 天」的数据管线：一条命令，产出带真实互动数和原始链接的 markdown 报告，不再靠 AI 现场搜、凭印象写。

## 能干什么

- `doctor`：逐源列出静态可用状态和所需条件，**不发起真实检索**。
- `discover`：不给话题，从掘金 / V2EX / B站输出 5–10 个「近 30 天近期热度」话题，带来源、互动数、完整 URL。
- `topic <词>`：跨源检索最近 30 天，按互动量排序，写报告文件；stdout 只打印路径。
- 跨源合并：URL 规范化 + 标题相似度（CJK 二元组/英文词 Jaccard ≥ 0.70、10 天内；同标题 14 天内）。
- 显式降级：`ok / empty / timeout / rate-limited / skipped / error`；`empty` 只表示请求成功但窗口内 0 条。
- 去重：`state/seen.json` 记录已见 URL；同一话题第二次 `new=0`。

## 零依赖怎么跑

需要 Python ≥ 3.12（开发机使用 3.14.3）。不需要 `pip install`，不需要虚拟环境。

```powershell
py -3.14 -m cn_pulse doctor
py -3.14 -m cn_pulse discover
py -3.14 -m cn_pulse topic "Agent"
```

可选配置：复制 `config.example.toml` 到 `%APPDATA%\cn-pulse\config.toml`，或 `--config FILE` 指定。配置可缺省，缺省值就能跑。

## 三条命令示例

`doctor`（真实运行片段）：

```text
cn-pulse doctor · config=built-in defaults · hash=972b22ba3717

源           类型          状态       静态        需要 / 备注
----------  ----------  -------  --------  ----------
juejin      engagement  ok       ready     none · static config only; not a network probe
v2ex        engagement  ok       ready     none · static config only; not a network probe
bilibili    engagement  ok       ready     WBI + anonymous buvid; full UA
github      engagement  ok       ready     anonymous 60/h; token env optional
36kr        editorial   skipped  disabled  36kr 4 feeds returned HTML/WAF; default disabled
infoq       editorial   ok       ready     https://www.infoq.cn/feed
sspai       editorial   ok       ready     https://sspai.com/feed
jiqizhixin  editorial   skipped  disabled  RSS URL unverified
```

`discover`（真实运行片段）：

```text
# cn-pulse · discover

> 近 30 天近期热度，不是同比增速，v0 无历史快照

| # | 话题 | 源 | 条数 | 互动分合计 | 代表链接 |
|---:|---|---|---:|---:|---|
| 1 | 接口 | B站 | 1 | 100.00 | https://www.bilibili.com/video/BV11PZsY8EtB |
| 2 | DeepSeek | B站 | 1 | 89.40 | https://www.bilibili.com/video/BV1cUoDYaEdb |
| 3 | 前端 | 掘金 | 1 | 48.67 | https://juejin.cn/post/7712564916964065299 |
| 4 | AI | V2EX | 1 | 30.04 | https://v2ex.com/t/1260849 |
| 5 | 代码 | B站 | 1 | 73.54 | https://www.bilibili.com/video/BV1XhZBYEEp3 |
| 6 | Agent | 掘金 | 1 | 41.55 | https://juejin.cn/post/7713004894899470390 |
| 7 | 开发 | B站 | 1 | 70.83 | https://www.bilibili.com/video/BV1S8ZCYsEB9 |
| 8 | 后端 | V2EX | 1 | 15.02 | https://v2ex.com/t/1261276 |
| 9 | 微信小程序 | 掘金 | 1 | 13.45 | https://juejin.cn/post/7714974256610623542 |
| 10 | 开源 | V2EX | 1 | 23.80 | https://v2ex.com/t/1259356 |

## 源状态
| 源 | 状态 | 条数 | 备注 |
|---|---|---:|---|
| B站 | `ok` | 4 | B站排行过滤掉 93 条非开发/硬件游戏影视内容 |
| 掘金 | `ok` | 39 | seed=AI: empty；seed=Agent: empty |
| V2EX | `ok` | 60 | |
```

`topic`：

```text
reports/2026-12-07-agent.md
```

> 示例报告（已脱敏）见 [`examples/2026-12-07-agent.md`](examples/2026-12-07-agent.md)。

## 源状态

| 源 | 类型 | 状态 | 说明 |
|---|---|---|---|
| 掘金 | engagement | `ok` | 免 key web 搜索；20 条/页，无日期过滤，本地按 `ctime` 筛 30 天 |
| V2EX | engagement | `ok` | SOV2EX 搜索 + 官方回复；按保守 120/h，只富化有回复数的前 3 |
| B站 | engagement | `ok` | WBI + 匿名访客 buvid + 完整 UA；软拒绝 `v_voucher` 不当 ok |
| GitHub | engagement | `ok` | search/repositories + search/issues；匿名 60/h，token 可选 env |
| 36氪 | RSS | `disabled` | 4 个 feed × 4 种 UA 均返回 HTML/WAF；默认关闭，不伪装 ok/empty |
| InfoQ | RSS | `ok` | `https://www.infoq.cn/feed` |
| 少数派 | RSS | `ok` | `https://sspai.com/feed` |
| 机器之心 | RSS | `disabled` | 官方 RSS URL 未证实；默认关闭 |

## 红线

- 不读、不存浏览器 cookie / 登录态；不使用 `SESSDATA`。
- B站只使用匿名访客 `buvid3/buvid4`，只在进程内 `CookieJar`，退出即丢、不落盘。
- 不买第三方数据服务；不要求用户配置 key。
- GitHub token 只从 `CN_PULSE_GITHUB_TOKEN` / `GITHUB_TOKEN` 环境变量读；配置只允许 `token_env` 变量名，不允许 token 值。
- 失败要明说：`timeout` / `rate-limited` / `error` 不得伪装成 `empty`。

## 已知限制

- **实时源会波动**：两次跑 `topic` 可能 140 条 vs 130 条；这是源站返回集合变化，不是 bug。
- **「可复现」的准确含义**：排序稳定、URL 去重稳定、第二次 `new=0`；**不保证条目集合逐字相同**。要逐字复现需要 fixture/快照模式（v0 未做）。
- **B站软拒绝**：短 UA 会 HTTP 200 + `code=0` 但只有 `v_voucher`、0 结果；适配器判成功必须看真实条目。B站 WBI 非官方契约，可能变。
- **B站 discover 过滤**：`rid=188` 是科技区不是开发者区；按 `tname` + 标题/desc 硬黑名单过滤游戏、硬件、影视，仍有边缘内容（如“接口”）。
- **36氪 / 机器之心**：当前分别因 WAF、URL 未证实而 disabled；不是“已可用”。
- **V2EX / GitHub 限流**：V2EX 回复富化可能超时；GitHub 匿名 60/h，撞限会 `rate-limited`。
- **单用户**：没有跨进程锁；不要并发跑多个 `topic` 写同一 state/report。

## 测试

```powershell
py -3.14 -m unittest discover
```

当前 **19 条测试**，退出码 0。覆盖 doctor 不联网、discover note/seed 备注、topic 三源、去重 new=0、排序、0.70/0.69 合并、红线扫描、≥3 源不可用退 4、B站 desc 过滤、GitHub 限流等。

## 目录结构

```text
cn-pulse/
  cn_pulse/
    adapters/        # 掘金 / V2EX / B站 / GitHub / RSS
    cli.py           # doctor / discover / topic
    config.py        # 默认值 + TOML
    discover.py      # 话题聚合
    merge.py         # URL/标题合并
    models.py        # Item / SourceResult / Cluster
    render.py        # markdown，不 import adapter
    score.py         # log1p + cap + recency
    state.py         # seen.json 去重
  tests/
  spike/             # B站 WBI spike（历史证据）
  examples/          # 脱敏示例报告
  config.example.toml
  README.md
  LICENSE
```

## License

MIT。见 [LICENSE](LICENSE)。
