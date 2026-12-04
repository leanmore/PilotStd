# Win 便携路径 + 网络/时间配置收口 · 任务包分析（2026-12-04，lane `win-portable-config`）

> 依据审计：`docs/plans/2026-12-04-win-hardcoded-data-analysis.md`（同类硬编码审计）。
> 本文件按 AGENTS.md §0.0 六项落地，作为本 lane 的执行契约；实施记录见
> `docs/onboarding/27-implementation-log.md`，边界见 `docs/onboarding/08-known-boundaries.md`。

## 1. 问题归属

| # | 问题 | 归属（模块/文件） |
|---|---|---|
| P1 | 启动预创建下载目录写 `exe 同级`（只读/U 盘 `PermissionError` 风险） | `pilotstd/ui/main_window/parts/_run_main.py:57-59` |
| P2 | 网络探测目标/端口/超时/间隔硬编码；企业网封 443 时误判离线 | `pilotstd/platform/network_state.py:50,116-117`；`pilotstd/ui/main_window/parts/_network_ops.py:31,61,68` |
| P3 | onefile 下 `.env` 从 `_MEIPASS` 读、exe 同级 `.env` 不生效 | `main.py:28` |
| P4 | 更新器写 exe 目录（属更新机制约束，本次不改造） | `pilotstd/ui/workers/update_download.py:50` |

## 2. 类别聚合（同类复核范围）

- **数据路径类**：`pilotstd/ui/**` 内 `sys.executable|__file__|_MEIPASS` 共 4 处真实命中——
  1 处数据路径（P1，必修）、2 处资源路径（`_theme_ops.py` assets，允许 `_MEIPASS`）、
  1 处更新器写 exe 目录（P4，仅文档标注边界）。
- **网络/时间常量类**：`network_state.py` 探测参数 + `_network_ops.py` 首探延迟 +
  `retry_drain.py` 60s 周期；前两者本次配置化/常量模块化，retry drain 已集中且有注释。
- **配置来源类**：`main.py` 模块级 `load_dotenv` 是唯一 `.env` 入口。

## 3. 改动面与依赖

| 改动 | 文件 |
|---|---|
| 下载目录便携化 | `pilotstd/ui/main_window/parts/_run_main.py` |
| 网络探测配置 | 新增 `pilotstd/platform/network_probe_config.py`；改 `pilotstd/platform/network_state.py`、`pilotstd/core/config/defaults.py` |
| UI 常量化 | 新增 `pilotstd/ui/timing.py`；改 `_network_ops.py`、`pilotstd/ui/runtime/retry_drain.py` |
| `.env` 规则 | `main.py` |
| 测试 | `tests/unit/platform/test_network_probe_config.py`（新增）、`tests/unit/platform/test_network_state.py`、`tests/gui/test_run_main.py`、`tests/gui/test_network_banner.py`、`tests/test_main_boot_paths.py` |
| 文档 | `docs/architecture/modules/ui.md`、`docs/architecture/modules/core.md`、`docs/architecture.md`、`docs/configuration/README.md`、`docs/onboarding/08`、`27`、`docs/ops/2026-12-04-win-portable-config-runbook.md`、`docs/index.md`、`CHANGELOG.md` |

**冲突点**：与 `win-visual-tokens` lane 无文件重叠（本 lane 不碰主题/令牌/tokens_generated）；
与更新器（P4）无代码重叠；`main.py` 与 `_run_main.py` 仅本 lane 修改。

## 4. 并行/串行判定

本 lane 为单线（一个人做完 B 包），内部按 P1 → P2 → P3 串行，测试与实现同批；
与其它 lane 的文件集无交集，可并行；合并顺序不影响本 lane（无迁移、无 schema 变更）。

## 5. 验收方式（逐条可证明）

| 条 | 验收证据 |
|---|---|
| P1 | 注入临时 `PathSet` + mock `sys.executable` 指向不可写目录 → 断言下载目录落在 `data_dir/downloads`、`exe 目录/downloads` 不存在；`os.makedirs` 抛 `PermissionError` 时函数返回且 WARNING |
| P2 | 目标解析（合法 `host:port` / dict / 非法 / 空）→ 默认回退断言；超时/间隔非法回退；默认值不变断言；UI 首探延迟引用常量断言 |
| P3 | 临时 config 目录 + `.env` → 只从解析目录加载；`sys._MEIPASS` 伪造 + `_MEIPASS/.env` 存在 → 不读取；系统环境变量优先 |
| P4 | 文档写明「更新器写 exe 目录属更新机制约束，Authenticode 签名验证为后续 P3」 |

## 6. 门禁与约束预检

- **G-010**：`network_state.py` 现 343 有效行；参数解析拆到 `network_probe_config.py`，使
  `network_state.py` 不进入 >400 警告档（新增文件 <100 行）；其它目标文件均 <200 行。
- **G-013**：`fix:` 提交必须带 `tests/` 变更（本批测试同批）。
- **G-029**：改 `pilotstd/ui/` → 必须同批改 `tests/gui/`（本批改 `test_run_main.py`、`test_network_banner.py`）。
- **G-031**：改 `pilotstd/ui/main_window/` → `docs/architecture/modules/ui.md`；改 `pilotstd/core/` →
  `docs/architecture/modules/core.md`（同批更新）。
- **G-047**：新增日志/字符串不写死中文（注释/docstring 除外）。
- **G-052**：新配置键必须真实存在于 `FACTORY_DEFAULTS`；文档引用即生效。
- **G-050**：新增 `except` 必须留 WARNING 日志（不得裸 `pass`/静默 `return`）。
- **版本**：`VERSION` / `pilotstd/__init__.py` / CHANGELOG 顶部 = **0.264.0**。
- **不改造更新器**、不改 `SUPERUSER` 语义、不碰主题/令牌/Web 前端。
