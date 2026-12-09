# PUSH-CHECKLIST · cn-pulse

> 状态：仓库整理完成，未 `git init`、未 commit。
> 本文件不包含任何本地绝对路径、用户名或凭据；扫描结果见对话回执。

## 1. 会进入仓库的文件

```text
.gitignore
LICENSE
README.md
README.en.md
PUSH-CHECKLIST.md
PRD.md
DECISIONS.md
PROGRESS.md
REVIEW-PRD.md
ACCEPTANCE.md
config.example.toml
cn_pulse/
  __init__.py
  __main__.py
  cli.py
  config.py
  discover.py
  doctor.py
  http.py
  merge.py
  models.py
  render.py
  score.py
  state.py
  timewin.py
  adapters/
    __init__.py
    base.py
    bilibili.py
    github.py
    juejin.py
    rss.py
    v2ex.py
tests/
  __init__.py
  test_cn_pulse.py
spike/
  bilibili_wbi_probe.py
  SPIKE-BILIBILI.md
examples/
  2026-12-07-agent.md
```

## 2. 被 .gitignore 排除

- `reports/`：运行时报告
- `state/`：`seen.json` 去重账本
- `out/`、`_dl/`：临时输出与 spike 证据
- `tests/tmp-run/`：测试临时目录
- 根目录旧测试遗留的空 `.test-*` / `test-i*` 目录（模板见 `.gitignore`；没有文件，不会进仓库）
- `__pycache__/`、`*.pyc`：Python 缓存
- `.venv/`、`venv/`：虚拟环境
- `*.log`、`*.tmp`
- `config.toml`、`cn-pulse.toml`：本地配置

> `tests/` 本身**没有被忽略**；被忽略的只有 `tests/tmp-run/` 和根目录旧临时目录模式。

## 3. 清理掉的本地痕迹（逐条）

1. `PROGRESS.md`：shell 提示符里的本机绝对目录 → `PS cn-pulse>`。
2. `DECISIONS.md`：目录树里的本机绝对目录 → `cn-pulse/`；外部调研文档的本机路径 → “外部调研文档（未随仓库发布）”。
3. `PRD.md`：外部调研文档的本机路径 → “外部调研文档（未随仓库发布）”。
4. `REVIEW-PRD.md`：外部调研文档的本机路径 → 泛化描述。
5. `ACCEPTANCE.md`：项目绝对目录 → `cn-pulse`；假 token 哨兵字符串移除。
6. `spike/SPIKE-BILIBILI.md`：脚本/证据/输出目录的本机路径 → 相对路径或“本地临时证据目录（未入库）”。
7. `spike/bilibili_wbi_probe.py`：`--out` 默认本机绝对目录 → `out/cn-pulse-spike`。
8. `cn_pulse/state.py`：注释里的外部 workspace 名称 → “外部工作区”。
9. `README.md`：topic 示例输出从绝对路径 → `reports/2026-12-07-agent.md`。
10. `examples/2026-12-07-agent.md`：移除报告作者名；保留公开链接/互动数；示例头注明“已脱敏”。
11. 删除生成物：`reports/`、`state/`、`__pycache__/`、`tests/tmp-run`。
12. 删除假 token 示例字符串；配置示例只保留 `token_env` 变量名，不含 token 值。

## 4. 待确认与已处理

1. **GitHub 仓库名**：建议 `cn-pulse`；如果你要带组织前缀或别的名字，请给准确名称。
2. **LICENSE 版权署名**：已定为 `TTTibo0410`（2026-12-10 用户改名后确认）。
3. **英文 README 已处理**：`README.en.md` 已存在，覆盖与中文版相同的章节；两份 README 顶部都有语言切换。若只想保留中文版，删掉 `README.en.md` 和中文版顶部链接即可。

## 5. 验证

```text
py -3.14 -m unittest discover
Ran 19 tests in 5.807s
OK
UNITTEST_EXIT=0
```

测试临时目录：优先系统临时目录；DSH 沙箱拒绝写入系统 temp 时，回退到 workspace 级临时目录（仓库外），测试结束清理。**不会在仓库根创建 `.test-*`。**

安全扫描（命令与结果见对话回执）：

- 本地绝对路径 / 用户名 / 个人姓名：0 命中。
- token / cookie 实际值或凭据模式：0 命中。
- 生产代码 `cn_pulse/**/*.py` + `config.example.toml` 红线禁词：0 命中。
- 全仓库 token 赋值字符串：0 命中。

## 6. 推送前最后一步

在项目根目录执行（需要你自己确认后）：

```powershell
git init
git add .
git commit -m "Initial cn-pulse v0"
git remote add origin <your-repo-url>
git push -u origin main
```

仓库名、LICENSE 署名确认后再推；英文 README 已就位。
