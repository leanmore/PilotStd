# Win 下一批未结事项（#5~#9）任务包分析（2026-12-07）

> lane：`win-modern`｜worktree `C:\Temp\wt-win-modern`｜分支 `feat/open-items-win`
> 基线 `origin/main=914b3f4c`（v0.272.0）｜**不 push、不写生产、不改 `VERSION`、不改 `desktop/PilotStd.spec` 打包结构**
> 依据：`docs/plans/2026-12-07-open-items-ledger.md`（B 下一批 #5~#9；F.5/F.6 补充口径）
> 与 `docs/plans/2026-12-01-win-web-alignment-assessment.md`（§0.2 #8、§4.1、§九 BUG-2）。

## 〇、已查阅（路径 + 章节）

| 文档 / 代码 | 用途 |
|---|---|
| `docs/plans/2026-12-07-open-items-ledger.md` §B/F.5/F.6 | 本批 5 项的**完成判据**与补充口径 |
| `docs/plans/2026-12-01-win-web-alignment-assessment.md` §0.1/§4.1/§九 BUG-2 | 主题第二真相、5 处色值漂移、DS 控件跟随的历史证据 |
| `docs/architecture/modules/ui.md` §「Win 视觉令牌收口（v0.263.0）」/§「QSS 键空间映射」/§「回滚（保留一版）」 | 生成链、20 键显式映射、legacy 回滚的既有契约 |
| `docs/onboarding/08-known-boundaries.md` §3（Win watcher）/§「Win 端主题传播边界」/§「能力书版本 / 启动覆盖 / 测量双源边界」 | 三条现状边界（#5/#7/#9 的原状描述） |
| `docs/plans/2026-12-04-win-hardcoded-data-analysis.md` §三-A/F | 硬编码分类（视觉令牌 / 布局 magic number） |
| `docs/architecture/modules/scan.md` §watcher、`docs/architecture/modules/manager.md` §archive_standards、`docs/architecture/modules/core.md` §自检 | G-031 回写目标 |
| `docs/governance/gates.md` G-010/G-013/G-031/G-058，`scripts/check_all.sh` | 门禁与入口 |
| 代码：`pilotstd/ui/themes.py`、`tokens_generated.py`、`theme_tokens.py`、`theme_state.py`、`scripts/gen_win_tokens.py`、`tests/test_win_tokens_sync.py`、`tests/gui/test_themes.py` | #5/#8 现状（**v0.263.0 已部分收口**，见 §七） |
| 代码：`pilotstd/query/routing/router_v2_metrics.py`、`pilotstd/core/config/host_paths.py`、`pilotstd/platform/portable_paths.py` | #6 路径链 |
| 代码：`docker/bootstrap_capabilities.py`、`pilotstd/platform/aggregate_factory.py`、`pilotstd/query/routing/router_v2.py`/`service_cache.py`、`desktop/PilotStd.spec` datas、`pilotstd/core/selfcheck.py` | #7 Docker 同规则镜像与 Win 读取链 |
| 代码：`pilotstd/scan/watcher.py`、`pilotstd/monitor/{handler,scheduler}.py`、`pilotstd/manager/facade/{_scan,_organize,_base}.py`、`pilotstd/ui/workers/archive.py::target_path`、`pilotstd/organizer/mover.py` | #9 文件监听 / 归档入口 |

## 一、归属（模块 / 目录 / 入口）

| # | 归属模块 | 目录 / 文件 | 入口 / 消费方 |
|---|---|---|---|
| 5 | UI 主题令牌（生成链） | `scripts/gen_win_tokens.py`、`pilotstd/ui/{themes,theme_tokens,theme_state}.py`、`pilotstd/ui/legacy_qss_colors.json` | `_theme_ops._apply_theme` → `themes.apply_theme`；`scripts/gen_win_tokens.py --check`（check_all --fast、CI） |
| 6 | 查询/路由可观测（日志路径） | `pilotstd/query/routing/router_v2_metrics.py`；派生自 `pilotstd/core/config/host_paths.py`（`PathSet.log_dir`） | 查询引擎 4 处 `record_*`；桌面 `main._bootstrap_paths_and_env` 注入 |
| 7 | 便携宿主层（能力书启动比对） | 新 `pilotstd/platform/capability_book_bootstrap.py`、新 `pilotstd/core/capability_book_version.py`、`main.py`、`pilotstd/query/routing/service_cache.py`、`pilotstd/core/selfcheck.py` | `main.main()`（GUI/CLI 启动早期）；`aggregate_factory.resolve_capabilities_path`；`get_routing_service()` |
| 8 | 同上 #5（语义色 + 布局尺寸） | `pilotstd/ui/themes.py`（COMMON_QSS 结构模板）、`theme_tokens.py`、`scripts/gen_win_tokens.py` | 同 #5 |
| 9 | 扫描/文件监听 + 归档门面 | `pilotstd/scan/watcher.py`、新 `pilotstd/manager/facade/_watch_archive.py`、`pilotstd/manager/facade/{_scan,_organize,_base}.py`、`pilotstd/core/config/defaults.py`（新增 `watchdog.auto_archive`） | Win `_actions_ops._start_services`：`mgr.start_watching()`（`watchdog.enabled` 开启时） |

