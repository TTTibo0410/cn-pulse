# cn-pulse

English | [简体中文](README.md)

cn-pulse is a zero-dependency CLI for recent Chinese tech-community signals.
It collects public data from Juejin, V2EX, Bilibili, GitHub and RSS, then renders a markdown report.
Python 3.12+; no API key or login required.

## Overview

A 30-day data pipeline for the radar and idea tracks: one command produces a markdown report with real engagement counts and original links, instead of relying on ad-hoc AI search and memory.

## What it does

- `doctor`: lists the static readiness of every source and what it needs; it **does not perform a live search**.
- `discover`: takes no topic and returns 5–10 "recent heat" topics from Juejin / V2EX / Bilibili, with source, engagement counts and full URLs.
- `topic <query>`: searches the last 30 days across sources, ranks by engagement, and writes a report file; stdout prints only the path.
- Cross-source merge: URL normalization plus title similarity (CJK bigrams / English-word Jaccard ≥ 0.70 within 10 days; same title within 14 days).
- Explicit degradation: `ok / empty / timeout / rate-limited / skipped / error`; `empty` means the request succeeded but the window had 0 items.
- Deduplication: `state/seen.json` records seen URLs; a second run of the same topic reports `new=0`.

## Run with zero dependencies

Python ≥ 3.12 is required (developed on 3.14.3). No `pip install` and no virtualenv are needed.

```powershell
py -3.14 -m cn_pulse doctor
py -3.14 -m cn_pulse discover
py -3.14 -m cn_pulse topic "Agent"
```

Optional config: copy `config.example.toml` to `%APPDATA%\cn-pulse\config.toml`, or pass `--config FILE`. The config is optional; the defaults are enough to run.

## Command examples

`doctor` (real output excerpt):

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

`discover` (real output excerpt):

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

`topic`:

```text
reports/2026-12-07-agent.md
```

> A sanitized example report is in [`examples/2026-12-07-agent.md`](examples/2026-12-07-agent.md).

## Source status

Six sources are usable: Juejin, V2EX, Bilibili, GitHub, InfoQ and SSPAI. 36kr and Machine Heart are disabled for the reasons in the table.

| Source | Type | Status | Notes |
|---|---|---|---|
| Juejin | engagement | `ok` | Key-free web search; 20 items/page, no date filter, filtered locally by `ctime` to 30 days |
| V2EX | engagement | `ok` | SOV2EX search + official replies; conservative 120/h, enrich only the top 3 with reply counts |
| Bilibili | engagement | `ok` | WBI + anonymous visitor buvid + full UA; a soft `v_voucher` rejection is not treated as ok |
| GitHub | engagement | `ok` | search/repositories + search/issues; anonymous 60/h, optional token from env |
| 36kr | RSS | `disabled` | All 4 feeds × 4 UAs returned HTML/WAF; disabled by default, never reported as ok/empty |
| InfoQ | RSS | `ok` | `https://www.infoq.cn/feed` |
| SSPAI | RSS | `ok` | `https://sspai.com/feed` |
| Machine Heart | RSS | `disabled` | Official RSS URL unverified; disabled by default |

## Red lines

- Do not read or store browser cookies / login state; do not use `SESSDATA`.
- Bilibili uses only the anonymous visitor `buvid3/buvid4`, held in an in-process `CookieJar`; it is dropped on exit and never written to disk.
- Do not buy third-party data services; do not require users to configure an API key.
- GitHub tokens are read only from `CN_PULSE_GITHUB_TOKEN` / `GITHUB_TOKEN`; config may contain only the `token_env` variable name, never a token value.
- Failures must stay explicit: `timeout` / `rate-limited` / `error` must not be disguised as `empty`.

## Known limitations

- **Real-time sources fluctuate**: two `topic` runs may return 140 vs 130 items; this is a change in what the sources returned, not a bug.
- **What "reproducible" means**: stable sorting, stable URL deduplication, and `new=0` on the second run; it **does not guarantee an identical item set**. Byte-for-byte replay would need a fixture/snapshot mode (not in v0).
- **Bilibili soft rejection**: a short UA can return HTTP 200 + `code=0` with only `v_voucher` and 0 results; the adapter must check for real items before reporting success. The Bilibili WBI contract is unofficial and may change.
- **Bilibili discover filtering**: `rid=188` is the tech section, not a developer section; items are filtered by `tname` and a hard blocklist over title/desc for games, hardware and film/TV. Edge content remains (for example, brain-computer interface videos).
- **36kr / Machine Heart**: currently disabled because of WAF and an unverified RSS URL respectively; they are not "already available".
- **V2EX / GitHub rate limits**: V2EX reply enrichment may time out; GitHub anonymous access is 60/h and reports `rate-limited` when hit.
- **Single user**: there is no cross-process lock; do not run multiple `topic` commands that write the same state/report concurrently.

## Tests

```powershell
py -3.14 -m unittest discover
```

Current: **19 tests**, exit code 0. They cover doctor without network, the discover note/seed notes, topic with three sources, `new=0` deduplication, sorting, 0.70/0.69 merge behavior, the red-line scan, exit 4 for ≥3 unavailable sources, Bilibili desc filtering, GitHub rate limiting, and more.

## Layout

```text
cn-pulse/
  cn_pulse/
    adapters/        # Juejin / V2EX / Bilibili / GitHub / RSS
    cli.py           # doctor / discover / topic
    config.py        # defaults + TOML
    discover.py      # topic aggregation
    merge.py         # URL/title merge
    models.py        # Item / SourceResult / Cluster
    render.py        # markdown, no adapter imports
    score.py         # log1p + cap + recency
    state.py         # seen.json deduplication
  tests/
  spike/             # Bilibili WBI spike (historical evidence)
  examples/          # sanitized example report
  config.example.toml
  README.md
  README.en.md
  LICENSE
```

## License

MIT. See [LICENSE](LICENSE).