## 二、类别聚合（同一类还有多少同类，本批扫全类）

1. **#5/#8 第二色源类**：v0.263.0 已把 `themes.py COLOR_SCHEMES` 改为生成物（4 主题 × 20 键）、控件内联色统一 `theme_tokens`、新增 G-058 门禁（A=0）。**同类残留**仅有：①`legacy_qss_colors.json` 回滚快照未纳入生成器校验（ledger F.5 明确要求）；②5 处历史色值漂移已由生成链消除，但“四主题 × 20 键逐项等于 Web 令牌”目前只有集合成员断言、没有逐键映射断言；③`COMMON_QSS` 结构模板仍有 ~60 处 px 布局字面量（radius/padding/spacing）未走生成令牌。本批把 ①②③ 全部处理，不留同类别残留。
2. **#6 模块级日志路径类**：全仓 `git grep logs/` 只有 `router_v2_metrics._LOG_PATH` 一处**模块级写死程序目录**（其余 `host_paths`/`portable_paths` 已是数据目录语义）；`scripts/analyze_router_logs.py` 是开发期只读分析脚本，不随 exe 发布，不纳入本项；`router_v2.default_capabilities_path()` 是配置读取（#7 处理），不是日志写路径。
3. **#7 能力书双源类**：Docker 侧已有 `docker/bootstrap_capabilities.py`（0.272.0）完整规则；Win 侧 `aggregate_factory.resolve_capabilities_path()` 只做“exe 同级 → `_MEIPASS` → 源码树”的**取第一个存在文件**，无版本比对/备份/冲突保留；Win 查询引擎走 `router_v2.default_capabilities_path()`（frozen 下=`_MEIPASS` 包内书），与 exe 同级用户文件**根本不联通**。本批把“比对规则 + 运行时读侧”一起收口（不是只写一个比对函数）。
4. **#9 监听只索引类**：`pilotstd/scan/watcher.py` 只 `file_index.upsert`；Docker 侧 `monitor/scheduler.py::_on_file` 已经“发现即 `auto_run` 主链”，Win 侧**没有等价物**。本批只改 Win 监听链（Docker monitor 不动），并复用共享归档入口 `archive_standards`（不新写归档算法）。

## 三、改动面与冲突点

| 项 | 改动文件 | 冲突点 / 约束 |
|---|---|---|
| #5/#8 | `scripts/gen_win_tokens.py`（+legacy 校验、QSS 尺寸映射导出）、`pilotstd/ui/themes.py`（`COMMON_QSS` 占位符化 + `QSS_DIMS`）、`tests/test_win_tokens_sync.py`、`tests/gui/test_themes.py` | 改 `scripts/` → **G-031 要求同批更新 `docs/governance/gates.md`**（并联动 `docs/governance/README.md`）；改 `pilotstd/ui/themes.py` 不触发 G-031 映射（仅 `ui/main_window/` 映射 ui.md），但属 UI 事实，同批回写 ui.md；`COMMON_QSS` 改动必须**视觉零变化**（用“改前/改后 4 主题 QSS 逐字节相同”实测，见 §五）；G-010：`themes.py` 当前 242 行、`gen_win_tokens.py` 319 行，余量充足 |
| #6 | `pilotstd/query/routing/router_v2_metrics.py`、`tests/test_router_v2_log_path.py`（新） | 改查询模块 → G-013 需伴随测试；G-031 无 `pilotstd/query/`（除 adapters）映射，仍按事实回写 `docs/architecture/modules/query.md` 与 08/27；不得改 `router_v2_metrics` 现有“失败只 debug 不阻断”语义（D-8 已评审保留）；异步 daemon 线程写盘不得引入阻塞 |
| #7 | 新 `pilotstd/platform/capability_book_bootstrap.py`、新 `pilotstd/core/capability_book_version.py`、`main.py`、`pilotstd/query/routing/service_cache.py`、`pilotstd/core/selfcheck.py`、`tests/test_win_capability_book_bootstrap.py`（新）、`tests/test_selfcheck.py`（增量） | `pilotstd/core/` 变更 → **G-031 要求同批更新 `docs/architecture/modules/core.md`**；`pilotstd/platform/` 不触发映射但属宿主层，回写 08；`main.py` 在 `--selfcheck` 分支必须仍零副作用（不得在 selfcheck 前写文件）；Docker 脚本**禁止 import pilotstd** 是既有硬约束 ⇒ 两套实现 + 跨实现矩阵测试（不新增第三方依赖，PyYAML 两端已有）；`service_cache` 注入 override 只走“显式设置”，不得让 Core 反向 import `pilotstd.platform`（G-057 层边界） |
| #9 | `pilotstd/scan/watcher.py`、新 `pilotstd/manager/facade/_watch_archive.py`、`_scan.py`/`_organize.py`/`_base.py`（薄接线）、`pilotstd/core/config/defaults.py`、`tests/test_scan_watcher.py`、`tests/unit/manager/facade/test_watch_archive.py`（新） | 改 `pilotstd/scan/` → **G-031：`docs/architecture/modules/scan.md`**；改 `pilotstd/manager/` → **G-031：`manager.md`**；改 `pilotstd/core/config/defaults.py` → G-031 core.md + 配置单源文档；监听线程里调归档必须**幂等 + 去抖**（watchdog 会连发 created/modified/moved；归档自身 move 会再触发事件 ⇒ 必须“目标路径 == 源路径则跳过”终止环）；归档失败必须逐条 `reason_code` 落日志，不得静默；`_organize.py` 已 424 行（有效行接近警告档），**不把主体逻辑写进它**，只留 2 行委托 |

## 四、并行串行与关键路径

- **串行（单 lane 顺序）**：#6（最小、独立）→ #5/#8（生成链 + 模板，影响面最大、需视觉零变化实测）→ #9（监听 + 归档接线）→ #7（新增模块 + 启动接线 + 跨实现测试）→ 文档回写 + 全量门禁。
- **关键路径**：#5/#8 的 `COMMON_QSS` 占位符化 → 4 主题 QSS 逐字节对比（失败即回退）→ 文档/gates 联动；#9 的环终止判据（`target == src`）→ watcher 测试；#7 的跨实现矩阵（Win vs Docker 同规则）→ 启动接线。
- **可并行（但本 lane 单人执行，按串行做以减少失败重跑）**：文档草稿可在代码定稿后一次回写；测试文件彼此独立。
- **同文件交集**：`_base.py` 同时有 #9 的 `start_watching` 接线（仅 #9）；`main.py` 只有 #7；`themes.py` 只有 #5/#8。无跨项同文件写冲突。

## 五、验收方式（逐项）

| # | 验收证据 |
|---|---|
| 5 | ①`gen_win_tokens.py --check` 扩展后 PASS（含 legacy 快照校验）；②默认路径 `active_color_schemes() is COLOR_SCHEMES`（生成物），legacy 只在 `PILOTSTD_LEGACY_QSS=1` 生效；③legacy 快照形态/键空间/固定指纹校验；篡改快照 → `--check` 红（判别力测试）；④`themes.py` 无 `COLOR_SCHEMES` 手写字面量（G-058 A=0） |
| 6 | ①源码树开发模式：`router_v2_metrics._log_path()` == 仓库 `logs/router_v2_decisions.jsonl`；②冻结 + exe 同级只读（monkeypatch 可写探测）→ 路径落在 `%APPDATA%/PilotStd/logs/`（数据目录），程序目录无新文件；③`record_decision` → 队列 → 后台线程真实写盘，落到派生路径 |
| 7 | ①Win vs Docker **同一场景矩阵**（缺失+合法、镜像新、镜像旧、同版本同 hash、同版本异 hash、版本非法、旧卷无版本、缺失+镜像非法）动作与落盘结果逐项一致；②备份名 `.bak.<YYYYMMDDHHMMSS>`、覆盖用原子替换；③双缺失+非法为唯一拒绝启动条件；IO 失败只 ERROR 继续；④frozen 下 exe 同级用户书存在且合法时，查询路由 override 到该文件；dev 下不改变行为；⑤selfcheck 校验包内 `book_version` |
| 8 | ①四主题 × 20 键 **逐键** 等于 `themes.ts` 对应令牌（测试断言）；②`COMMON_QSS` 布局 px 字面量收敛到生成令牌（仅剩 0/0.5/5px 无对应令牌的结构值，允许清单 + 说明）；③改前/改后四主题渲染 QSS 逐字节相同（实测命令输出贴报告） |
| 9 | ①落到监听目录的文件 → 索引更新 + 去抖后调用归档入口（可注入替身断言）；②归档后目标路径 = 源路径的 moved 事件不再触发二次归档（环终止）；③失败条目逐条 `outcome/reason_code/reason` 落 WARNING/ERROR，返回结构可断言、不静默；④`mgr.start_watching()` 自动注入归档回调；`watchdog.auto_archive=false` 时退回只索引 |

## 六、门禁预检

| 门禁 | 预检结论 / 动作 |
|---|---|
| G-010 代码规模 | 当前全绿；`_organize.py` 有效行已接近 400 警告档 ⇒ #9 主体逻辑放新文件 `_watch_archive.py`；新增文件拆分边界清晰 |
| G-013 测试联动 | 业务目录（`scan/`、`manager/`、`manager/organizer`、`query/`）变更必带测试：新增 3 个测试文件 + 2 个既有测试增量 |
| G-031 文档同步 | 改 `scripts/` → `gates.md`；改 `pilotstd/core/` → `core.md`；改 `pilotstd/scan/` → `scan.md`；改 `pilotstd/manager/` → `manager.md`；改 `docs/governance/` → `README.md`。**同批一次写完再跑门禁** |
| G-058 Win 视觉字面量 | 本次不新增 hex/rgb；生成物仍为唯一允许清单。`--check` 扩展 legacy 校验后仍 A=0 |
| G-005/G-011/G-012/G-015/G-047/G-048/G-057/G-061 | 新增日志按中文 + `# i18n-allow`（内部运维日志）；Core 不 import platform/docker；Win UI 不新增中文 UI 文案（#9 新增配置键无 UI 文案） |
| G-059/G-060 | 不改 `config/site_capabilities.yaml` 内容/站点/文档产物；#7 只读比对 |
| 运行门禁 | `bash scripts/check_all.sh --fast --ci`（含 G-058/gen_win_tokens --check/ruff/mypy/pytest） + 定向 pytest + `python -m pytest tests/test_check_docs_drift.py` |
| 打包 | 不改 `desktop/PilotStd.spec`（`config/site_capabilities.yaml` datas 已存在）；如 #7 所需路径与 spec 不符再单独评估，本批默认不动 |

## 七、逐项设计要点（含现状复核）

### #5/#8 主题令牌

- **现状复核（重要，避免重复劳动）**：v0.263.0 已把 `themes.COLOR_SCHEMES` 改为
  `QSS_COLOR_SCHEMES` 生成物派生（`is` 同一映射），5 处历史漂移（light primary、dark primary、
  green text/primary、blue border）已清零；G-058 扫描 `pilotstd/ui/** + main.py` 视觉字面量 A=0。
  ⇒ 本批**不是从零改**，而是补 ledger F.5 的“legacy 回滚路径纳入生成器校验”与“逐项断言”。
- **生成器扩展**：`gen_win_tokens.py --check` 增验 `legacy_qss_colors.json`：
  ①4 主题 × 20 键完备；②`_meta.version` 固定为 `0.262.0`、`_meta.switch` 含回滚开关名；
  ③色值形态白名单（hex/rgba）；④`schemes` 规范化 JSON 的 sha256 等于脚本内固定指纹
  （改快照必须显式改指纹 ⇒ 受控变更，不是第二真相）；⑤legacy 与生成物在已知漂移键上**必须不同**
  （否则回滚快照失去意义，校验报错）。
- **QSS 布局尺寸**：`themes.py` 的 `COMMON_QSS` 把可映射 px（1/2/3/4/6/8/10/12/14/18/20/24/40）
  改为 `{space_*}`/`{ds_radius_*}` 占位符，由生成 `TOKENS` 填充；0/0.5/5px 无对应 Web 令牌、
  9pt/10pt 为 QSS 排版单位，保留为**结构模板受控常量**并写允许清单测试说明（不改字号单位以免视觉变化）。
- **回滚**：保留 `PILOTSTD_LEGACY_QSS=1` + 快照文件；文档明确“仅视觉回归、默认不生效、改快照需改指纹”。

### #6 路由日志路径

- `_LOG_PATH`（模块级常量，`Path(__file__).../logs`）→ `_log_path()`：读取
  `host_paths.current().log_dir / router_v2_decisions.jsonl`，**每次写盘时解析**
  （`host_paths.configure_*` 可能晚于模块 import）；写盘失败仍只 debug（D-8 口径）。
- `main.py` 已在 `_bootstrap_paths_and_env()` 注入 `PathSet`，因此桌面冻结/回退目录天然生效。
- 新增 `router_v2_decisions.jsonl` 文件名常量供测试/文档引用；不新增依赖、不改记录字段。

### #7 Win 能力书版本比对（与 Docker 同规则）

- 规则逐条对齐 `docker/bootstrap_capabilities.py`：
  用户（exe 同级）缺失 + 包内（`_MEIPASS`）合法 → 播种；包内 > 用户 → 备份 → 原子覆盖；
  包内 ≤ 用户 → 不动；同版本 hash 不同 / 任一侧版本非法 → ERROR 保留用户；
  旧用户书无 `book_version` 按 0/旧处理（合法包内书备份+覆盖）；**唯一拒绝启动** = 用户缺失 + 包内非法；
  播种/备份 IO 失败 → ERROR 继续启动（只读 U 盘场景不扩大 fail-fast）。
- 代码：`pilotstd/core/capability_book_version.py`（`book_version` 解析/格式化的 Win 侧唯一实现，
  供 platform bootstrap 与 selfcheck 共用）；`pilotstd/platform/capability_book_bootstrap.py`
  （路径解析 + 比对/备份/原子覆盖 + 启动入口，冻结才执行）；`main.py` 在 logger 之后、CLI/GUI 分支之前调用，
  fatal 弹窗+退出码 1（与 Docker 一致）。
- 运行时读侧：bootstrap 成功且用户书存在/合法时，`main.py` 通过
  `service_cache.set_capabilities_path_override(user_path)` 让查询路由读**用户书**（Docker 的“卷优先”语义）；
  dev / 只读无法播种时保持包内/源码树路径，不引入 Core→platform import。
- **两套实现**是 Docker“不 import pilotstd”、Win“不 import docker”两条硬边界的必然结果；
  用**跨实现矩阵测试**锁同规则（动作 + 文件状态 + 备份名一致），并在文档写明“同契约、双实现、测试对齐”。

### #9 Win 文件监听 → 落盘自动归档

- `FileWatchHandler` 新增可注入 `archive_callback: Callable[[str], dict]` + 去抖
  （`threading.Timer`，默认 2s，事件连发只归档一次；stop 时取消未到期 timer）。
- 索引仍先 upsert（“落盘必有索引”不放弃），随后回调归档；回调异常只 warning，不影响监听线程。
- 门面接线：`BaseFacade.start_watching` → `ScanHandler.start_watching(..., archive_callback=...)`
  → `OrganizeHandler.archive_watched_file(path)`（2 行委托到新 `_watch_archive.archive_watched_file`）。
- `archive_watched_file`：解析文件名 → 计算目标路径（`organizer_svc` 的 `FileMover.normalize_filename`）→
  **目标 == 源 或目标已存在同内容 ⇒ 视为已归档，跳过**（终止 moved 事件环、避免二次通知）→
  否则调 `archive_standards([parsed], notify=False)`（单文件不刷通知；失败/跳过逐条按
  `outcome/reason_code/reason` 记 WARNING/ERROR 并返回结构化结果）。
- 开关：新增 `watchdog.auto_archive`（默认 True，配置键单源 `FACTORY_DEFAULTS`）；false 时只索引
  （保留旧行为，便于排障）。

## 八、风险与回滚

| 风险 | 处理 / 回滚 |
|---|---|
| `COMMON_QSS` 占位符化引入视觉变化 | 改前/改后 4 主题 QSS 逐字节比对（不一致即回退）；单测锁“布局字面量允许清单” |
| #7 两套比对实现漂移 | 跨实现矩阵测试（Win vs Docker）纳入 CI；文档登记“同契约双实现”及改一处必须改另一处/矩阵测试的约束 |
| #7 启动拒绝条件过严 | 严格复刻 Docker 唯一 fail-fast（双缺失+包内非法）；其余冲突只 ERROR；只读 U 盘播种失败不阻断 |
| #9 监听线程归档与主线程 DB 并发/环触发 | 去抖 + 环终止判据 + 目标已存在同内容跳过；归档入口复用既有 `archive_standards` 的单文件调用（收藏链路已同构使用） |
| 文件规模 | #9 主体逻辑放新文件；`_organize.py` 只加 2 行委托（G-010 警告档不留增长） |
| 文档门禁 | 代码定稿后一次性回写 `08/27/scan.md/manager.md/core.md/ui.md/query.md/gates.md/README.md` 再跑 `check_all --fast --ci` |
