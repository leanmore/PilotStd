# 模块文档：核心引擎（Core）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/core/` |
| G-031 映射 | `pilotstd/core/`（2026-09-25 落地：`DOC_SYNC_MAP` 已含该条，改任何 core 文件都会要求同步本文件） |
| 核心类 | `Database` / `ConfigManager` / `CacheManager` / `NotificationManager` |
| 子模块数 | 201 个 `.py`（2026-12-27 归档 PDF 双层化与检索数据模型骨架新增 `db/_migrate_archive_pdf.py`（`archive_pdf_*` 五表，schema v101）；2026-12-23 法规合规 P4 合规审查 MVP 新增 `db/_migrate_compliance_p4.py`（policy/compliance 九表，schema v100）；2026-12-23 法规合规 P3 LLM 接口新增 `db/_migrate_llm.py`（调用日志/双预算/响应缓存，schema v99）与 `config/settings_schema_llm.py`（LLM 设置 schema builder）；2026-12-22 法规合规 v6.4 P1 运行期新增 `db/_migrate_legal_runtime.py`（追平态/来源告警/日请求预算，schema v98）；v6.4 P1 修正新增 `db/_migrate_legal_freshness.py`（双见证时间/来源态/每见证结论，schema v97）；2026-12-21 法规合规 P1-B 新增 `db/_migrate_legal_sync.py`（法规同步台账，schema v96）；2026-12-21 法规合规 P1-A 新增 `db/_migrate_legal_domain.py`（法规域基础表，schema v95）；2026-12-20 WG-06 新增 `db/_migrate_v94_win_query_history.py`（本机查询历史表，schema v94）；2026-12-20 WG-03 新增 `db/_migrate_v93_win_favorites.py`（本机公告收藏表，schema v93）；2026-12-16 PF-01 新增 `db/_migrate_v92_announcement_search.py`（公告本地搜索 FTS5）；2026-12-14 0.274.21 P2-25 新增 `retention_groups.py`（隔离区/指标/批次清理）与 `retention_attachments.py`（公告附件体积策略）；2026-12-11 一致性收口新增 `db/_migrate_v91_root_consistency.py`（replace/rename 意图表）；2026-12-10 账本可信度 D 新增 `db/_migrate_v90_root_relocation.py`（归位意图表）；2026-12-10 B3 新增 `path_rules.py`；2026-12-09 半套机制 B5 新增 `db/_migrate_v89_download_attempts.py`（下载尝试台账）；2026-12-09 半套机制 B3 新增 `db/_migrate_v88_chain_reason_codes.py`（favorite_downloads/task_queue 增 reason_code）；2026-12-09 半套机制 B2 新增 `notification/_log_fields.py`（日志结果字段回填拆出，守 G-049）与 `db/_migrate_v87_notification_delivery_reason.py`；2026-12-09 半套机制 B1 新增 `db/_migrate_v86_announce_fetch_reason.py`（fetch_failures/fetch_task/batch_state 增 `reason_code`）；2026-12-08 归档管道 v2 Win 自检新增 `_self_check.py`（Win 启动后台自检：daemon 线程、只读库/U 盘 skip、报告写 `logs/startup_self_check.json`、不 import Qt/FastAPI、不阻断启动）；2026-12-07 Win 能力书版本契约新增 `capability_book_version.py`（`YYYYMMDD.N` 解析/格式化唯一实现，Win 启动比对与打包自检共用）；2026-12-06 周期任务单飞锁新增 `task_single_flight.py`（进程级按 task_name 单飞锁：cron 与 manual 共用一把锁，后到轮落 `skipped=locked`；纯标准库，无 Qt/docker 依赖）；2026-12-05 名称回填运维收口 v0.267.0 新增 `validity_part_family.py`（分部族名推导 + 有界 `.1` 语义候选）、`task_history_fallback.py`（执行历史写库失败兜底链：直连/spool）与 `db/_migrate_v84_validity_std_name_source.py`（`std_name_source` 来源标记）；2026-12-04 标准代号归一/别名层 v0.265.0 新增 `std_code_alias.py`（双体系 `ANSI/API`→`API`、EN 采纳族检索变体、`NBSHT`/`JBZQ`/`TCCSAS` 缩写归一、脏前缀标记；查询/回填/扫描共用，为守 G-010 独立成模块）；2026-12-03 Win 启动崩溃修复新增 `notification/_builders_registry.py`（14 构建器静态注册表，打包可见性固化）与 `selfcheck.py`（`PilotStd.exe --selfcheck` 打包产物自检）；2026-12-03 有效性名称静默回填新增 `validity_name_backfill.py`（空名行按 `last_checked_at` 取批 → L2 实时查询 → 只补 `std_name`，见下文「有效性名称静默 L2 回填」）；2026-12-02 有效性/扫描通知颗粒度修复 v0.254.0 新增 `db/_migrate_v82_validity_std_name.py`（`standard_validity` 名称列 + 四源回填）与 `validity_checker_support.py`（名称回退链/列兼容辅助，从 `validity_checker.py` 拆出守 G-010）；2026-12-02 架构底座 B0.5 新增 `config/host_paths.py`（宿主路径端口 StoragePathsPort：PathSet/Resolver/configure/current）与 `config/dpapi.py`（Windows DPAPI 凭据保护：win32crypt 优先、ctypes 直调 crypt32 兜底）；2026-12-02 B0.6 网络底座新增 `network_errors.py`（网络错误分类纯函数：异常/状态码/文案 → `timeout/connection/blocked/permission/not_found/server/unknown` + 可重试判定，经 `download_reason()` 单向对齐下载链既有 `reason_code`）；2026-12-01 通知微修 v0.246.0 新增 `notification/_builders_auto_backup.py`（`auto_backup` 三态级别构建器，从 `_builders_system.py` 拆出守 G-049）；2026-12-01 整合：任务链路指标 v81 新增 `task_reason.py`（失败原因分类/摘要/脱敏）与 `db/_migrate_v81_task_chain_metrics.py`（执行历史维度 + 管道阶段指标；原 lane 编号 v80 与主线 pipeline_items 撞号后顺延）；2026-12-01 逐条状态 v80 新增 `db/_migrate_v80_pipeline_items.py`（逐条状态子表 + 收藏链阶段列，原 lane v79 与通知硬化撞号后顺延）；2026-12-01 通知硬化 v79 新增 `db/_migrate_v79_notification_log_level.py`（通知日志 level 列）与 `notification/_builders_announce.py`（公告构建器拆出守 G-010）；2026-11-30：查询输入容错新增 `query_input.py`（`parse_query_input` 四形态识别 + `std_utils.parse_std_number` 内嵌编号兜底）；2026-11-29：任务可观测性 v78 新增 `db/_migrate_v78_task_run_observability.py`；同月下载能力表 v77 新增 `db/_migrate_v77_download_capability.py`；更早：数据完整性周巡检 `notification/_builders_monitor.py`、备份演练 `notification/_builders_backup_drill.py`、通知颗粒度拆分 `notification/_builders_archive.py` + `notification/_builders_system_health.py`、批次10 `std_utils_asme.py` + `std_number_format.py`、`validity_log.py` + `db/_migrate_v76_validity_check_log.py`、`notification/_log_scope.py`、`db/_migrate_v75_validity_queue.py`、`db/_migrate_v74_repair_validity_keys.py`、`archive_reconcile.py`、`db/_migrate_v72_announcement_dedupe.py`；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-12-03**；顶层 = 3 个包 config / db / notification + 27 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |
| Schema 版本 | `CURRENT_SCHEMA_VERSION = 94`（v93＝`win_announcement_favorites`：Win本机公告收藏标准号主键、last_record_id仅快照、无user_id/不引用Web表；受控回滚downgrade_v93仅删新表；`db/_constants.py`；v92＝新增 `announcement_search_fts`（公告本地搜索 FTS5，PF-01；稀疏库缺公告表/所需列时跳过索引触发器，不阻断启动）；v91＝新增 `root_consistency_intents`（P2-19 replace/P2-20 rename）；v90＝新增 `root_relocation_intents`（库根归位意图/回滚，D 批）；v89＝新增 `download_attempts` 下载尝试台账（半套机制 B5）；v88＝favorite_downloads/task_queue 增 `reason_code`（半套机制 B3）；v87＝`notification_log` 增 `reason_code`（半套机制 B2：投递失败原因码）；v86＝fetch_failures/fetch_task/batch_state 增 `reason_code`（半套机制 B1）；v85＝`doc_index` 资料登记 + `file_index` 缺件软删字段（归档管道 v2，2026-12-09）；v84＝`standard_validity` 增 `std_name_source TEXT`（名称来源标记：分部族名可追溯/可回滚，2026-12-05）；v83＝`standard_validity` 增 `name_backfill_attempted_at TEXT`（名称回填轮转，修复队头饥饿，2026-12-03）；v82＝`standard_validity` 增 `std_name` + 四源保守回填（有效性通知名称缺口，2026-12-02）；v81＝任务链路指标（`task_execution_history` 增 `partial`/`reason_code`/`summary`/四计数；`pipeline_runs` 增 `stage_metrics`/`outcome`/`finished_at`/`trigger`；v80 的 `pipeline_items` 逐条状态继续复用、不另建表）；v80＝`pipeline_items` 逐条状态子表 + `favorite_downloads` 补阶段三列（逐条状态 D-01~D-06）；v79＝`notification_log` 补 `level` 列 + 历史行保守回填（N-01，写入端落真实业务级别）；v78＝`task_execution_history` 补 `started_at`/`trigger` 并放宽 `status` 允许 `skipped`；v77＝下载能力三表（`download_site` / `download_type` / `site_download_capability`）+ seed；v75＝`validity_check_queue` 队列；v74＝`standard_validity` 畸形键修复；v73＝时间字符串 ISO 化；v72＝公告记录去重 + `standard_count` 重算） |

| 子模块数 | 166 个 `.py`（2026-12-03 名称回填轮转 v0.261.0 新增 `db/_migrate_v83_name_backfill_rotation.py`（`standard_validity.name_backfill_attempted_at` 轮转列，修复队头饥饿）；2026-12-03 有效性名称静默回填新增 `validity_name_backfill.py`（空名行按 `last_checked_at` 取批 → L2 实时查询 → 只补 `std_name`，见下文「有效性名称静默 L2 回填」）；2026-12-02 有效性/扫描通知颗粒度修复 v0.254.0 新增 `db/_migrate_v82_validity_std_name.py`（`standard_validity` 名称列 + 四源回填）与 `validity_checker_support.py`（名称回退链/列兼容辅助，从 `validity_checker.py` 拆出守 G-010）；2026-12-02 架构底座 B0.5 新增 `config/host_paths.py`（宿主路径端口 StoragePathsPort：PathSet/Resolver/configure/current）与 `config/dpapi.py`（Windows DPAPI 凭据保护：win32crypt 优先、ctypes 直调 crypt32 兜底）；2026-12-02 B0.6 网络底座新增 `network_errors.py`（网络错误分类纯函数：异常/状态码/文案 → `timeout/connection/blocked/permission/not_found/server/unknown` + 可重试判定，经 `download_reason()` 单向对齐下载链既有 `reason_code`）；2026-12-01 通知微修 v0.246.0 新增 `notification/_builders_auto_backup.py`（`auto_backup` 三态级别构建器，从 `_builders_system.py` 拆出守 G-049）；2026-12-01 整合：任务链路指标 v81 新增 `task_reason.py`（失败原因分类/摘要/脱敏）与 `db/_migrate_v81_task_chain_metrics.py`（执行历史维度 + 管道阶段指标；原 lane 编号 v80 与主线 pipeline_items 撞号后顺延）；2026-12-01 逐条状态 v80 新增 `db/_migrate_v80_pipeline_items.py`（逐条状态子表 + 收藏链阶段列，原 lane v79 与通知硬化撞号后顺延）；2026-12-01 通知硬化 v79 新增 `db/_migrate_v79_notification_log_level.py`（通知日志 level 列）与 `notification/_builders_announce.py`（公告构建器拆出守 G-010）；2026-11-30：查询输入容错新增 `query_input.py`（`parse_query_input` 四形态识别 + `std_utils.parse_std_number` 内嵌编号兜底）；2026-11-29：任务可观测性 v78 新增 `db/_migrate_v78_task_run_observability.py`；同月下载能力表 v77 新增 `db/_migrate_v77_download_capability.py`；更早：数据完整性周巡检 `notification/_builders_monitor.py`、备份演练 `notification/_builders_backup_drill.py`、通知颗粒度拆分 `notification/_builders_archive.py` + `notification/_builders_system_health.py`、批次10 `std_utils_asme.py` + `std_number_format.py`、`validity_log.py` + `db/_migrate_v76_validity_check_log.py`、`notification/_log_scope.py`、`db/_migrate_v75_validity_queue.py`、`db/_migrate_v74_repair_validity_keys.py`、`archive_reconcile.py`、`db/_migrate_v72_announcement_dedupe.py`；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-12-03**；顶层 = 3 个包 config / db / notification + 26 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |
| Schema 版本 | `CURRENT_SCHEMA_VERSION = 83`（`db/_constants.py`；v83＝`standard_validity` 增 `name_backfill_attempted_at TEXT`（名称回填轮转，修复队头饥饿，2026-12-03）；v82＝`standard_validity` 增 `std_name` + 四源保守回填（有效性通知名称缺口，2026-12-02）；v81＝任务链路指标（`task_execution_history` 增 `partial`/`reason_code`/`summary`/四计数；`pipeline_runs` 增 `stage_metrics`/`outcome`/`finished_at`/`trigger`；v80 的 `pipeline_items` 逐条状态继续复用、不另建表）；v80＝`pipeline_items` 逐条状态子表 + `favorite_downloads` 补阶段三列（逐条状态 D-01~D-06）；v79＝`notification_log` 补 `level` 列 + 历史行保守回填（N-01，写入端落真实业务级别）；v78＝`task_execution_history` 补 `started_at`/`trigger` 并放宽 `status` 允许 `skipped`；v77＝下载能力三表（`download_site` / `download_type` / `site_download_capability`）+ seed；v75＝`validity_check_queue` 队列；v74＝`standard_validity` 畸形键修复；v73＝时间字符串 ISO 化；v72＝公告记录去重 + `standard_count` 重算） |

| 子模块数 | 151 个 `.py`（2026-11-29 密钥治理新增 `config/secrets.py`（密钥来源/敏感判定/掩码 SSOT）；2026-11-29 数据完整性周巡检新增 `notification/_builders_monitor.py`（数据对账告警构建器）；2026-11-25 批次10 新增 `std_utils_asme.py`（ASME 分类字母/系列词解析）与 `std_number_format.py`（标准号表示唯一实现）；再上一轮新增 `validity_log.py` + `db/_migrate_v76_validity_check_log.py`（检查病历，2026-11-07）；上一轮 `notification/_log_scope.py`（日志用户/系统可见性）；上一轮 `db/_migrate_v75_validity_queue.py`（选中文件检查队列）；再上一轮 `db/_migrate_v74_repair_validity_keys.py`（validity 畸形键修复）；上一轮新增 `archive_reconcile.py`（启动归档对账，C-2，2026-11-05）；再上一轮 `db/_migrate_v72_announcement_dedupe.py`（公告记录去重 + `standard_count` 重算，2026-11-03）；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-11-07**；顶层 = 3 个包 config / db / notification + 23 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |

| 子模块数 | 145 个 `.py`（2026-11-29 新增 `notification/_builders_backup_drill.py`（备份可恢复性演练通知，复用 `auto_backup` 事件的 `mode=drill` 分支）；2026-11-25 批次10 新增 `std_utils_asme.py`（ASME 分类字母/系列词解析）与 `std_number_format.py`（标准号表示唯一实现）；再上一轮新增 `validity_log.py` + `db/_migrate_v76_validity_check_log.py`（检查病历，2026-11-07）；上一轮 `notification/_log_scope.py`（日志用户/系统可见性）；上一轮 `db/_migrate_v75_validity_queue.py`（选中文件检查队列）；再上一轮 `db/_migrate_v74_repair_validity_keys.py`（validity 畸形键修复）；上一轮新增 `archive_reconcile.py`（启动归档对账，C-2，2026-11-05）；再上一轮 `db/_migrate_v72_announcement_dedupe.py`（公告记录去重 + `standard_count` 重算，2026-11-03）；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-11-07**；顶层 = 3 个包 config / db / notification + 23 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |

| 子模块数 | 147 个 `.py`（2026-11-29 通知颗粒度批次新增 `notification/_builders_archive.py`（归档族构建器）与 `notification/_builders_system_health.py`（投递健康族构建器），均从既有构建器拆出以守 G-049；更早：2026-11-25 批次10 新增 `std_utils_asme.py`（ASME 分类字母/系列词解析）与 `std_number_format.py`（标准号表示唯一实现）；再上一轮新增 `validity_log.py` + `db/_migrate_v76_validity_check_log.py`（检查病历，2026-11-07）；上一轮 `notification/_log_scope.py`（日志用户/系统可见性）；上一轮 `db/_migrate_v75_validity_queue.py`（选中文件检查队列）；再上一轮 `db/_migrate_v74_repair_validity_keys.py`（validity 畸形键修复）；上一轮新增 `archive_reconcile.py`（启动归档对账，C-2，2026-11-05）；再上一轮 `db/_migrate_v72_announcement_dedupe.py`（公告记录去重 + `standard_count` 重算，2026-11-03）；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-11-29**；顶层 = 3 个包 config / db / notification + 23 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |
| Schema 版本 | `CURRENT_SCHEMA_VERSION = 76`（`db/_constants.py`；v75＝`validity_check_queue` 队列；v74＝`standard_validity` 畸形键修复；v73＝时间字符串 ISO 化；v72＝公告记录去重 + `standard_count` 重算） |

| 子模块数 | 147 个 `.py`（2026-11-29 新增 `db/_migrate_v77_download_capability.py`（下载能力三表，见 `docs/reference/download-pipeline.md` §9）；2026-11-25 批次10 新增 `std_utils_asme.py`（ASME 分类字母/系列词解析）与 `std_number_format.py`（标准号表示唯一实现）；再上一轮新增 `validity_log.py` + `db/_migrate_v76_validity_check_log.py`（检查病历，2026-11-07）；上一轮 `notification/_log_scope.py`（日志用户/系统可见性）；上一轮 `db/_migrate_v75_validity_queue.py`（选中文件检查队列）；再上一轮 `db/_migrate_v74_repair_validity_keys.py`（validity 畸形键修复）；上一轮新增 `archive_reconcile.py`（启动归档对账，C-2，2026-11-05）；再上一轮 `db/_migrate_v72_announcement_dedupe.py`（公告记录去重 + `standard_count` 重算，2026-11-03）；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-11-07**；顶层 = 3 个包 config / db / notification + 23 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |

| 子模块数 | 147 个 `.py`（2026-11-29 新增 `notification/_builders_backup_drill.py`（备份可恢复性演练通知，复用 `auto_backup` 事件的 `mode=drill` 分支）与 `db/_migrate_v77_download_capability.py`（下载能力三表 v77）；2026-11-25 批次10 新增 `std_utils_asme.py`（ASME 分类字母/系列词解析）与 `std_number_format.py`（标准号表示唯一实现）；再上一轮新增 `validity_log.py` + `db/_migrate_v76_validity_check_log.py`（检查病历，2026-11-07）；上一轮 `notification/_log_scope.py`（日志用户/系统可见性）；上一轮 `db/_migrate_v75_validity_queue.py`（选中文件检查队列）；再上一轮 `db/_migrate_v74_repair_validity_keys.py`（validity 畸形键修复）；上一轮新增 `archive_reconcile.py`（启动归档对账，C-2，2026-11-05）；再上一轮 `db/_migrate_v72_announcement_dedupe.py`（公告记录去重 + `standard_count` 重算，2026-11-03）；**口径**：`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`、不含 `__pycache__`；**截至 2026-11-07**；顶层 = 3 个包 config / db / notification + 23 个直属模块。**该行由 G-048 门禁锁定**——增删包内 `.py` 必须同批改本行，否则提交被阻断） |
| Schema 版本 | `CURRENT_SCHEMA_VERSION = 77`（`db/_constants.py`；v77＝下载能力三表（`download_site` / `download_type` / `site_download_capability`）+ seed；v75＝`validity_check_queue` 队列；v74＝`standard_validity` 畸形键修复；v73＝时间字符串 ISO 化；v72＝公告记录去重 + `standard_count` 重算） |
| 状态 | 活跃 |

## 模块职责

PilotStd 三端（CLI / WinUI / Docker）共享的基础设施层：数据库封装与迁移、配置持久化、缓存、通知分发、安全（密钥/密码哈希/路径防护）与通用工具。被 `pilotstd/manager/`、`pilotstd/query/`、`docker/` 等上层模块统一引用，是引擎的"地基"。

## 跨模块：能力书热加载与配额对齐（2026-12-06，v0.271.0 能力书回写 P0）

> 本模块**不含**能力书逻辑；此处只登记「由 Core 设施承载」的横切事实，避免 `08`/`27` 与
> `query.md` 的口径在 Core 文档里断链（任务包 E 要求）。

- **写回**：能力书 `config/site_capabilities.yaml` 的受控写回是文件型维护 op
  `pilotstd/monitor/capability_book_apply.py`（YAML round-trip + 文件备份 + 原子替换 + 审计），
  详见 `monitor.md` / `maintenance.md`；
- **热加载 + 配额**：`RoutingService` 单例按 `(path, mtime_ns, size)` 失效重建、
  `QuotaManager` 按站点集保留已用计数，实现在 `pilotstd/query/routing/service_cache.py`，
  详见 `query.md`「能力书热加载与配额对齐」；
- **复用的 Core 设施**：任务执行历史 `core/task_status.py`（`observe_task_run`）、
  审计 `core/audit.py`（`CAPABILITY_BOOK_APPLY` 由 op 写 `audit_logs`）、数据库封装 `core/db`；
  **不新增 core 模块**（G-048 子模块数不变，仍 173）。

## 架构

```
pilotstd/core/
│
├── db/                        # 数据库封装 + 版本迁移
│   ├── database.py            # Database：sqlite3 封装（WAL + 外键 + 线程本地连接 + 迁移执行）
│   ├── migrations.py          # 迁移注册表（装饰器 migration(N) 注册，按版本顺序执行）
│   ├── _constants.py          # CURRENT_SCHEMA_VERSION + MIGRATIONS 字典
│   ├── _migration_checksum.py # 迁移校验和（防篡改/防回潮；源码口径清单；四级：通过/自愈/阻断）
│   ├── migration_checksums.json # 迁移源码口径 checksum 清单（源码/冻结统一；测试守护）
│   └── _migrate_*.py          # v2~v84 各版本迁移实现（大版本拆分独立文件，控 G-010）
│                              # 分段文件：_migrate_v2_v15 / _v16_v49 / _v31_plus /
│                              # _v37_plus / _v44 / _v50 ~ _v60（最新 v60 删 user_favorites 死列）
│
├── config/                    # 配置管理
│   ├── manager.py             # ConfigManager：点分隔 JSON 持久化 + 原子替换 + 环境变量覆盖层
│   ├── paths.py               # get_data_dir / get_db_path / get_library_root（只消费宿主端口结果）
│   ├── host_paths.py          # **StoragePathsPort（2026-12-02，B0.5 V3）**：PathSet + Resolver 协议 +
│   │                          #   configure/current；frozen/APPDATA 策略已迁至 `platform/portable_paths.py`
│   ├── dpapi.py               # **Windows DPAPI 凭据保护（2026-12-02，B0.5）**：win32crypt 优先、
│   │                          #   ctypes 直调 crypt32.dll 兜底；密文前缀 `DPAPI1:`，旧明文一次性升级
│   ├── secrets.py             # 密钥治理 SSOT（2026-11-29）：敏感键/环境变量映射/掩码/来源解析；
│   │                          #   crypto（落盘加密）、API（回显掩码）、通知凭据都从这里派生
│   ├── crypto.py              # Fernet Key 管理与加密解密；**Windows 分支用 DPAPI 保护 `.fernet_key`**
│   │                          #   （B0.5：读取顺序 DPAPI 密文 → 旧明文；升级成功保留 `.fernet_key.bak`；
│   │                          #   Linux/CI 仍为明文 + 0600，行为不变）；二进制密文禁止 strip、
│   │                          #   密钥写入用临时文件 + `os.replace` 原子替换
│   │                          #   ⚠️ **密钥不落日志**（2026-10-17，体检 D-21）：首次生成密钥时
│   │                          #   原实现 `logger.info("【重要】请立即备份此 Key: %s", key.decode())`
│   │                          #   会把 Fernet **主密钥明文**写进 `logs/` 与容器日志 ⇒ 能读日志者
│   │                          #   可解密 config.json 里全部敏感字段（凭据/令牌/密码）。
│   │                          #   现改为"密钥**文件路径** + sha256 前 12 位指纹"，备份照路径做，
│   │                          #   指纹只用于核对两份备份是否同一把。
│   ├── defaults.py            # 默认配置
│   ├── migrate.py             # 配置迁移
│   ├── service.py             # 配置读写服务（Web/Win 共用）
│   └── settings_schema.py     # 配置 Schema 校验（含 tasks.* 定时任务登记表：
│                              #   auto_scan / auto_announce / date_reminder /
│                              #   auto_health_check / auto_archive_retry 各一对
│                              #   enabled+cron；2026-09-25 补登 auto_archive_retry_*）
│
├── notification/              # 通知系统
│   ├── manager.py             # NotificationManager：事件 → 渠道分发 + 聚合装配（**包根改为惰性导出**，见下行；**构建器映射改为 per-event 隔离初始化**，2026-12-03 v0.260.0：单事件坏 ref 只禁用该事件，有效行 ≤340 守 G-049）
│   ├── _builders_registry.py  # **构建器静态注册表（2026-12-03，v0.260.0）**：静态 import 14 个 `_builders_*` 模块 → `builder_ref` 注册表；`event_spec.builder_callable()` 优先查表（importlib 仅兼容兜底）；47 ref 0 missing 由 `--selfcheck`/单测断言；解决 v0.259.0 Release 缺 `_builders_monitor` 启动崩溃
│   ├── __init__.py            # 包根惰性导出：`NotificationManager` 改为**取用时才 import**（2026-10-03 步 B D3）——此前"导入本包"即拖入通知全栈（构建器/渠道/凭证），`config/defaults` 派生订阅规则时会被牵连；现 import 期只剩 channel/events 链
│   ├── _manager_ops.py        # 日志/查询/清理/WS 广播（组合式 NotificationOps，2026-09-26 拆出）
│   ├── _dispatcher.py — 事件分发；**阶段 D 可见性解耦**（2026-10-03）
│   │    关闭投递（`_enabled=False`）时仍写 `notification_log`（status=`skipped`，不调用渠道
│   │    `send()`、不进投递健康统计）；回滚开关 `NOTIFY_RECORD_WHEN_DISABLED=v0`。
│   ├── telegram_receiver.py — TG 接收通道（B2b-3，2026-10-03）
│   │    长轮询（默认，应用主动拉取，不需要对外地址）与 webhook（走 B2b-1 端点）双模式；
│   │    `receive_mode` 是**运行时配置**（`defaults.py`），**不进 channel_spec**。
│   │    线程生命周期由 `NotificationManager.start/stop_telegram_receiver()` 管理，
│   │    `shutdown()` 收停；**不在构造时自动启动**（桌面端/测试不连外网）。
│   ├── callback_service.py / callback_store.py — 回调闭环与持久化幂等（B2b，2026-10-03）
│   │    `handle_callback`：解析 token（仅用于定位密钥）→ 验签 → **持久化幂等** → 服务端角色
│   │    授权 → 执行动作（ignore/snooze 写 ack_status；retry 请求重投）。
│   │    `LogBackedReplayGuard`：复用 `notification_log`（`correlation_id` 存事件号、
│   │    `event_type='callback'`、`sent_at` 供 TTL 清理）⇒ **无新建表、无迁移号**。
│   │    **T-43（2026-10-17）企微入站**：`wechat` 支的凭据是**企业级一套**（token/EncodingAESKey/
│   │    corpid，不是按用户隔离的 `secret`），载荷是**密文 XML** ⇒ 先解密（`_parse_wechat_payload`）
│   │    再由 `FromUserName` 反查本地用户（`_resolve_target_by_actor`，逐用户比对 `touser`，
│   │    候选集来自 `users` 表故有界）；此后与本文件其余部分**同一条路径、同一个出口**。
│   │    `verify_wechat_url`：GET URL 验证（验签 → 解密 echostr → 返回明文），端点直接回显。
│   ├── wechat_crypto.py — 企业微信回调加解密（WXBizMsgCrypt 等价实现，**T-43**，2026-10-17）
│   │    ⚠️ **身份不猜（2026-10-17 修正）**：`callback_service._resolve_target_by_actor` 要求
│   │    报文里的 `FromUserName`（企微 userid）**恰好**匹配一个用户配置的 `touser`：
│   │    匹配 0 个（未登记）或 >1 个（两人填了同一 userid ⇒ 配置歧义）**一律拒绝**。
│   │    原实现在"`users` 表只有一行"时回退认领该用户，会把**未知企微用户**的点击记成
│   │    "我们的用户点的"并按该用户角色执行动作（管理员即等于放行）。企微本就能区分用户，
│   │    只是载体不同（不是回调 URL 里的 `log_id:user_id`，而是报文 `FromUserName`）⇒ 不该猜。
│   │    ⚠️ **回调字段以实证为准（2026-10-17 修正）**：`parse_envelope` 的企微分支此前**优先取
│   │    `TaskId`**——那是照文档推断的字段。本地可运行的参考实现（`D:/mp插件/MoviePilot-src/
│   │    app/modules/wechat/__init__.py:179-207`）只认：`MsgType=event` **且** `Event=click` ⇒ 取
│   │    **`EventKey`**（其注释明写「event 事件只有 `click` 才有效，`enter_agent` 无效」）；
│   │    `MsgType=text` ⇒ 取 `Content`；其余形态**一律不产生动作**。`TaskId` 已移除。
│   │    `WeChatCrypto(token, encoding_aes_key, receive_id)`：`check_signature`（SHA1 +
│   │    `hmac.compare_digest` 常量时间）、`decrypt_message`/`encrypt_message`（AES-256-CBC，
│   │    `iv=key[:16]`，明文 = random(16B)+长度(4B,大端)+msg+receiveid，**PKCS#7 按 32 字节块**）、
│   │    `verify_url`（GET）、`decrypt_envelope`（从 XML 取 `<Encrypt>` 再验签解密）。
│   │    解密后**必须**比对 `receiveid`（企微为 corpid），不匹配即拒——否则"发给别的企业的密文"
│   │    可被重放到本端点。**加密函数是本模块的一部分而非测试专用**：离线无官方测试向量，
│   │    算法正确性由"自加密→自解密往返"锁定（`tests/unit/core/notification/test_wechat_crypto.py`），
│   │    且后续"被动回复"（加密 XML 响应）需要它。失败路径一律抛 `WeChatCryptoError` 并记
│   │    `logger.warning`，绝不静默放行。
│   ├── user_moments.py — 用户时刻清单（**第二 SSOT**，阶段 C，2026-10-03）
│   │    36 个 Docker 侧用户时刻（逐行转录自 00-framework §1.1），提供
│   │    `moments_without_event()` / `events_without_moment()` / `unknown_event_keys()`；
│   │    声明的例外（#5 无事件、3 个多余事件无时刻）写成常量，放宽必须同时改常量与测试。
│   ├── callback.py — 回调验签/动作授权/防重放骨架（阶段 B 基础先行，2026-10-03）
│   │    `verify_callback`（**四家**逐渠道：telegram/dingtalk/feishu 用 `secret`；wechat 用
│   │    `credentials` 三件套——签名覆盖的是**密文本身**而非报文哈希，T-43 2026-10-17）、
│   │    `authorize_action`（仅管理员；角色必须来自服务端，不信任载荷身份）、
│   │    `ReplayGuard`（进程内幂等窗口，接口可换成 DB 实现）、`parse_envelope`（载荷归一；
│   │    企微取解密后 XML 的 `TaskId`/`EventKey` + `FromUserName`）。
│   │    **不含公网端点**：`POST /api/notification/callback/{channel}` 属 B2b（需部署侧定对外地址）。
│   ├── channels/feishu.py — 飞书渠道：**签名校验已实现**（2026-10-03）
│   │    配了签名密钥时请求体带 `timestamp`（秒）+ `sign`；算法为
│   │    `base64(HMAC-SHA256(key="timestamp\nsecret"))`——与钉钉**互换 key/msg 布局**，勿互相套用。
│   ├── interaction.py — 交互能力底座（阶段 B 基础先行，2026-10-03）
│   │    `ChannelCapabilities`（能否回调/能否编辑/编辑锚点/说明键）+ `MessageHandle`
│   │    （渠道无关改写句柄 `(channel, anchor, value)`；锚点闭集 `message_id` / `out_track_id`）。
│   │    渠道 `capabilities` 如实声明：TG 可回调+可编辑；钉钉/飞书可回调不可编辑（缺口 6 /
│   │    Webhook 形态无 message_id）；企微两者皆不启用（缺口 1/2 未闭合）。
│   ├── channels/dingtalk.py — 钉钉渠道：**双读**（阶段 S，2026-10-03）
│   │    旧形态＝群机器人 Webhook + 可选加签（逐字保留）；企业级形态＝应用凭证 + 机器人编码
│   │    + 卡片模板 ID + 群会话 ID，经 `/v1.0/oauth2/accessToken` 取令牌后创建并投递互动卡片。
│   │    优先级：企业级字段齐全 ⇒ 企业级；否则回落 Webhook；两者都配 ⇒ 企业级优先（记一行 info）。
│   │    卡片负载结构在渲染层（`renderer.DingTalkCardRenderer.render_card`），渠道层只负责投递。
│   │    **边界（勿动）**：本表按**数据字典**口径维护——中文是 i18n 真实标题的匹配契约，
│   │    不是文案；不 i18n 化、不进 G-047 基线、不做逐行豁免（理由见文件头）。
│   ├── tiered.py — 分档节流与耗时埋点（阶段 B3，2026-10-03）
│   │    `LONG_STAGE_SECONDS=30`（与桌面熔断窗口同源）/ `LONG_STAGE_THROTTLE_SECONDS=60`
│   │    （`platform/notify.py` 的 W3 常量**引用本值** ⇒ 两端一致、无第二份 60）；
│   │    `TieredThrottle`（长阶段同主题 60 秒一条）/ `tier_of`（**只升档不降档**）/\
│   │    `build_context`（耗时并入 `notification_log.task_context` JSON，**无需迁移号**）。
│   ├── _topic_index.py（顶层）— 主题索引数据（2026-10-03 从 notification_aggregator 拆出）
│   │    `_TOPIC_BY_EVENT`（41 条 i18n 标题→主题）+ `_LEGACY_TOPIC_KEYWORDS`（10 组跨语言兜底）。
│   │    **领域数据字典、非文案、勿 i18n**（详见该文件头）。
│   ├── notification_aggregator.py（顶层）— 桌面聚合适配层；2026-10-03 新增公开 `topic_of(title, body)`
│   │                            # （`_extract_topic` 的只读入口），供托盘分档节流与聚合分组**同源**
│   ├── _suppression_queue.py  # 静音时段暂存与补发（组合式 SuppressionQueue：判静音/入队/到期补发；2026-10-03 步 C B1 从 manager.py 拆出，manager 保留同名薄转发与白名单再导出）
│   ├── _dispatcher.py         # 发送编排（模块级函数 send_event/validate_message/do_send/send_now/record_delivery/send_delivery_alert，宿主入参；2026-10-03 步 C B2 从 manager.py 拆出，manager 只留同名一行委托）
│   │                          # **N1（2026-10-24 裁决）**：`do_send` 的静音分支按 `msg.level` 分流——`warning`/`error` 绕过静音直接发送（静音只拦 info），否则"延后告警"等于没告警；回归见 `tests/unit/core/notification/test_dispatcher_quiet_bypass.py`
│   ├── （2026-10-05 P2 分段接入 · 二）：**飞书**（`channels/feishu.py`）已接入——卡片是 `elements[]`，
│   │   故 `_split_card()` **按元素装填**成多张卡片（单元素超预算时对该元素 `content` 走
│   │   `split_for_channel`），第 2 张起在末元素追加「续 N/M」；`_send_card()` 承载原请求/判定。
│   │   ⇒ **四渠道（telegram / wecom / dingtalk / feishu）全部接入分段**，超长不再整条发出去
│   ├── （2026-10-05 P2 分段接入 · 一）：**企业微信**（`channels/wechat.py`，**2048 字节**口径）
│   │   与**钉钉群机器人**（`channels/dingtalk.py::_send_webhook`，4000 字符保守值）已接入
│   │   `split_for_channel`——`send()` 内按段循环、抽出 `_send_segment` / `_send_webhook_text`
│   │   承载原请求与响应判定（**任一段失败即整体失败，不静默丢段**）；未超长时单段（零行为变更）。
│   │   **飞书**（卡片 `elements[]`，需按元素分片）**待接**，见统筹日程 P2 备注
│   ├── channels/              # wechat / feishu / dingtalk / telegram 渠道适配
│   │   └── base.py            # **统一重试/限流退避基座**（2026-10-17）：重试此前只长在 telegram
│   │                          #   （该文件 27 处相关命中），dingtalk/feishu/wechat 各 0~1 处 ⇒
│   │                          #   同样一次 429/抖动，只有 telegram 退避重试、其余三家当场丢通知。
│   │                          #   现提升为基座：`_with_retry`（统一节奏 + 最多 3 次 + 成功后清错误去重）、
│   │                          #   `parse_retry_after`（服务端建议等待优先，上限 60s）、
│   │                          #   `is_retryable_http_status`（429/5xx）、`looks_rate_limited`（限流关键词兜底）、
│   │                          #   `_log_dedup`（同错误 120s 内只记一次）。**四家渠道均已接入**；
│   │                          #   各渠道 `_post_*_once` 为单次尝试的兼容入口，重试只在 send 路径。
│   │                          #   ⚠️ 限流**错误码未逐家取证**（钉钉官方文档 JS 渲染取不到正文）⇒ 现按关键词
│   │                          #   兜底；取证到具体 errcode/code 后应改为按码判定。
│   ├── （2026-10-06 · **阶段 3 · Step 4 ③：飞书企业应用形态 + 消息编辑**）：此前飞书**只有机器人 Webhook**
│   │   （可发卡片但**拿不到 `message_id`** ⇒ 不能编辑）。本次按第三方实证（`ui-beam-9/larkmessager/client.py`）
│   │   补齐应用形态：
│   │   ①`FeishuChannel` 构造签名扩为 `(webhook_url, secret, app_id, app_secret, receive_id, receive_id_type)`
│   │   （与 `channel_spec.ctor` 同序；`ctor_required=()`）；
│   │   ②发送：`POST /open-apis/auth/v3/tenant_access_token/internal` 取 token（6900 秒缓存）→
│   │   `POST /open-apis/im/v1/messages?receive_id_type=…`（**`content` 必须是 JSON 字符串**）⇒
│   │   **留存 `message_id` 到 `msg.channel_message_ids["feishu"]`**（沿用阶段 1c 既有列，不新增存储）；
│   │   ③编辑：**遵循基类契约** `edit_message(MessageHandle, NotificationMessage)`（与 Telegram 同款，
│   │   用 `ANCHOR_MESSAGE_ID` 定位）→ `PATCH /open-apis/im/v1/messages/{message_id}`（`code==0` 为成功）；
│   │   ④两形态都配好 ⇒ **优先应用形态**（与 `status_rule` 分支序、前端提示同源）；
│   │   ⑤**G-010 拆分**：`channel_spec.py` 因双形态声明涨到 542 行 ⇒ 声明块迁至 `channel_spec_data.py`
│   │   （数据类留在 `channel_spec.py`，末尾**延迟导入**声明以避免循环；对外 API 与 B 类审计改读声明模块）
│   ├── （2026-10-06 · **阶段 3 · Step 4 ①：企微应用形态 + 模板卡片**）：实测发现企微渠道**此前只实现了
│   │   Webhook 形态**（`WechatChannel(webhook_url)`），spec 里声明的 `corpid/agentid/corpsecret`
│   │   **从未被构造使用** ⇒ 本次补齐应用形态：
│   │   ①`WechatChannel` 构造签名扩为 `(webhook_url, corpid, agentid, corpsecret, proxy_url, touser)`
│   │   （与 `channel_spec.ctor` **逐项同序**；`ctor_required=()` ⇒ 可用性由 `forms`/`status_rule` 判定）；
│   │   ②应用形态：`cgi-bin/gettoken` 取 `access_token`（6900 秒缓存）→ `cgi-bin/message/send`
│   │   （`msgtype=template_card` + `touser` + `agentid`）；**卡片被平台拒收时降级为文本消息**
│   │   （`msgtype=text`，绝不静默丢消息）；
│   │   ③`renderer.WeChatCardRenderer`：产出**已被实证**的 `news_notice` 结构
│   │   （`source`/`main_title`/`vertical_content_list`/`jump_list`/`card_action`；取证＝第三方插件
│   │   `AWdress/awembypush:950-984`）——**不实现** `text_notice`（无语料，不猜字段）、
│   │   **不臆造** `card_image`（无图时省略，是否必填官方正文未取到）；站内入口（Step 1）在此变成
│   │   `jump_list` 跳转按钮；
│   │   ④两形态都配好时**优先应用形态**（与 `status_rule` 分支序一致）；统一请求入口 `_open()`
│   │   使 `proxy_url` 对两形态都生效（Webhook 路径行为不变，仅改为经同一入口）
│   │   ⑤**2026-11-30 企微纯文本路径去重（v0.237.0）**：`_format_app_text` 先剥正文首部的
│   │   标题行 / 标题 heading（`##`/`**` 装饰）/ `renderer_base.level_prefix()` 级别行，再按
│   │   `title` → 「级别行（仅 warning/error，一次）」→ 正文拼接；正文为空才回退
│   │   `renderer_base.text_body()`（从 blocks 生成、**不含标题/级别**），不再直接拿含标题的
│   │   `render()` 全文。修生产实证「标准查询完成 / ⚠️ 警告 / 标准查询完成」标题两次缺陷。
│   ├── （2026-10-06 · **阶段 3 · Step 2：形态选择产品化**）：`channel_spec` 增两类**机器可读**声明——
│   │   ①`FieldSpec.form`（字段归属形态：`webhook` / `app` / 空串＝通用字段）；
│   │   ②`ChannelSpec.forms`（`FormSpec(key, label_key, hint_key, required, extra)`，声明式给出各形态的
│   │   标题/提示/必需与可选字段）。企微与钉钉声明**双形态**（webhook + app），飞书/TG 仍单形态（`forms=()`）。
│   │   两者进渠道元数据负载（`_field_dict`/`_channel_dict`）⇒ 前端不再靠 `divider_key` 文案猜形态。
│   │   前端 `NotificationConfig.vue`：带 `forms` 的渠道**按形态分区渲染**（标题 + 提示），并给出三类校验
│   │   结论——「某形态只填一半 ⇒ 点名还缺哪些字段」「两形态都配全 ⇒ 提示优先使用的形态」
│   │   「一个都没配全 ⇒ 提示不会被启用」（如实告知，不阻断分步保存）。
│   │   **优先级判定以后端为准**：用 `status_rule.branches` 的分支序（而非 `forms` 声明序）确定"实际生效形态"
│   │   ——两者可能不同（企微：分支序 app→webhook）⇒ 前端提示与后端取用**必须同源**，不得各写一套。
│   │   契约容错：后端未下发 `forms`/`form` 时前端按"通用字段"渲染（行为与改造前一致，支持灰度）
│   ├── （2026-10-06 · **阶段 3 · Step 1：站内入口接线（`view_detail`/`open_logs`）**）：这两个动作此前
│   │   **只有词表与三语文案、全库无生产者** ⇒ 任何渠道都不出现入口。现新增 `_links.py`：
│   │   ①`resolve_web_base()` 从配置 `notification.web_base_url` 取站内基址并**校验**——必须 `http(s)://`
│   │   绝对地址，且**主动拒绝回环地址**（`localhost`/`127.x`/`0.0.0.0`/`::1`：聊天接收方在别的机器上，
│   │   装了也点不开，用户明确要求"绝不能生成 `http://localhost`"）；②`attach_web_actions()` 常态挂
│   │   `view_detail`，**仅当有失败明细**时另挂 `open_logs`（语义：那一步的下一步就是去日志页看细节）；
│   │   ③地址不可用 ⇒ **不挂动作**、改为追加纯文本提示块（按钮→提示的降级）。
│   │   渲染（按渠道能力）：**TG**＝`inline_keyboard` 的 `url` 按钮（不携带 `callback_data`）；**飞书**＝卡片
│   │   `action` 元素 + `button.url`（该渲染器此前**完全不消费 `message.actions`**，现补齐）；**企微 webhook /
│   │   钉钉 webhook**＝Markdown 链接（两者 webhook 无法带按钮）；**钉钉互动卡片**＝链接写进
│   │   `cardParamMap.content`（卡片按钮由租户模板定义）。接线点在 `_dispatcher.send_now`（铸 token **之后**）
│   ├── （2026-10-06 · **阶段 3 收尾：`retry` 真正重投落地**）：`callback_service._retry` 由**占位实现**
│   │   （只写 `ack_status='retry_requested'`，docstring 却称"经渠道再发一次"）改为**真投**：
│   │   ① 按 `channel_spec.spec_for(channel)` 的 `ctor` / `ctor_required` **重建渠道实例**
│   │   （与 `manager._init_channels` 同一驱动，避免两处各写一份构造规则）；② 用日志行的
│   │   标题/正文/事件类型重建最小 `NotificationMessage` 并**真发**；③ 结果写回**同一行**——
│   │   `status`（success/failed）＋`error_msg`（渠道 `last_error` 或异常文本）；
│   │   ④ 行不存在 / 凭证不全 / 渠道停用 ⇒ 返回 `False`（端点据此 403）且**不改写 status**
│   │   （不把"没发出去"记成成功）；渠道异常被就地捕获（**不得**让回调端点 500）。
│   │   ⇒ 为此 `_execute_action` 的入参由 `secret` 改为**完整（已解密）凭证字典**（重投需要它构造渠道）
│   ├── （2026-10-05 · **P5b 收尾：按钮 token 铸发（方案甲）**）：投递改为**两阶段写**——
│   │   **INSERT(占位) → 铸 token → 发送(最后一段带按钮) → UPDATE(落真)**。
│   │   ① 占位状态取最保守的 `failed` + "无详情"文案（防"没发出去却显示成功"；进程中途崩溃也不会假成功）；
│   │   ② token ＝ `"<log_id>:<user_id>"`，仅在**消息带动作**时铸发（无动作的通知 `callback_data` 保持空 ⇒
│   │   渲染器 fail-safe 不出按钮）；③ 发送后回填 `status/error_msg`。执行主体在
│   │   `_dispatcher.send_now`，写入原语在 `_manager_ops.log`（**返回新行 id**）与
│   │   `_manager_ops.update_log_fields`（**校验 rowcount**：0 行受影响即判失败并告警——此校验曾当场
│   │   暴露 `manager._log` 丢掉返回 id 的 bug）。回填失败的口径（用户裁定）：**只告警，不回滚/重发**。
│   │   另：`callback_service` 对**格式合法但记录已不存在**的 token 返回 **410**（`notification.callback.action_expired`
│   │   ＝"操作已失效或数据已丢失"）——日志按保留策略清理后用户的旧按钮能拿到可读提示；
│   │   **畸形/缺失 token 仍按 401**，避免把"哪些 id 存在"变成可枚举信息
│   ├── （2026-10-05 · **P5b：Telegram 交互按钮闭环（出站侧）**）：`renderer.TelegramRenderer.build_reply_markup()`
│   │   由 `NotificationMessage.actions` 生成 `inline_keyboard`，`callback_data` 采用 `"<action>:<token>"`
│   │   （与 `callback._split_action` 解析口径一致；token 形如 `<log_id>:<user_id>`）。两条硬约束：
│   │   ① **`callback_data` ≤ 64 字节**（Telegram 官方限制，本仓 `notification_log.callback_data` 列注释同口径）
│   │   ——实测十余字节，仍逐条校验，超限则**跳过该按钮并 ASCII 告警**；② **按钮只挂最后一段**
│   │   （分段是"消息太长"的物理切分，动作属于整条通知；每段都挂会出现 N 组重复按钮）——该决策与
│   │   理由写在渲染器 docstring，防后续维护者误当 bug"修复"。`channels/telegram.py` 有 `reply_markup`
│   │   才写该键 ⇒ **无按钮时请求体逐字节不变**（既有回归用例锁定）。fail-safe：动作或 token 为空
│   │   ⇒ 不产生按钮（宁可不显示，也不发"点了没反应"的按钮）。另补 `notification.action.*` 三语文案
│   ├── （2026-10-05 · **P3 失败明细读侧**）：新增 `_redact.py::redact_message()`——**展示侧脱敏**
│   │   （落库存真、展示脱敏）：URL 查询串/片段折叠为 `?…`、绝对路径只留末段、≥24 位长令牌与
│   │   ≥32 位十六进制掩码、邮箱保留首字符与域名、手机号整段掩码、超长截断（默认 120，与 4 列口径一致）；
│   │   **纯函数、永不抛**（脏输入 ⇒ 空串）。API：`GET /api/notification/logs/{id}/failed-items?page&page_size`
│   │   （**按需加载 + 服务端分页 ≤100**，逐条过脱敏）；日志列表新增 `failed_count`（只给条数，
│   │   **不把明细并进列表**——一批次可能上千条）
│   ├── （2026-10-05 阶段 4 · P6 · **收口：配置粒度切档开关**）：`stage.py` 新增
│   │   `is_config_layers_enabled()`（**阶段 ≥ 4 为真**）——策略层"类别层优先"的**整档开关**：
│   │   为真时 `_policy.get_channels_for_event()` 对 `event_classes` 非空的行只用类别层；
│   │   为假（回滚档 ≤ 3）时对**所有行**按旧 `events` 逐事件匹配 ⇒ `NOTIFY_REDESIGN_STAGE=3`
│   │   能**完整复原**阶段 3 行为（第 1 层回滚开关不再只是改数字）。`_policy` 经 `_manager_ops`
│   │   （唯一集成点）取该谓词，故 `stage`/`mapping` 仍只被允许的模块引用
│   ├── （2026-10-05 阶段 4 · P6 · **4b-2：前端双层 + 吞错可见化**）：前端 `NotificationConfig.vue` 以
│   │   **类别层（10 类）为主入口**、把 41 项业务事件收进折叠的"高级"层；保存时**两层都写**
│   │   （`putNotificationPolicy` 带 `event_classes`）；**吞错可见化**——策略读/写失败一律 `console.warn`
│   │   （**ASCII**，G-040 只管用户文案）+ UI 提示，且**区分"策略 API 失败"与"策略为空"**。
│   │   缓存判据由 4b-1 的 `spec_hash` 承载（层结构变化 ⇒ 前端内容级缓存自动失效重建）。
│   │   另：`pilotstd/core/topic_index_data.json` 登记 `desktop_toast → desktop`（新主题，聚合分组用；
│   │   主题是内部数据串、无 i18n 文案）
│   ├── （2026-10-05 阶段 4 · P6 · **4b-1：层级结构进 spec_hash + 策略 PUT 双层**）：
│   │   `channel_spec.spec_payload()` 增两块——`notify_events`（类别层 10 类，取自 `mapping.NOTIFY_EVENTS`）
│   │   与 `event_class_map`（事件→类别，取自 `EVENT_MAPPINGS`）；二者**进入被哈希的负载** ⇒
│   │   "层结构变了 ⇒ `spec_hash` 必变 ⇒ 前端内容级缓存必失效"（用户裁定：单一版本源优于另立层版本字段）。
│   │   `docker/api/notification_policy.py::PolicyUpdateRequest` 增 `event_classes` 并转发给
│   │   `save_policy(...)`（4a 已支持该参数，两层互不覆盖：`None`＝不动该层、`[]`＝清空）
│   ├── （2026-10-06 · **T-41/5（1/2）：`_builders_batch.py` 拆分**守 G-010）：下载族四条构建器
│   │   （`batch_download_complete`/`download_failed`/`download_started`/`download_complete`）迁至
│   │   `_builders_batch_download.py`；共享助手（`_make_link`/`_std_type_text`/`_expected_download_date`
│   │   + `_STD_TYPE_LABEL_KEYS`）迁至 `_builders_common.py`；主模块**再导出** + `__all__`。
│   │   **依赖图先行**：两新模块均只依赖标准库/`i18n`/`_format_utils`/`blocks`/`channel` ⇒ 单向、无环；
│   │   `_builders_system` 对 `_builders_batch.build_failed_items_block` 的**函数内惰性导入**不受影响。
│   │   ⚠️ 关键联动（实测）：G-045 的构建器解析**只认本模块内的 `def`**，再导出不算 ⇒ 迁出的 4 条
│   │   `builder_ref` 必须改指新模块（首轮漏改 ⇒ 审计掉到 `e2e 38/42`、退出码 1；改后回到 **42/42**）。
│   │   ⚠️ 再次踩到 T-41/3 的教训：`ruff --fix` 会删除**未被 `__all__` 收录**的再导出（本次冒烟即发现
│   │   `download_started` 构建器解析失败）⇒ 再导出名一律登记 `__all__`。
│   ├── （2026-10-06 · **T-41/4：`aggregate_buffer.py` 拆分**守 G-010）：578 → 500 原始行
│   │   （**有效行退出 >400 列表**）。分组键语义（`_group_key`/`_events_in_group`/`_group_entity`）连同
│   │   `_GROUP_SEP`、`agg_key_mode()`（及 `logger`/`_warned_bad_key` 依赖）迁至 `aggregate_keys.py`，
│   │   **以纯函数（组合）形式**提供（`group_key`/`events_in_group`/`group_entity`）；主模块三方法改为
│   │   **薄委托**（`@staticmethod` 原样保留）并**再导出** `_GROUP_SEP`/`agg_key_mode` + `__all__`。
│   │   ⚠️ **首次尝试（Mixin）被架构护栏拦下并整批回滚**：本仓 `ADR-010` 明令禁止新增 Mixin
│   │   （`tests/test_architecture_mixin_guard.py::test_no_new_mixins`）⇒ 改用**组合（纯函数）**形态；
│   │   另有两条工艺教训：② 用 AST 行区间搬迁/删除带装饰器的对象时，**起点必须取装饰器行**
│   │   （否则丢/漂移 `@staticmethod`，实测使 `_on_timer` 变静态方法、定时器强制发送失效）；
│   │   ③ 同一文件的多段替换必须**按行号逆序**执行，否则后续偏移失效（实测产生语法错误）。
│   │   迁移函数去 `self` 一事亦踩到（`group_key(self, msg)` ⇒ 调用缺参）⇒ 通过冒烟即刻发现并修正。
│   ├── （2026-10-06 · **T-41/3：`renderer.py` 拆分**守 G-010）：`renderer.py` 由 473 有效行降到
│   │   **< 400**（原始 676 → 399 行）。拆出 `renderer_base.py`（**共享基座**：`BlockRenderer`、
│   │   分段/尺寸/标签助手、`CHANNEL_TEXT_LIMITS` 等常量）与 `renderer_telegram.py`（Telegram 渲染器
│   │   及其常量）；主模块保留 Markdown/飞书/钉钉/桌面渲染器并**再导出**迁出名字 + `__all__`
│   │   （保持既有导入方与渲染族测试兼容）。**无环**：基座不反向依赖渠道模块。
│   │   实测：G-010 报 `PASS: All files within size limits`；渲染族相关测试 **348 passed**；
│   │   G-012 注释密度 **0 阻断**（新模块**预先**写足中文注释，未等门禁报错再补）。
│   │   ⚠️ 工艺教训：`ruff --fix` 会删除「未被 `__all__` 收录」的再导出导入 ⇒ 再导出名必须同时登记进
│   │   `__all__`，否则公开面静默丢失（本批实测踩到并已修复）。
│   ├── （2026-10-06 · **T-41/1：`event_spec.py` 拆分**守 G-010）：42 条事件声明迁至
│   │   `event_spec_data.py`（该文件实测有效行 **417**，仍属 warning 档、未越 500 阻断档；
│   │   ⇒ 已在提案 §四-附 记入「二级拆分（子批 1b）」待办：把声明按业务族再拆一档以双双低于 400）。
│   │   `event_spec.py` 由 486 → **126 行**（有效行显著低于 400），保留数据类 `EventSpec`、`builder_callable`、
│   │   `spec_for`、值域闭集 `LEVEL_ORDER`/`AGGREGATION_VALUES`，并在**声明原位置延迟导入** `EVENT_SPECS`
│   │   （解开与数据模块的初始化期循环），`EVENT_SPEC_KEYS` 与**导入期护栏断言**位置不变。
│   │   门禁解析入口同步改为**双源口径**：声明读 `event_spec_data.py`（`_notification_spec_read.EVENT_SPEC_SRC`），
│   │   值域闭集读主模块（`EVENT_SPEC_MAIN_SRC`）——实测踩坑：只改前者会让闭集读空、审计误报 `e2e 0/42`，
│   │   故在函数 docstring 写明该口径。跨层护栏用例同步**强化**为双模块断言（主模块只允许依赖
│   │   `events`/`event_spec_data`；声明模块只允许依赖 `event_spec`）
│   ├── （2026-10-06 · **P6/P7 · 高优事件可验证性接线（子批 2~3/3 完成）**）：新增真链路用例覆盖
│   │   `normalize_complete`（真文件流）、`query_failed`（**外部子系统网关 `core.query_engine`** 打桩，
│   │   并断言门面内部统计/回写/分类路由真实执行）、`download_started`（复用 e2e 夹具真实驱动任务）、
│   │   `batch_download_complete`（真实批量入口 + 空库反向验证）、`standard_status_changed`（真实库 +
│   │   真实 `ValidityChecker.update_status` 并断言状态写库）。**声明升级 5 项**（`archive_failed`、
│   │   `download_started`、`normalize_complete`、`standard_status_changed`、`query_failed`）
│   │   由 `manual/real_chain_only` ⇒ **`e2e`**；`batch_download_complete` 原本即 `e2e`（提案曾误记，已更正）。
│   │   实测：`e2e` 12 → **17**，`real_chain_only` 15 → **10**。全部为**测试批次**，零业务代码改动
│   ├── （2026-10-06 · **P6/P7 · 高优事件可验证性接线（子批 1/3）**）：`archive_failed` 的 `verify`
│   │   由 `manual`/`real_chain_only` 升为 **`e2e`**——新增真链路用例
│   │   `tests/integration/test_notification_high_value_events.py::TestArchiveFailed`（3 例：OS 边界移动失败
│   │   ⇒ `failed > 0` ⇒ 发事件；**成功路径反向验证**不得发；无源文件不计失败）。桩纯度：以 `FileMover`
│   │   **子类**替换移动这一步（OS 文件操作协作者本身），`OrganizerService` 的去重/索引/汇总逻辑全真实执行，
│   │   未桩任何业务方法。提案见 `docs/plans/notification-redesign/18-高优事件接线提案.md`（含 §〇-附
│   │   取舍依据：**7 行 = 6 纳入 + 1 保留 + 0 排除**）
│   ├── （2026-10-06 · **P6/P7 甲案：事件「声明式可验证性」**）：`EventSpec` 新增 **`verify`（无默认值 ⇒
│   │   漏填在 import 期直接 `TypeError`）** 与 `verify_reason`（机器可读枚举码）——用户裁定：防漂移门禁
│   │   必须**声明式**（注册即必填）而非**过程式**（不必每次跑全量插桩），且**不要求 42/42 运行时覆盖**
│   │   （凭证轮换、库损坏类告警等极难触发者显式声明 `manual`/`ui_only` 即可）。42 条声明实测分类
│   │   ＝ **e2e 12 / manual 28 / ui_only 2**；闭集与理由码定义在 `scripts/_notification_spec_read.py`
│   │   （`VERIFY_VALUES` / `VERIFY_REASON_CODES`，8 类），并由既有覆盖审计在**毫秒级**静态校验；
│   │   按需诊断工具 `scripts/audit_notification_trigger_map.py`（三层插桩、精简/全量两档，
│   │   **不进快闸、不阻断 CI**）用于"声明 vs 观测"核对。测绘报告见
│   │   `docs/plans/notification-redesign/17-触发点运行时测绘报告.md`
│   ├── （2026-10-05 阶段 4 · P6 · **4c：平台层事件登记**）：`desktop_toast` 由"方案 B 显式声明未覆盖"
│   │   转为**正式登记**（Q10 裁决）——`events.py` 新增常量 + `ALL_EVENTS` 条目（**41 → 42**）、
│   │   `event_spec.py` 新增规格（归 `system_health`、`task_kind=""`、`subscribable=False`、
│   │   `payload_keys=frozenset()`、`trigger_file` 指向真实产出点 `notification_aggregator.py`）、
│   │   新增构建器 `_builders_system._build_desktop_toast_message`（空值兜底，不产空文本）与三语键
│   │   `notification.system.desktop_toast.*`。**双清单生死线**：两侧必须同改，
│   │   `event_spec.py` 的导入期断言会拦下"只改一侧"——反向验证见
│   │   `tests/test_notification_desktop_toast.py::test_one_sided_change_fails_at_import`（子进程内制造不一致）
│   ├── （2026-10-05 阶段 4 · P6 · **4a：策略双读**）：`notification_policy` 新增 **`event_classes`** 列
│   │   （迁移 **v68**，TEXT 存 JSON，默认 `'[]'`；编号实证空闲，`CURRENT_SCHEMA_VERSION` 67→68）。
│   │   `_policy.py` 读侧**双读**（裁定 4 甲"新字段优先"）：`event_classes` 非空 ⇒ **只用类别层**（按
│   │   `notify_event` 10 类匹配，**不并入** `events`——并集会让"关闭某类"失效）；为空 ⇒ 回退 `events`
│   │   （逐事件匹配）——**这条回退路径是第 1 层回滚开关 `NOTIFY_REDESIGN_STAGE=3` 的技术前提**。
│   │   `get_policies` 两层原样返回；`save_policy` 新增可选参 `event_classes`，**两层互不覆盖**
│   │   （传 `None`＝不动该层，传 `[]`＝清空）。JSON 解析一律走防御式 `_loads_str_list`（坏值回退 `[]`）。
│   │   **防腐**："事件→类别"查询经 `_manager_ops.notify_event_of()` 转一手——mapping 只允许有一个
│   │   集成点（`tests/test_notification_stage2b_wiring.py::TestWiringBoundaries` 会拦下第二处）
│   ├── task/                  # **任务视角投影（2026-10-05 P4b-1）**：`model.py` 定义 `Task`/`TaskItem`/
│   │   # `TaskProgress`（纯数据 + 纯计算，**不 import DB**）；权威状态源仍是既有 `task_queue`，
│   │   # 本包**不新建主表、不写任务状态**（避免双源/双写）。口径来源 `02-目标架构.md §2.3`：
│   │   # `Task.derive_correlation_id()` ＝ `{task_kind}:{started_at[:19]}`（`started_at` 空 ⇒ 空串，
│   │   # 避免未开始的任务被误判为"批次"而走①批次聚合）；`TaskProgress.should_push` 为进度节流闸
│   │   # （首推/跨 10% 阈值/换阶段/终局 ⇒ True），`mark_pushed()` 保证同一进度不重复推
│   │   # （支撑"同一 message_id 反复 edit"）。`manager.py`（投影入口，2026-10-05 P4b-2）＝**只读**
│   │   # `TaskQueue`：`list_tasks()` **一次批量 `get_all()` 后内存构造**（防 N+1）、`get_task()` 单条、
│   │   # `progress_of()` 产快照、`_loads_result_json()` 防御式解析（空/非串/坏 JSON/非字典 ⇒ `{}`，永不抛）。
│   │   # **硬约束**：不写任务状态、**不触发任何通知**（`task_progress` 维持"只加数据结构"裁决）、
│   │   # 不改聚合键与 `notification_policy`。`TERMINAL_STATUSES` **两套词表都认**
│   │   # （设计 `succeeded/abandoned` ＋ 实际 `completed/cancelled`），否则真实终局会被节流闸拦住
│   ├── （2026-10-05 P1 灰度开关）：`aggregate_buffer.agg_key_mode()` 读 `NOTIFY_AGG_KEY`——
│   │   `v2`（默认）＝分层键；`v1`＝**旧键**（`事件类型[<SEP>实体]`）供回滚/灰度；
│   │   未设置 ⇒ v2（不告警）；**非法值 ⇒ 回退 v2 并 `logger.warning`**（按取值去重，避免刷日志）——
│   │   不静默吞配置错误（P-107 精神：问题要可见）；该日志为**开发者诊断**，用 ASCII，不进 i18n 资源（G-047）。
│   │   `_events_in_group`/`_group_entity` 同步**分模式取段**（v1 取第 1/第 2 段；v2 ①取末段、②取第 2 第 3 段）
│   │   ——否则 v1 下按实体刷新会失效
│   ├── （2026-10-05 需求①/②收口）：①**失败明细分组合计**——`build_failed_items_block` 按
│   │   `(error_type, standard_number, standard_name)` **归并**，每行"总数"列为该组合条数、
│   │   `ListBlock.total` 为失败条数**总和**（需求原文"各自总数有多少"；退化成逐条一行会刷屏）；
│   │   ②**日常场景共用"日常桶"**——`_group_key` 的②路径对 `notify_event == "user_activity"`
│   │   （公告拉取/收藏）**或 `task_kind == "favorite_download"`**（收藏转下载，类别属 `task_*`）
│   │   一律返回 `2<SEP>daily` ⇒ 需求②三场景在同一时间窗内**合成一条**（信息不丢由 Z-21 全量块保留保证）；
│   │   其余类别（非收藏链的任务终局/告警）仍按 `notify_event × target_id` 分组
│   ├── （2026-10-05 通知聚合 B1 · E2 批次键搬运）：`_dispatcher.py::send_event` 在构建消息后把 payload 的
│   │   **`correlation_id`** 搬进 `NotificationMessage.correlation_id`（空值＝"非批次路径"）——构建器**不感知批次**，
│   │   批次标识由调用方在导入/批量入口生成（如 `download_batch()` 的 `dl-<uuid8>`）；该键决定聚合器走
│   │   ①批次键（整批一条）还是 ②日常键（按实体分组）
│   ├── （2026-10-05 通知聚合 B1 · 分段）：`renderer.py` 新增 `CHANNEL_TEXT_LIMITS`
│   │   （telegram 4096 字符，官方；wecom 2048 **字节**，官方口径按 UTF-8 计；feishu 4096／dingtalk 4000
│   │   **标注未验证**，取保守值）与 `split_for_channel(text, channel)`——**按渲染后（含转义）长度**判定，
│   │   优先在换行处切、超长单行硬切，**段间标「续 N/M」**（i18n `notification.segment.continued`），
│   │   **不做行数截断**（`MAX_FAILED_ROWS` 作废）；`channels/telegram.py::send` 已接入
│   │   （逐段独立重试，任一段失败即整体失败）
│   ├── aggregate_buffer.py    # 聚合缓冲（窗口内合并同类事件）；**2026-10-05 Z-21**：`_send_merged` 由"仅保留首条 blocks 作骨架"改为**全部条目按到达序拼接**（旧实现丢失第 2..N 条明细；新语义支撑聚合需求①②），身份字段（`message_id`/`correlation_id`）显式搬运约束保持不变；**同日分组键分层（B1-4）**：`_group_key` 按批次标识分流——①有 `correlation_id` ⇒ `1<SEP>批次<SEP>notify_event`（整批一条，**不含 target_id**）／②无 ⇒ `2<SEP>notify_event<SEP>target_id`（`notify_event` 为空回退 `event_type`）；`_events_in_group` **按模式取段**、`_group_entity` 仅 ② 返回实体；`flush()` 对 ①批次组不再按实体筛选（否则永不刷新）。**窗口机制（`_timers`/`_window_start`/`_buffers`）未改动**；**2026-11-30（v0.237.0）**：`_build_summary` 单条摘要优先取条目 `body`（构建出口 `ensure_body` 已生成），无 body 才用 `renderer_base.text_body()` 从 blocks 生成——不再用含「⚠️ 警告」前缀与标题行的 `BlockRenderer.render()` 全文（该全文进 `body` 后被企微纯文本路径再补一次标题，真机实证标题重复两次）。
│   ├── （2026-10-05 S-1 分类体系扩展）：`event_spec.py` 的 `notify_event` 由 6 类实值扩为 **10 类全集**——
│   │   `task_lifecycle` 拆为 **`task_progress`（过程型）/ `task_result`（成功终局）/ `task_failure`（失败终局）**，
│   │   新增 **`user_activity`**（公告拉取 4 事件 + `favorite_created` + `favorite_abandoned_summary`），
│   │   `normalize_complete` / `archive_complete` 因"按批汇总"改归 `batch_summary`；
│   │   `mapping.NOTIFY_EVENTS` 同步为 10 成员并**取消"7±1"数量封顶**（改为"清单以 `event_spec.py` 为准"）
│   ├── （2026-10-05 通知聚合 B1-3）：`event_spec.py` 的 4 个汇总事件（`batch_query_summary` /
│   │   `batch_download_complete` / `normalize_complete` / `archive_complete`）的 `payload_keys` 追加
│   │   **`failed_items`**；其中 `archive_complete` **按实现对齐**为 `{"category_stats","count","directories","failed_items"}`
│   │   （移除从未传入的 `elapsed_ms`/`standard_number`/`status`/`target_id`）。契约方向：
│   │   `payload_keys`（声明）必须被触发方实际提供，验证见 `tests/test_notification_e2e.py` 的
│   │   `TRIGGER_KEYS` 表（已同批更新 4 条）
│   ├── （2026-11-29 下载失败分类，推荐#6）：`batch_download_complete` 的 `payload_keys` 追加
│   │   **`failure_groups`**（`[{"reason","count","samples"}]`，由 `pilotstd/download/failures.py` 的
│   │   `build_failure_groups` 生成）；`_builders_batch_download._build_batch_download_complete_message`
│   │   有该键时渲染「分类计数 + 样本标准号」两行、**不再逐条渲染 `details`**（失败不重复刷屏，
│   │   正文仍 ≤6 行）；reason 文案走 i18n 命名约定 `notification.failure_reason.<reason>`（三语齐备）。
│   │   事件规格与 `TRIGGER_KEYS` 同批更新；行为/API 见 `docs/reference/download-pipeline.md` 第十节。
│   ├── （2026-10-05 通知聚合 B1 · 数据结构层）：`channel.py` 的 `NotificationMessage` 新增
│   │   **`failed_items: list[dict[str, str]]`**（默认空列表 ⇒ 零行为变更）——一次批量导入/汇总的**逐条失败清单**，
│   │   固定 4 列 `standard_number` / `standard_name`（空 ⇒ `-`）/ `error_type`（枚举键
│   │   `not_found`/`parse`/`network`/`timeout`/`unknown`）/ `error_message`（≤120 字符）；
│   │   落库列为 `notification_log.failed_items`（TEXT 存 JSON，迁移 **v67**）
│   ├── channel.py / events.py / _policy.py / _credentials.py
│   ├── （2026-10-05 通知聚合 B1 · 渲染与 i18n）：两个汇总构建器（`_builders_batch._build_normalize_complete_message`
│   │   与 `_builders_system._build_archive_complete_message`）把 payload 的 `failed_items` 渲染为
│   │   **`ListBlock`**（共用 `_builders_batch.build_failed_items_block()`，4 列口径；**不做行数截断**——
│   │   超长由渠道侧分段）；列名翻译在渲染层 `renderer._LIST_FIELD_KEYS` 登记 4 个字段
│   │   （`standard_number`/`standard_name`/`error_type`/`error_message`；**不登记会渲染为「字段」占位**）；
│   │   `error_type` 的**取值**由构建器侧 `_ERROR_TYPE_KEYS` 先翻译（not_found/parse/network/timeout/unknown →
│   │   i18n 键），i18n 资源已补齐 zh_CN / en / zh_TW
│   ├── channel_spec.py        # 四渠道声明的唯一来源（键/字段/掩码/控件形态/状态规则，2026-10-03 步 A C1）
│   ├── event_spec.py          # 47 个事件声明的唯一来源（15 字段：投影/构建器指针/文案前缀/**模块 i18n 键**/默认渠道/级别/触发文件/载荷键/审计标志/聚合**ASCII 枚举**；2026-10-03 步 B，**D1/D2/D3 均已接入**：mapping / manager / config-defaults）；**2026-10-24 Q11**：新增 `auto_pipeline_summary`（一键处理管道级终局汇总，`task_kind=auto_pipeline` 映射 scan）；**2026-11-29 抗造防线**：新增 `defense_probe_alert`（站点反爬/接口结构变化巡检告警，`aggregation=bypass`、默认订阅企微）；**2026-11-29 数据完整性周巡检**：新增 `data_reconcile_alert`（四组对账 + 库体积体检的单条汇总告警，`aggregation=aggregate`、默认订阅企微、可订阅、`task_kind` 为空）；**2026-10-05 B1 收口**：新增 `LEVEL_ORDER = ("info","warning","error")`（级别**唯一排序口径**，严重度序；`levels` 须为其**保序子序列**，**允许跳级**如 `("info","error")`），断言位于 `tests/test_notification_e2e.py::TestLevelOrder`（全量事件校验）
│   ├── blocks.py / renderer.py / desktop_formatter.py / _format_utils.py
│   ├── _builders_batch.py / _builders_system.py / _builders_validity.py
│   ├── _builders_task_results.py  # 扫描/查询/归档/规范化/状态迁移/公告抓取类模板（2026-09-26 拆出）
│   └── _message_builders.py       # 构建器重导出（管理器只从这里 import，换文件不影响调用方）
│
├── 安全与工具
│   ├── security.py            # 密码哈希（bcrypt）/ 会话令牌
│   ├── frozen.py              # 冻结（PyInstaller exe）环境检测
│   ├── path_guard.py          # 路径穿越防护
│   ├── audit.py               # 审计日志 + **AuditSinkPort（B0.5 V4）**：`configure_actor_provider()`
│   │                          #   由 Desktop 注入 Windows 账户（detail.actor/actor_source/actor_privilege），
│   │                          #   Web 保持 user_id/ContextVar 不变；`write_audit` 旧签名兼容
│   ├── cache_manager.py       # 版本驱动失效策略缓存
│   ├── task_history.py / task_status.py
│   ├── task_single_flight.py     # **进程级任务单飞锁（2026-12-06）**：`dict[task_name, threading.Lock]` 非阻塞互斥；cron 装饰器 / 手动上下文 / 名称回填手动触发共用一把锁，后到轮落 `skipped=locked` 历史不执行任务体；纯标准库
│   ├── task_history_fallback.py  # **执行历史写库失败兜底链（v0.267.0）**：正常连接 → 全新独立 sqlite3 连接直写 → 补偿 spool（`<data_dir>/task_history_spool.jsonl`）+ ERROR；`flush_execution_record_spool()` 补写回库（`write_execution_record` 返回是否落库）
│   ├── validity_checker.py / _validity_pipeline.py
│   ├── validity_name_backfill.py  # 静默 L2 名称回填：空名行两阶段轮转取批（v83 未尝试优先 → attempted_at 最久优先重试）→ `query_engine.query_standards` 命中即 `write_std_name`，每条尝试推进 `name_backfill_attempted_at`；**v0.267.0 起基号 not_found 再走一次有界 `.1` 分部候选，命中写族名 + `std_name_source='sub_part_inferred'`**
│   ├── validity_part_family.py  # **分部族名推导 + 有界 `.1` 语义候选（v0.267.0）**：语义白名单代号族才试唯一 `.1`（不盲拼任意 part）；命中后剥离尾部「第N部分…」得族名，推不出则不写（`sub_part_name_unresolvable`），未命中记 `index_missing_part`（只补名，不改状态/不发通知，2026-12-03 v0.261.0 轮转修复）；**v0.262.0 起 L2 条目统一走 `validity_checker_support.build_l2_query_item()`（`raw_code` 优先 + 7 元组，修 found=0）**
│   ├── file_index.py / _file_index_query.py  # 本地索引与查询；**批次三 B3-d**：缓存命中后**展示名** `std_name` 按回退链 ③决策→②查询→①解析 重算（**纯内存、不回查 DB、无 N+1**），`found_name` 保持「②查询名」语义不变（D5）；**B3-e**：`get_full_info()` 的返回字典显式带入 `final_name`（上游提供时③优先，缺列时 `None` 不影响），并由 `tests/test_file_index_resolved_name.py` 锁定接线
│   ├── name_resolution.py     # 标准名称「最高可得阶段」回退链：③决策名 `final_name` → ②查询名（standard_info_cache.result_json 的 `standard_name`）→ ①解析名 `std_name`；**对外边界统一全写 `standard_name`，DB 存储列名不动**（2026-10-05 名称解析统一批次一；承接 2026-06-20「名称决策」专项的 `source_name`/`normalized_name`/`final_name` 语义）；**批次三 B3-a 增批量入口 `fetch_resolved_names()`**（固定两次数据查询 + 内存映射 + 超 900 号自动分块，供收藏列表/导出等接口避免 N+1）
│   ├── file_utils.py / download_utils.py / export_utils.py
│   ├── std_utils.py           # 标准号分类（classify_std_code → "gb" 等）；`parse_std_number` 自 0.240.0 起带内嵌编号兜底；**v0.265.0 起结果补 `canonical_code`/`code_variants`/`alias_issue`**
│   ├── std_code_alias.py      # **标准代号归一层（v0.265.0，纯数据+纯函数）**：双体系 `ANSI/API`→`API`、EN 采纳族检索变体、`NBSHT`/`JBZQ`/`TCCSAS` 缩写归一、脏前缀标记（`WORD`→`dirty_prefix` 不猜）、分部回退候选；查询/回填/扫描共用
│   ├── query_input.py         # 查询输入的唯一边界：`parse_query_input` 四形态（number/mixed_with_name/name_only/unrecognized）+ 多行切分；名称+编号混输/全角/噪声前缀容错
│   ├── context.py / logger.py / project.py / selfcheck.py / _self_check.py / settings_utils.py
│   └── notification_aggregator.py
```

## 宿主端口与层边界（B0.5 架构底座，2026-12-02）

依据 `docs/plans/2026-12-02-architecture-layer-matrix.md` §二/§六：**Core 不感知宿主**，宿主能力通过端口注入。B0.5 落地的四个端口/边界如图（改动均为去耦，不改业务语义）：

| 端口/边界 | Core 侧（注入点） | Desktop 注入方 | Server 现状 |
|---|---|---|---|
| StoragePathsPort（V3） | `config/host_paths.PathSet` + `configure()/current()`；`config/paths.py`、`logger.py` 只读端口 | `platform/portable_paths.py`：`exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd` 逐级写探测，全失败抛 `NoWritableDataDir`（入口弹窗 + 退出码 1） | 不注入，默认语义 = 原非冻结分支（容器内 `/app/data` 卷行为不变） |
| AuditSinkPort（V4） | `core/audit.configure_actor_provider()`；`write_audit` 合并 `detail.actor*` | `platform/desktop_operator.py` 注入 Windows 账户；危险操作经 `platform/desktop_audit.py` 写 `ARCHIVE_MOVE`/`CLEAN_EMPTY_DIRS`/`BACKUP_CREATE*`/`UPDATE_REPLACE`（resource=`desktop://...`） | 不注入；user_id 仍来自 ContextVar，行为不变 |
| Notification Qt 桥（V1/V5） | `core/notification_aggregator.set_post_to_main_thread()`；Core 不再 import PyQt6 | `platform/desktop_bridge.py`（QTimer 回主线程）；入口在 QApplication 创建后安装 | 不安装 → 同步直调（无头可运行） |

**边界门禁**：`scripts/check_arch_layers.py` 用 AST 检查 import 方向（Core 禁 PyQt6/PySide6/fastapi/starlette/docker/pilotstd.ui/pilotstd.platform；ui/platform 禁 docker/fastapi/starlette；docker 可 import pilotstd）。V2（`query/defense_probe_report.py → docker.manager`）已由 B0.6 改 `manager_provider` 注入修复，**基线豁免已删除、基线现为空**（此后任何新越界直接阻断，增量失效会被门禁判 FAIL）。受控测试：`tests/test_arch_layers_gate.py`。

**诊断可见性**：设置页「数据目录诊断」只读面板由 `platform/portable_paths.describe_paths()` 提供（当前目录/来源/可写性/磁盘空间/迁移说明），**不是**用户/角色页——便携单用户模型无 RBAC。

## 通知渠道菜单（A-27，2026-11-08；第一期收口 2026-11-29）

`pilotstd/core/notification/menu/` 是渠道无关的菜单层，不改变通知发送主链：

- `model.py`：`MenuItem`/`Menu` + 校验（3+5 上限、id 唯一、order 连续、url 拒绝 `javascript:/data:`、`group` 仅用于二级分组；`command` 可带站内路由 `url`，供 Telegram “命令 → 页面”映射）；企微按钮名辅助（`wecom_label()`：i18n 文案 → id/可读名兜底 → **UTF-8 ≤16 字节**校验，详见下节）。
- `config.py`：`notification.menus.<channel>` → `Menu`；不改 DB。
- `clients.py`：`WecomMenuClient`（`menu/get|create|delete`，agentid 必填）、`FeishuMenuClient`（群菜单 `menu_tree`，需 `chat_id`）、`TelegramCommandClient`（命令列表，不是持久菜单）、`DingtalkMenuClient`（显式 unsupported）。
- `service.py`：客户端工厂 + 幂等同步（`last_synced` 快照） + 状态汇总 + `command_routes()` 同源映射 + Telegram 命令回复（`reply_telegram_command`）。
- `docker/api/notification_menu.py`：`GET /api/notification/menu/status`、`GET /api/notification/menu/config`、`PUT /api/notification/menu/config`、`POST /api/notification/menu/sync?channel=...`、`GET /api/notification/menu/chats`（均 admin；写操作写审计）。

**第一期范围（用户裁定，v0.213.0）**：只验收**企微 3 个一级 + 5 个二级**与 **Telegram 命令列表**；飞书/钉钉/Windows 托盘**冻结、不验收**（代码保留、默认关闭、不扩展，`status` 响应以 `frozen=true`/`phase1=false` 明示）。默认模板随 `pilotstd/core/config/defaults.py` 出厂（`WECHAT_MENU_ITEMS` / `TELEGRAM_MENU_ITEMS`），`enabled=false` ⇒ 默认零渠道请求、不影响现有通知。

**点击即现有路由（不新起导航）**：企微 `view` 菜单的相对路由在 `create_menu()` 阶段经 `pilotstd/core/notification/_links.py::menu_view_link` 规范成
`<notification.web_base_url>/#/<route>?from=wecom&menu=<id>`（**参数收进 `#` 之后**，真机 hash 路由才能读到；站内路由自带 query 时用 `&` 续接）；已配置绝对 URL 或已含 `#` 的地址原样下发（不重复注入参数）。未配基址时**在发请求前显式失败**（`MenuResult.code="config"`，同步 400 可读原因），不下发点不开的相对地址。`_links.absolute_link` 对普通站内链接（通知动作/日志页等）的既有行为**不变**。Telegram 命令回复同样复用 `_links` 拼链接、复用既有渠道实例 `send()`（转义/分段/重试不重写），基址不可用时回退既有“请前往 Web 端”提示。

### 真机缺陷修复（A-27 第二期，v0.220.0）

真机点企业微信菜单后暴露 4 个缺陷，全部在菜单层收口（不把平台错误码直接抛给调用方）：

| # | 真机现象 | 修法 | 守护 |
|---|---------|------|------|
| 1 | `40058 button.name exceed max length 16`：存量/自定义 `label_key` 文案可能超 16 字节 | `model.wecom_label()` 按 **UTF-8 字节**校验：命中翻译且 >16 → 抛可读 `MenuValidationError`（同步返回 400 + 可读原因，**发请求前**拦截）；`_WECOM_ERRORS` 增 40058 可读映射兜底 | `tests/test_notification_menu_hardening.py` |
| 2 | `agentid=' 1000002'`（前导空格）拼进 URL/请求参数 → 菜单同步 500 | 三处统一 `strip()`：**读取**（`_credentials.get_channel/get_all`、`menu.service._config_channel`）、**保存**（`_credentials.set_channel`，落库即干净）、**使用**（`WecomMenuClient` / `WechatChannel` 构造） | 同上（含既有 `test_wecom_config_whitespace_is_trimmed`） |
| 3 | i18n 三语缺 `label_key` 时回退原始 key（如 `menu.notifications` 17 字节）→ 下发失败 | `wecom_label()` 缺键回退 `id`（其次 key 末段），按 16 字节截断并 `logger.warning`（可追踪，不静默） | 同上（缺键/截断两例） |
| 4 | 落地 URL 为 `http://host:9028/pending?from=wecom&menu=pending#/pending`（参数在 `#` 前，前端 router 读不到） | `menu_view_link()` 生成 `<base>/<route>?from=wecom&menu=<id>（history 路由；真机实测 hash 形态会被当首页）`；保留既有 query（`?`/`&` 正确拼接）；绝对 URL/含 `#` 不重复处理 | 同上（history 形态/query/绝对 URL 不变 3 例） |

**默认模板自验证**：出厂企微菜单在 zh_CN / zh_TW / en 三语下名称全部 ≤16 字节（en 的 `menu.group_info` 由 “Standards & Notifications” 压成 “Standards Info”、`menu.notification_logs` 由 “Notification Logs” 压成 “Notify Logs”），否则默认菜单永远同步失败；测试按三语逐项断言。

官方字段/错误码与“钉钉无持久菜单、Telegram 只有命令列表”的结论见 `docs/reference/notification-menu-apis.md`；真实渠道 API 验证待部署凭据。

## 关键机制

- **数据库迁移**：`Database.__init__` → `_run_migrations()` 按 `CURRENT_SCHEMA_VERSION`（当前 **101**）顺序执行未完成迁移；迁移函数注册于 `MIGRATIONS` 字典，执行结果（版本 + 校验和）写入 `_schema_version`；**2026-12-29 起校验和统一取迁移源码口径清单** `migration_checksums.json`（源码态与 PyInstaller 冻结态一致；旧 raw / 旧冻结 `co_code` 存储值自愈，真实源码变更仍阻断；清单由 `tests/test_migration_checksum_guard.py` 逐项守护）；每次新增迁移需 `_constants.py` 版本号 +1 并同步本文件——**该同步自 2026-09-25 起由 G-031 强制**（`scripts/check_g_031_docs_sync.py` 的 `DOC_SYNC_MAP` 含 `pilotstd/core/` → 本文件；此前只有文档里的口头约定，没有门禁拦截）。新增迁移涉及 `CREATE INDEX` / `ALTER TABLE` 等结构操作时，先查 `sqlite_master` 确认表存在再执行（防御从旧版本跳跃升级场景，参考 v53/v59 实现）。**v72**（`_migrate_v72_announcement_dedupe.py`，2026-11-03）是公告入库口径修复的**数据侧**：把 `announcement_record.standard_number` 归一化到 `core/std_utils.normalize_std_code` 的统一口径（`—/－/–/−`、软连字符、零宽字符 → `-`，去连接符两侧空格），并重算 `standard_count = 实际行数`——修掉「声明 42 / 实际 21」造成的 `/api/announce/reconcile` 长期误报。**去重口径**：归一化后撞键且**全部解析字段 100% 一致**才删重复；任一字段（名称/代替号/发布日期/实施日期/语种…）不同则**保留两行并记 WARNING**，绝不靠去重掩盖解析差异。标准号比较/入库的**唯一实现**是 `core/std_utils.normalize_std_code`（`- — － – − ‑ ﹣`、软连字符、零宽字符、连接符两侧空格）；`normalize_std_code_text` 保留**长度保持**语义，专供解析器用匹配下标回切原文。迁移幂等（第二次执行 affected=0），不整表清空、不动 `announcements` 正文。**启动期两道新防线（同批）**：① `Database.schema_version` 只在「表不存在 / 表为空」时返回 0，**读取异常一律上抛**（原实现把任何异常吞成 0，会让 `_run_migrations` 把已有库当空库、从 v1 重跑并跳过备份）；② 迁移前备份的触发条件由 `current>0` 扩为「`current>0` **或** 库内已有业务表（无 `_schema_version` 的旧库）」，且**备份失败即中止迁移**。**v57 回填死循环修复（同批）**：只改 `_backfill_announcement_record` / `_backfill_favorite_tables` 两个 **helper**（注册的 v57 函数源码与 checksum 一字未动，P-106 不受影响）——原实现把「映射不到」的行又写回 `'Unknown'`，`WHERE standard_type='Unknown'` 恒真导致无限循环；现改为只选取**可映射来源**（`IN (...)`）与**关联行已有具体类型**（INNER JOIN + `<> 'Unknown'`）的行，映射不到者保持终止态，二次执行 affected=0。**迁移校验和的三级语义**（2026-09-26 修正，技术债 #28）：`_schema_version.checksum` 存的是**标准化哈希**（`norm_checksum`，剥离注释/空行/行首缩进）；校验时 ① 存储值 == 标准化值 → **通过**（注释/空行变化不改变标准化值，故「只改注释」同样放行）；② 存储值 == **当前 raw 哈希**（历史 raw 口径、源码未变）→ WARNING + 自愈为标准值；③ 其余 → **抛 `DatabaseError` 阻断启动**（P-106「已执行迁移源码不可变」由此真正生效）。**不要**改回「当前源码 raw != norm 就自愈」：`norm_source()` 去缩进使任何带缩进函数恒有 raw != norm（实测 59/59），那会让第 ③ 条永不可达。**v60**（`_migrate_v60_drop_favorite_retry_columns.py`）是首个 `DROP COLUMN` 迁移：删 `user_favorites.archive_retry_count`/`last_archive_attempt` 两列死列（技术债 #16 残留，唯一读取方随 #16 旧响应键一并删除）。依赖 `DROP COLUMN` 需 SQLite ≥ 3.35（本地 3.50.4、容器基础镜像 `python:3.12-slim` 的 Debian 自带 libsqlite3 ≥ 3.40）；为防旧库无法删列时**阻断启动**，删列失败降级为告警日志（两列零读取方，留下只是 schema 未收敛）。**v62**（`_migrate_v62_notification_log_identity.py`，2026-10-02，通知架构重设计阶段 1a）给 `notification_log` 追加 4 个**通知身份**列：`message_id`（消息稳定 ID，回调据此定位渠道消息）、`correlation_id`（同一次业务运行的关联键）、`delivery_status`（**投递态** pending/sent/failed/suppressed/edited）、`ack_status`（回执态 none/delivered/read/acted）——全部 `NOT NULL DEFAULT` 且**不动既有 `status` 列**（那是**业务结果态** success/failure，两者语义不同，复用会让历史数据被误读）。新增迁移**只加列**、列取值来自 `NotificationMessage` 新字段默认值，故对既有 11 列的取值与全部调用点零行为变更；契约由 `tests/test_notification_stage1a_identity.py`（旧 11 列逐列相等 / 聚合搬运 / 补发白名单往返 / 迁移幂等）锁定。**v63**（`_migrate_v63_notification_log_task_view.py`，2026-10-02，阶段 1b）继续给 `notification_log` 追加 4 个**任务视角**列：`task_id`（关联 `task_queue.task_id`）、`notify_event`（三层模型的 7 类通知事件之一）、`content_type`（6 种内容类型之一）、`task_context`（任务上下文快照）。**`task_context` 的列类型选 `TEXT`（存 JSON 串）**，理由：① 本仓非标量落库一律走 TEXT + `json.dumps/loads`（如 `notification_queue.event_data`、`user_preferences.preference_value`），可复用同一编解码模块 `notification/_json_codec.py`；② SQLite 的 JSON1 扩展（`json_extract` 等）在旧库/精简构建上不保证存在，不依赖它；③ 该列只整存整取、不做 SQL 层查询，无需可索引的结构化列。**空值约定（显式）**：`{}`/`None`/空串/缺键在读回后**一律得到 `{}`，互不可区分**——唯一消费方是 dataclass 字段（默认值本就是 `{}`），引入"缺键哨兵"只会让调用方多写无收益的分支；该约定由契约测试钉死。**非法输入**（非 dict、非法 JSON、不可序列化对象）一律回退 `{}` 并记 warning，**绝不抛**——通知是旁路链路，格式异常不得吃掉整条通知。契约由 `tests/test_notification_stage1b_fields.py`（往返保真 / 空值不可区分 / 非法输入 / 聚合搬运 / 补发往返 / 迁移幂等，26 例）锁定。**v64**（`_migrate_v64_notification_log_interactive.py`，2026-10-02，阶段 1c）再追加 4 个**交互能力**列：`actions`（动作规格列表）、`callback_data`（**纯字符串**，≤64 字节，格式 `v1|<message_id:16>|<action:12>|<arg:32>`）、`attachments`（附件规格列表）、`channel_message_ids`（渠道名 → 渠道消息 ID）。**4 列同为 `TEXT`**（`callback_data` 本就是字符串；其余 3 列与 `task_context` 同款存 JSON 文本，理由同上）。新增模块 `notification/specs.py` 定义 `ActionSpec`/`AttachmentSpec`（均 `@dataclass(frozen=True)`）与闭集词表 `ACTIONS`（view_detail/open_logs/retry/ignore/snooze/mark_done）、`ACTION_STYLES`、`ATTACHMENT_KINDS`；`specs_to_jsonable()` 负责"规格对象 → 字典列表"（已解析过的 dict **原样透传**，保证往返幂等），配合 `_json_codec.dumps` 落库、`loads_list` 还原（**解码侧给纯 dict 列表，不重建 dataclass**——避免库中旧版本字段与当前 dataclass 不匹配导致构造失败吃掉整条通知）。**`ActionSpec.__hash__` 手写**：`frozen=True` 只阻止重新赋值，dataclass 自动 `__hash__` 仍会哈希全部字段，而 `args` 是 dict（不可哈希）会抛 `TypeError`；故哈希只取不可变字段（等于按动作身份哈希），`__eq__` 仍含 `args`。**`channel_message_ids` 的语义约定在此钉死**（阶段 3 编辑消息的前置）：键取自 `channel.py::CHANNEL_KEY_WHITELIST`（wechat/dingtalk/feishu/telegram，桌面与 Web 不计入——无句柄/无推送）、值恒为该渠道返回的消息 ID 字符串、**未投递的渠道用"键缺席"表达（不是 `None` 值）**、将来新增渠道须与本元组同批扩展（2026-10-03 步 A C1 起：白名单与 `_CHANNEL_CLASSES` 均由 `channel_spec.py` 声明派生，两者的互相比对已退化为同源验证，契约用例改为「spec 声明的实现类名 == `channels/` 源码中实际定义的渠道子类名」的跨层比对）。契约由 `tests/test_notification_stage1c_fields.py`（规格数据类型 / 落库形态 / "编解码是唯一转换路径" / 聚合深拷贝与重置 / 补发往返 / 渠道白名单 / 迁移幂等，29 例）锁定。**v65**（`_migrate_v65_notification_log_task_kind.py`，2026-10-02，阶段 2.5a）追加 `task_kind` 列（`TEXT NOT NULL DEFAULT ''`）——它是**标量**（不经 `_json_codec`，与 1a/1b/1c 的非标量列形成对照），值域为 `pilotstd/core/notification/mapping.py::TASK_KINDS`（九值业务域名词）。**双 SSOT 约定**：`task_kind` 是**通知视角**的 SSOT（"用户交办的是哪类事"），`task_type` 是**执行队列视角**的 SSOT（"哪个任务在跑"，值域 `pilotstd/task/models.py::TaskType`）；两者不同轴（实测交集仅 scan/query/organize），由 `mapping.task_kind_to_task_type()` 做**单向翻译**（无反向函数，避免"一对多需要猜"的后门）。契约由 `tests/test_notification_stage1b_fields.py` 与 `tests/test_notification_stage2b_wiring.py::TestTaskKindPersisted`（表驱动：41 事件 × 期望 `task_kind` 落库正确性）锁定。
- **适配器统计失败可见性（2026-10-17，体检 D-8/D-9）**：`Database.update_adapter_stats` 写失败、`get_adapter_success_rate` / `get_adapter_stats_all` 读失败原先一律 `except: pass`（表现为"统计悄悄不更新"或"DB 报错被当成没有数据"）；现统一记 `pilotstd.db` warning 后再返回默认值，**不改变调用方语义**。契约由 `tests/test_silent_error_observability.py` 锁定。**第 2 批（同日）**：`FileIndexQuery.get_status_stats`、`FileIndexRepository.validate_paths` / `close_all`、`CacheManager.get_total_size_mb` 的三级回退也补了日志（统计/索引读失败不再伪装成"0 条"）；契约由 `tests/test_silent_error_observability_batch2.py` 锁定。**第 3 批（同日）**：`CacheManager._load_config_int/bool/float` 读失败、`qt_lifecycle._forget_orphan`、`ui/workers/_common.close` 的 sip/removeHandler 失败也补了日志（debug 级）；契约由 `tests/test_silent_error_observability_batch3.py` 锁定。**第 4 批（同日）**：`hash_file_content` 的 getsize/读取失败、`remove_empty_dirs`/`safe_move` 的临时文件清理失败、`Database.close/close_all` 的连接关闭失败补 debug；契约由 `tests/test_silent_error_observability_batch4.py` 锁定。**第 5 批（同日）**：`_validity_pipeline._std_name` 查询失败、周期记账失败补 debug/warning；`nrsis.py` 的两处 `UnicodeDecodeError` 属**预期编码回退**，已加注释保留（不计入待修吞错）；契约由 `tests/test_silent_error_observability_batch5.py` 锁定。**第 7 批（同日）**：`ConfigManager` 的写前备份/临时文件清理/`.bak` 回滚/损坏文件重命名失败、`read_audit` 的非法 detail 解析失败补 debug；契约由 `tests/test_silent_error_observability_batch7.py` 锁定。**第 9 批（同日）**：迁移锁删除、SQL 失败后的 rollback、文件索引缓存 JSON、在线有效性查询回退、QueueListener 停止、无 PyQt6 的桌面 toast 回退补 debug；契约由 `tests/test_silent_error_observability_batch9.py` 锁定。**第 10 批（同日）**：`config/paths` 的冻结目录探测失败、`docker` 侧静态令牌 DB 初始化/失败清单落盘/日志文件 stat/空目录清理/会话清理补 warning/debug（docker 无独立架构文档，行为变化已由测试与 05-audit 记录）。**A-1（2026-10-18）**：`TaskQueue` 新增公共 `persist()`，`docker/api/tasks.py` 重试状态改走公共接口，不再直调私有 `_persist`。**第 11 批（同日）**：`file_index` 的日志编码防御分支已注释标明"已评审保留"，其余 10 处（OCR 线程优先级、适配器日期解析、批调度指标、轮换器清理、watcher、UI 设置/扫描/导出、wechat 浏览器关闭）改 debug。**修正（同日）**：`clear_stale` 的 7 天判定与 `last_checked` 写入改用 `date('now','localtime')`，与全库业务日期口径一致（原 UTC 在跨日边界会让"今天"早一天）。**D-16 收口（同日）**：`security_notifier` 的 `except ImportError` 去掉 `# pragma: no cover`，构建器缺失的降级语义（warning + 返回 None）由 `tests/test_security_notifier_degradation.py` 锁定。**D-3（2026-10-18）**：通知主题判定改为**事件键优先、标题/关键词兜底**——`NotificationAggregator.topic_of(title, body, event_type)` 先查 `_TOPIC_BY_EVENT`，无登记才回退原标题索引/关键词；`should_show/push` 与托盘桥同批传入 `event_type`，i18n 改词不再导致分组漂移。测试 `tests/test_notification_topic_event_first.py`（4 例）+ `tests/gui/test_tray_event_bridge.py`（1 例）。**D-2（2026-10-18）**：新增长任务周期进度汇报——`progress_reporter.TaskProgressReporter` 每分钟扫描 `task_queue` running 与 `pipeline_runs` running，按“阶段切换立即 + 每 5~10 分钟兜底”发送 `task_progress` 事件，由既有 `send_event` 统一分发到全部渠道；事件规格/构建器/三语 i18n 同步登记，`pipeline_store.list_running()` 提供扫描入口。测试 `tests/test_task_progress_reporter.py`（5 例）。默认订阅全部四渠道（wechat/dingtalk/feishu/telegram）；前端任务中心每 30 秒自动刷新进度。**通知策略默认值（2026-10-18）**：策略行两层都为合法空列表时视为“订阅全部类别”；旧逐事件列表未显式关闭时默认并入 `task_progress`（仅此事件，不推广到未来所有事件）。**标准号解析（2026-10-18）**：`std_utils.parse_std_number` 增加变形前缀兜底（`NB/SH/T`、`DB52T`、`DB11/`、`SJ/T-`、`HG/T … 一 …`、`QB T`），避免公告记录因 matcher 解析失败被跳过。**统一语法（2026-10-20）**：公告行提取改用 `core.std_utils.STD_CODE_TOKEN_PATTERN`，与 `parse_std_number` 共用同一 token 语法/归一化；新增跨层不变量测试（提取出的号必须能被语义解析）。i18n 键前缀统一为 `notification.task_progress.*`，主题归 `done`（过程型与完成类同组）。管道阶段切换由 `PipelineRunStore.update_step` 的 `on_step_changed` 回调即时触发；完成记录见 `docs/records/2026-10-18-d2-task-progress-completion.md`。
- **配置**：点分隔键（如 `network.timeout`）持久化到 JSON，写时原子替换；frozen 环境下目录回退到 `%APPDATA%/PilotStd`。**写盘语义（#31-P2 / R14-3a，2026-10-01）**：`ConfigManager.__init__ → _load()` **仅在①文件不存在（首次运行）②补默认值/迁移旧键实际改动了内存态** 时写盘；已存在且内容完整的配置**构造后零写盘**；`set()` 只改内存，需显式 `save()` 才落盘；损坏文件仍先备份 `config.json.corrupted.<ts>` 再以默认值初始化并写盘。**动机与量化**：原实现无条件 `save()`＝“每构造一次 = 读一次 + 写一次”，而热路径 `query/routing/scorer.py::get_profile()` 每次新建实例 → 单批查询实测 **save() 135 次／get_profile 577 ms**（≈519 KiB 无谓覆盖写）；修复后 **save() 2 次／153 ms**，同时大幅收窄“多实例 last-writer-wins 覆盖用户刚改配置”的窗口。契约由 `tests/unit/core/config/test_manager_dirty.py`（7 例：首建写盘／完整则零写盘／补默认值写一次／旧键迁移写一次／set+save 持久化／损坏备份／reload 零写盘）锁定。**下载节奏参数** `download.batch_size / long_rest / max_workers / max_retries / min_delay / max_delay` 由 facade 构造 `DownloadEngine`/`SessionManager` 时读取，手动批量下载与收藏下载链共用同一口径（暂不暴露 Web/Win 界面）。**定时任务键** `tasks.*_enabled` + `tasks.*_cron` 是三方一致契约：`settings_schema.py`（登记）↔ `docker/api/settings.py::_SCHEDULED_JOBS`（读写成对 + 保存时重排）↔ `docker/scheduler.py::start_scheduler()`（启动时注册），任一环漏项都会表现为"设置页改了不生效"（TD-20）。 **共享实例与失效通知数据流（#31-P1 / R14-3b，2026-10-01）**：`manager.get_shared_config(path=None)` 按**绝对路径**缓存 ConfigManager 实例（`_SHARED_INSTANCES`），热路径 `query/routing/scorer.py::get_profile()`、站点配置 `query/site_config/_loader.py`、统一访问层 `ConfigService` 均从它取实例（原先各自新建）。**失效链**：`ConfigManager.save()` 原子写盘成功后 → `_publish_config_written(self)` → ① 若缓存中的实例**不是写入者**（GUI 设置页 `ui/core/handlers/_settings*.py`／Web `docker/api/settings.py` 各持独立实例）→ 从缓存移除（陈旧）；② 无论哪种情况都同步回调 `_INVALIDATION_LISTENERS`（参数＝配置绝对路径）→ 站点配置模块的清缓存回调把 `_site_config_cache` 置 None → 下次读取重建即拿到新值。`invalidate_shared_config(path)` 供“外部改动配置文件”的场景显式失效。**明确不用基于时间的静默 TTL**（会掩盖“配置已改但读不到”的 bug）；`_SHARED_LOCK` 为**可重入锁**——首次运行会在 `_load()` 内写盘并发布通知（同线程重入），重入锁同时保证同一路径并发首次获取只产生一个实例。契约由 `tests/unit/core/config/test_manager_shared.py`（8 例）与 `tests/unit/query/routing/test_scorer_hot_path_config.py`（4 例：热路径构造 ≤2／稳态 0 构造／GUI 写盘后热路径读到新值／站点缓存被清）锁定。 **状态值字典（#32-A / R14-4a，2026-10-01）**：`core/status.py` 是状态值的**权威字典**——`Status` 枚举的 value 与现网中文字符串**逐字一致**（零行为变化，API/DB/前端比较全部兼容）；`STATUS_I18N_KEYS` / `STATUS_EN_KEYS` 为 B/C 阶段「后端英文枚举 + 前端 enum→i18n key」预留映射脚手架；`normalize_status()` 提供 `废止` → `已废止` 别名归一；命名集合（`ABOLISHED_STATUSES` / `ABOLISHED_STATUSES_WITH_EXPIRED` / `EXPIRED_STATUSES` / `NON_OVERRIDABLE_STATUSES` / `API_VALID_STATUSES`）收敛了原先散落在 9 处的容器定义（`manager/classifier.py`、`manager/facade/_organize.py|_query.py|_query_subsystem.py`、`organizer/mover.py`、`core/notification/_format_utils.py`、`ui/core/handlers/auto_flow_engine.py|query_flow_engine.py`、`docker/api/standards.py`），**取值集合与重构前逐一等价**（`tests/unit/core/test_status.py` 断言 4/5/3/含待确认/API-tuple 五种口径）。**本阶段不替换业务字面量**（B 阶段）、不改 DB 迁移脚本、不改 API 返回字符串。**R15 再保险（2026-10-01，随 T-35 观察项）**：`ConfigManager.save()` 在 `os.replace` **之前**把现有文件复制为 `config.json.bak`（失败不阻断写盘），`_load()` 解析失败时**优先**从该备份回滚（成功即 `save()` 回写并告警；备份不可用才退化为原有的「备份 `.corrupted.<ts>` + 默认值初始化」路径）——即在**不引入跨进程文件锁**的前提下，把"并发写丢一次配置"的恢复成本压到接近 0。**R15 补记（2026-10-01）**：`validity_checker.py::register_new_standard` 的 `INSERT` 原把状态写成 SQL 文本里的 `'未知'` （AST 口径的收敛覆盖不到），已改为占位符参数 `Status.UNKNOWN.value` —— 至此 `pilotstd/` 内**再无内嵌状态字面量**。**B 阶段（R14-4b，2026-10-01）起**：`pilotstd/core/**`（`validity_checker.py`／`file_index.py`／`_file_index_query.py`／`_validity_pipeline.py`）内的状态字面量已改引 `Status.*.value`（零行为变化、逐处等价）；同一收敛按域分批推进（query → manager → ui → docker）。**C 阶段（R14-4c，2026-10-01）**：状态字典成为**API 契约来源**——`status_key(value)` 把数据值映射为稳定英文键（active/upcoming/withdrawn/superseded/voided/expired/pending/unknown，未知回退 `unknown`），`resolve_status_filter(raw)` 让过滤入参**同时接受英文键与历史中文值**（老书签/旧前端不受影响）；`/api/standards/status`、`/api/query/results`、`/api/pending/requery` 的每条记录在原有中文 `status` 之外新增 `status_key`（**向后兼容**），前端据此做与界面语言无关的比较（原 13 处中文比较的 `i18n-allow` 豁免全部消除）。**v61 迁移（同批）**：`_migrate_v61_enum_status_defaults.py` 把 `file_index.status` / `standard_validity.status` 的**列默认值**收敛到字典（`Status.ACTIVE.value` / `Status.UNKNOWN.value`）——默认值已等于枚举值时**不重建表**（现网库全部命中，零数据搬动）；仅当出现漂移才走 SQLite 12 步重建修复并保留数据与索引；`CURRENT_SCHEMA_VERSION` 随之 60 → **61**。遵守 P-106：不改动 v2/v3/v16 等历史迁移源码。
- **主题分组 i18n 契约（2026-09-26 专项）**：`core/notification_aggregator.py::_extract_topic` 原用**简体中文关键词**猜测主题，致 `失败`(zh_CN) 命中而 `失敗`(zh_TW) 不命中、英文标题全不命中，其余落「标题前 8 字符 + `_`」兜底 → **同一事件在不同语言下归入不同分组、跨语言完全不合并**（实测 39 事件 × 3 语言 **65 条**落兜底）。修法改为 i18n 契约驱动：扫三语语言包取 `notification.*` 下全部 `.title*` 键（62 键，实测 47/47 可映射到事件），建「标题 → 主题」精确索引 + **6 条模板正则**（覆盖 `第 {round} 轮…` 这类裸值占位符），标题含动态计数时先剔成对括号再匹配；原简体关键词表保留为**第 4 层回退**（自定义标题向后兼容）。`_TOPIC_BY_EVENT` 显式给出 47 事件 → 11 主题的映射（后续新增事件复用既有主题，主题名沿用既有词汇故桌面分组语义不变）。**终检**：276 条渲染样本落兜底 **0**、跨语言不一致 **0**；契约由 `tests/test_notification_aggregator_topic_i18n.py`（20 例）锁定。同批确认 **`_BUFFER_WINDOW = 0.3s` 设计意图正确、不变更**——它是桌面 toast 合并窗口，与服务端 `DEFAULT_WINDOW_SECONDS = 5.0s` 分属两条独立链路，不对齐是有意为之。
- **聚合续期时序（2026-09-26 专项）**：`notification/aggregate_buffer.py::_on_timer` 的续期由「固定完整窗口」改为「`min(窗口, 到 MAX_WINDOW_SECONDS 的剩余时间)`」，剩余不足 `min(窗口×0.1, 0.05)` 时直接强制发送；阈值随窗口缩放而非固定值——固定 0.1s 在小窗口（测试用 0.05s）下会大于窗口本身，导致提前发送失去精度意义。**缺陷上界**：原实现用 `elapsed < MAX_WINDOW_SECONDS` 判定，该条件只保证"下一次续期会超时"，而那次续期可能跨过上界**最多一个窗口 w** → 越界上界为 `MAX + w`（生产 `w=5s/MAX=300s` 即 305s）。**实测判别**：`window=0.2s/max=0.3s` 时旧实现强制发送于 409ms（上界 300ms，越界 109ms），新实现落在界内；`tests/test_scheduler_timer_drift.py`（14 例，含上界守卫/续期次数/慢发送不阻塞 enqueue/无忙等待/并发不丢不重/故障恢复/极小窗口）对该比例 1 FAIL 其余 pass。**同批改进**：原早退路径在 `with self._lock` **内**调用 `_send_merged`（满窗路径在锁外）——两条发送路径现统一移到锁外，网络 IO 不再阻塞其它分组的 `enqueue`。**新增观测**：强制发送时告警记录"实际耗时 / 上界 / 偏差 ms"，续期时调试记录"下次触发时刻"。**过程更正**：专项分析前两次各错一次（先断言必然越界一个完整窗口——`w` 整除 `MAX` 时其实不越界；再由该整除特例错误推广为"永不越界"），最终结论以多比例实测为准；此更正已记入 `notification_coverage.md` §六。
- **i18n 语言状态执行上下文安全（2026-09-26 专项）**：`i18n/__init__.py` 的当前语言由模块级全局 `_lang`/`_current` 改为 `contextvars.ContextVar`（`_lang_var`，默认值即 `DEFAULT_LANGUAGE = "zh_CN"`）。**修复的缺陷**：原实现下任意线程调用 `set_language()` 会改写**所有**线程看到的语言，而 `t()` 的调用方（通知构建器 `_builders_*.py`、渲染器 `renderer.py`、聚合器 `aggregate_buffer.py`）都在 `ThreadPoolExecutor`（6 文件）与 `asyncio`（8 文件）中执行，会渲染出错误语言的文案。**选型**：不用 `threading.local()`（asyncio 下同一线程多任务共享，不安全）；不加锁（锁无法表达"同一线程内嵌套切换"，且给热路径加锁引入无谓竞争）；不再缓存翻译映射（`_translations[lang]` 是 O(1) 字典取值，缓存副本会让"语言"与"映射"两份状态可能不一致）。**API**：`set_language`/`get_language`/`t`/`_` 签名不变；新增 `language()` 上下文管理器（基于 `ContextVar.set()` 返回的 token，嵌套与异常路径均精确恢复）、`SUPPORTED_LANGUAGES`、`DEFAULT_LANGUAGE`。**兜底**：非法语言码回退 `DEFAULT_LANGUAGE` 并告警（不静默接受——未知语言会让 `_translations.get(lang, {})` 取到空表，进而使 `t()` 全量返回键名，比回退更难排查）；`get_language()` 永不返回 None。**行为变更（有意）**：子线程/子任务不继承其它线程设过的值，一律从默认语言开始（原全局语义下"工作线程跟随最后设置者"是竞态而非特性）；`asyncio.create_task` 仍按 contextvars 语义继承创建时的上下文。**性能**：同口径实测每次翻译 +0.096 µs（0.182 → 0.278 µs），单条通知典型 3–6 次 `t()` 调用故额外开销 ~0.6 µs，相对该通知的网络耗时（10^5 µs 量级）可忽略；`t()`/`_()` 内联 `_lang_var.get()` 以免多套一层函数调用（实测会让每次翻译近倍增至 ~0.32 µs）。契约由 `tests/test_i18n_thread_safety.py`（17 例：多线程竞争/线程池/嵌套切换/异步隔离/兜底）锁定。
- **登录失败安全告警（2026-09-26，第 8 批 P0 事件）**：事件 `security_login_failed`（构建器 `_build_security_login_failed_message`，载荷 `from_ip`/`failures`/`window_seconds`/`username`，level=warning）。触发点在 `docker/auth.py::login` 的失败分支，经 `_notify_login_failure()` → `write_audit(action="LOGIN_FAILED")` + `NotificationManager.send_event`。**阈值门控**：`LOGIN_FAILURE_ALERT_THRESHOLD = 5`，与限流闸门 `MAX_ATTEMPTS = 100` **故意解耦**（后者为压测放宽，作告警阈值几乎不会触发）；按 IP 在 `LOCKOUT_SECONDS` 窗口内累计，且**只在恰好达到阈值时发一次**（继续失败不刷屏；登录成功 `clear_login_failures` 清空后可再次触发）。**未认证路径**：`send_event` 之外显式传 `user_id=None` 写审计（`audit_logs` 允许 NULL，v45 迁移口径）；告警/审计任何异常都不得改变 401 响应语义。**审计与文案均不含密码**。事件同时满足 e2e 契约的四个断言（注册/构建器/触发点/字段双向一致），故不在 `SECURITY_EVENTS_BY_DESIGN_UNTRIGGERED` 豁免集内。同批把 `POST /api/login` 纳入 G-043 敏感端点清单，并把门禁扫描范围扩到 `docker/auth.py`。契约由 `tests/test_security_login_failed.py`（11 例）锁定。
- **列表字段名 i18n（2026-09-26，第 6 批）**：`notification/renderer.py` 新增 `_field_label()` 与 `_LIST_FIELD_KEYS` 映射，把 `ListBlock.items` 的**数据字段名**翻译为展示文本。**修复的缺陷**：`FeishuCardRenderer._render_list` 原实现取 `block.items[0].keys()` 原样作表头（`header_cells = [... f"**{k}**"]`），中文用户在飞书卡片表格里看到 `number` / `name` 这类英文数据键；`BlockRenderer._render_list`（纯文本基类）同理渲染出 `number: GB/T 1-2024`。字段名 → i18n 键：`notification.renderer.field.{number,name,status,detail,path,reason}`；未登记或翻译缺失时回退为通用占位 `notification.renderer.field.unknown`（「字段」/「欄位」/「Field」），**绝不回退为原始键名**——暴露内部字段名正是本批要消除的问题。**只翻译字段名，行数据原样保留**；调用期取 `t()`，故 `set_language` 后表头随之变化。契约由 `tests/test_notification_renderer.py::TestListFieldLabelI18n`（5 例）锁定。注：`TelegramRenderer._render_list` 早已只显示值（丢弃键名），无需修改；`DesktopRenderer` 的 `f"{key}：{value}"` 同属此类问题，但本批范围限飞书表头，未纳入。
- **通知聚合/去重职责边界（2026-09-26，第 4 批：职责固化）**：项目内有**三套**名字相近但层次不同的机制，此前边界模糊，现于代码注释与本表固化，**禁止越界**：

  | 层次 | 组件 | 唯一职责 | 明确不做 |
  |------|------|---------|---------|
  | L1 服务端聚合 | `notification/aggregate_buffer.NotificationAggregator` | 时间窗口聚合：按「事件类型 × 关联实体」累积，窗口/数量双触发，生成摘要后投递 | 不做消息格式化（→ `renderer.py`）、渠道路由与发送（→ `manager._send_now` / `channels/`）、静音时段判断（→ `manager._is_quiet_hours`）、桌面去重；**不派生** `target_id` |
  | L2 桌面协调 | `core/notification_aggregator.NotificationAggregator`（单例） | 桌面托盘的暂停/恢复、自动暂停触发（30s 内 3 条警告/错误 → 暂停 5 分钟）、暂停状态持久化、桥接 L1 | 不自己合并消息（委托 L1）；`_extract_topic` 把标题映射为主题串作为 `target_id`，是桌面链路的实体标识来源 |
  | L3 瞬时防抖 | `platform/notify.py:_check_dedup` | 3 秒内**同标题字面相同**的托盘气泡丢弃（防重绘） | 不做主题分组、不合并内容 |

  **B0.5 V1/V5 边界（2026-12-02）**：L2 `core/notification_aggregator.py` **不再 import PyQt6**，Qt 定时/托盘桥迁至 `platform/desktop_bridge.py`，Core 只保留 `set_post_to_main_thread()` 注入点；未注入时同步直调，故服务端/无头/CLI 环境可运行（受控测试 `tests/test_notification_aggregator_bridge.py`）。

  **关键事实（易误判）**：① L2 与 L3 是**独立链路、不共享状态**——L1 服务 `manager.send_event` 触发的服务端通知（Web / Webhook / 定时任务），L2 服务 `platform/notify.py` 触发的桌面托盘通知，两者仅通过"L2 持有 L1 实例并委托 `push()`"相连；② L3 与 L2 **在调用路径上互斥**：`NotifyService.show/show_warning` 在 `auto_pause_enabled` 为假时走 `_check_dedup` + 立即显示，为真时走 `should_show()` → L1（0.3 秒窗口合并），同一时刻只有一条生效；③ `_do_send` 只做"是否聚合"的分支决策，合并逻辑全部委托 L1。渠道层（`channels/`）**没有任何消息合并逻辑**——钉钉的 URL 加签是签名计算，与布局无关。
- **通知渠道异常处理（2026-09-26）**：`notification/channels/{dingtalk,feishu,wechat}.py` 的错误响应体读取分支（`except Exception: pass`）统一为「记录 `read_exc` + 以 `<body 读取失败: ...>` 标记回填 `body` + `logger.debug`」，三个渠道的外层 `logger.warning` 统一补 `exc_info=True`。**动机**：原 `pass` 使"服务端未返回 body"与"body 读取失败"两种情形在日志里不可区分（都表现为 `body=`），且外层告警丢异常栈。捕获本身**不是**吞错——外层已设置 `last_error`、记录告警并 `return False`，故内层只影响诊断文本丰富度。全链路审计脚本的吞错计数由此从 3 归零（`scripts/audit_notification_chain.py --scope notification`）。
- **聚合分组键（2026-09-26，第 3 批：target_id 分组修复）**：`notification/aggregate_buffer.py` 的缓冲键由「仅事件类型」改为「**事件类型 × 关联实体**」——`_group_key()` 用 US 分隔符（`\x1f`）拼接 `event_type` 与 `target_id`，`_events_in_group()` / `_group_entity()` 负责还原，使 `_on_timer` / `flush` / `shutdown` 的发送都能取回真实事件类型。**修复的缺陷**：`channel.py` 的 `target_id` 字段注释承诺"同 event_type 下按 target_id 分组"，且 `manager.py` 一路透传该字段，但 `enqueue` 只按 `msg.event_type` 建键——不同业务对象（不同任务、不同标准）的通知被合并进同一条"聚合通知（N 条）"，用户无法分辨各自结果。`target_id` 缺失（空串或纯空白）时回退为纯事件类型分组（同类仍聚合，绝不把不同实体混为一组）。**同批对齐三处默认值不一致**：`notification.aggregate_enabled` 的 manager 回退值 `False` → `True`（与 `defaults.py:79` 及 `events.py` 的"所有事件均经聚合器"声明一致；原回退值会让缺该键的旧配置静默关闭聚合）；`DEFAULT_WINDOW_SECONDS` 60 → 5、`DEFAULT_BATCH_SIZE` 20 → 50（与 `defaults.py` 的 `aggregate_window_seconds` / `aggregate_max_events` 同口径，避免"直接构造聚合器"与生产行为分叉；生产路径由 manager 显式传值，故这两个常量只在测试/独立调用时生效）。契约由 `tests/test_aggregate_buffer.py::TestGroupKeyUsesTargetId`（6 例）锁定；原 `test_same_event_type_merged_after_shutdown` 断言的正是缺陷行为（合并成 1 条 / count=5），已改写为 `test_different_target_ids_not_merged_after_shutdown`（2 条 / count={2,3}）。**未修（预存）**：`_on_timer` 在未达 `MAX_WINDOW_SECONDS` 时"发送当前缓冲并续期"，意味着每过一个窗口都可能发一条，最长延迟可能超过 300s 一个窗口——属预存问题，另排工单。
- **安全告警投递（2026-09-26，第 2 批安全审计闭环）**：新增 `notification/security_notifier.py`。**它绝不调用 `NotificationManager.send_event`**——凭证类告警必须在"新凭证落库之前"送达**旧**渠道，而 manager 路径的三重延迟会让告警流向攻击者控制的新地址：① 聚合缓冲（`notification.aggregate_enabled` 默认 True）只入队，实际发送推迟到窗口到期；② 静音时段命中时写入 `notification_queue` 表延后补发；③ `send_event` 首行受 `notification.enabled`（默认 False）门控。故该模块按"指定用户"读旧凭证 → 构造**临时渠道实例** → `concurrent.futures` 并发同步 `send()`（总超时 5s 封顶）→ 才允许调用方落库。三个新事件（`notification_credential_changed` / `security_password_changed` / `security_token_refreshed`）仍登记于 `events.py` 并配 `_builders_system.py` 构建器，但**有意豁免** `tests/test_notification_e2e.py` 的"必须有 send_event 触发点"契约（见该文件 `SECURITY_EVENTS_BY_DESIGN_UNTRIGGERED`），投递正确性由 `tests/test_p0_security_endpoints.py` 锁定（含"send 必须先于 set_channel"的顺序断言）。紧急降级开关是**环境变量** `PILOTSTD_SECURITY_NOTIFY_ENABLED` 而非配置文件——凭证变更端点自身能写配置，放配置里等于给攻击者一个关闭告警的把手。`client_ip(request)` 对测试替身做类型校验（`MagicMock` 的任意属性都返回 Mock，直接入审计 detail 会让 `json.dumps` 崩溃）。
- **通知**：事件驱动 → 渠道独立适配（企业微信/飞书/钉钉/Telegram），支持聚合缓冲与桌面格式化。模板文案统一走 i18n 层级键且**在调用期取 `t()`**（模块级求值会把语言固化在 import 时刻，运行时切换语言失效）；状态类判定使用数据口径（`_format_utils.is_abolished_status`），**禁止拿展示文案参与逻辑比较**（en/zh_TW 下 `t(...)` 与数据中的中文状态永不相等）；渲染层 / 聚合层 / 桌面层 / 渠道层的用户可见文案亦已外置为 `notification.renderer.*`、`notification.aggregated.body.*`、`notification.desktop.level.*`、`notification.channel.*`、`notification.channel_test.*`、`notification.manager.*` 键族；发送层不再追加标准号（与 telegram 同口径 `57f58a6c`，避免与构建器渲染重复）。构建器按「语义阶段」分文件（2026-09-26 G-010 治理）：`_builders_batch.py` 只留下载/收藏/批次类，`_builders_task_results.py` 承接扫描/查询/归档/规范化/状态迁移/公告抓取类——两者**无共享模块级符号**（AST 实测），故拆分不产生反向依赖；调用方一律经 `_message_builders.py` 重导出，增删构建器文件不需要改管理器。管理器本体同轮拆出 `_manager_ops.py`（写发送日志 / 日志分页查询 / 已读标记 / 未读计数 / 过期清理）：这 5 个方法只依赖数据库连接，与「事件 → 渠道分发」主流程无共享局部状态。**采用组合而非继承**——`tests/test_architecture_mixin_guard.py` 明令除 `_WindowLifecycleMixin`（Qt 硬约束）外禁止新增 Mixin，并指定 Composition（ADR-010）；第一版为换取“调用点零改动”用了 Mixin，被该守护测试拦下后改为 `self.ops = NotificationOps(self)`，对外接口相应改为 `mgr.ops.get_logs(...)` 等（`docker/api/notification.py`、`docker/scheduler.py`、测试已同步）。ops 持有宿主引用而不是拷贝 `_db`：只有调用期读取才与拆分前各方法体逐字节不变的语义一致。**WebSocket 广播已彻底移除（阶段 0，2026-10-02）**：原 `NotificationManager.__init__` 的 `ws_broadcast` 形参、`self._ws_broadcast` 属性、`_send_now` 尾部的 `_broadcast_to_ws` 调用与 `_manager_ops.broadcast_to_ws` 方法全部删除——生产唯一构造点（`pilotstd/manager/facade/_base.py:250/:271`）从未传该回调，故 `_ws_broadcast` 恒为 `None`、广播线程永不创建（服务端实现已于 `1784ecbe` 删除）。Web 端通知改为 **30 秒轮询 `GET /api/notification/logs`**（`web/src/composables/useNotification.ts`，含页面隐藏时暂停）。设计方案见《通知架构重设计》（原 `docs/plans/notification-redesign/06-阶段0-1实施方案.md`，**已归档到 `docs/.local/archive/`，不入库**；本文档的「通知」章节已吸收其结论）。

- **主题索引数据加载降级（2026-12-03，v0.258.0）**：`core/_topic_index.py` 原实现「数据文件缺失即抛错（避免静默退化）」，但该模块被 `core/notification_aggregator.py` **模块级 import**——打包后数据文件缺失（onedir 漏打包/AV 清理）会在**导入期**把设置页、托盘、主窗口整条启动链一起带崩。现改为：`_load(path=None)` 对文件缺失/JSON 损坏/结构不符**统一降级为空表 + WARNING**（消息含数据路径与异常类型），消费方 `_extract_topic` 对空表已有「事件键 → 关键词 → 标题兜底」分支，最坏结果只是聚合主题分组退化，不再升级为启动崩溃；数据正常时行为不变（内置数据 44 条映射）。契约由 `tests/unit/core/test_topic_index_fallback.py`（正常/缺失/损坏/缺字段 + 数据不可读时 `notification_aggregator` 仍可 import，子进程实测）锁定；打包侧同步把 `topic_index_data.json` 等运行时数据登记进 `desktop/PilotStd.spec` 的 `datas`（见 `docs/ops/2026-12-03-win-onedir-packaging.md`）。

**标准样品编号（2026-10-21）**：parse_std_number 增加 NN-NNNN-FNN-YYYY / GSB NN-NNNN-YYYY 解析，避免通用标准号正则截断尾段。

**标准样品编号（2026-10-21）**：`parse_std_number` 增加 `NN-NNNN-FNN-YYYY` / `GSB NN-NNNN-YYYY` 解析，避免通用标准号正则截断尾段。

**样品/标准分类（2026-10-21）**：GB_CODES 仅保留 GB/GB/T/GB/Z；GSB 单独作为 SAMPLE_CODES，classify_std_code 对 GSB / NN-NNNN-FNN 返回 sample，不再误归 GB。

**GB 细分与文件名安全（2026-10-21）**：新增 classify_document_type 返回 gb / gb_t / gb_z / sample；classify_std_code 仍返回粗粒度 gb 供适配器路由。make_standard_filename 通过 safe_code_for_filename 去掉 /，GB/T、GB/Z 落盘为 GBT、GBZ，并新增 Windows 文件名安全测试。

**公告记录语种（2026-10-21）**：v70 重建 `announcement_record`，增加 `language`/`foreign_name`，唯一键含语种；迁移文件 `_migrate_v70_announcement_record_language.py`。

**v70 重试（2026-10-21）**：迁移先清理残留 nnouncement_record_v70，并在重建期间临时关闭外键（子表引用），完成后恢复；支持失败后原地重入。

**本地 OCR（2026-10-22）**：`announcement/ocr/_local.py` 提供 RapidOCR CPU provider；`ocr.provider=local` 时用于扫描版 PDF；Docker 运行库随镜像，模型随 RapidOCR wheel。

**OCR 设置与诊断（2026-10-22）**：设置项 `ocr.provider` 增加中文“识别方式”标签与本地/云端选项；`GET /api/announce/ocr-status` 返回 provider、依赖、模型目录与安装状态，便于部署诊断。

**公告记录语种（2026-10-21）**：v70 重建 `announcement_record`，增加 `language`/`foreign_name`，唯一键含语种；迁移文件 `_migrate_v70_announcement_record_language.py`。

**通知渠道守卫（2026-10-22）**：双形态渠道（webhook/app 二选一）在 `_init_channels` 中必须至少一种形态字段齐全才实例化，避免未配置渠道每次发送都记 failed；`parse_retry_after` 对非字符串参数做 `str()` 归一。

**通知展示守卫（2026-10-22）**：公告抓取汇总的 `samr_gb/samr_hb/samr_db` 适配器名改为 `notification.announce.source.*` 中文标签；站内访问地址未配置时，同一消息只追加一次提示块，避免多渠道发送重复追加。

**通知键名（2026-10-22）**：可信 IP 的 `ip/update_time/status` 字段名改走 i18n；未知事件兜底不再 `str(data)`；`samr_gb/hb/db` 适配器名、事件类型、渠道名均本地化。

**备份分类（2026-10-22）**：auto_backup 投影按 data.success 分支，成功归 task_result、失败归 anomaly_alert；策略层 get_channels_for_event 透传 data。

**通知默认值（2026-10-23）**：suppress_nochange 默认 False；auto_backup 成功/失败按 task_result/anomaly_alert 分支。

**通知策略分支（2026-10-23）**：策略查询透传 data，auto_backup 成功归 task_result；无变化默认不抑制。

**时效性通知/排除（2026-10-24）**：validity_batch_report 增加替代新标准号；到期查询联查 file_index，排除路径含 storage.expire_folder 的标准；未配置渠道不再写 failed 日志。

**时效性处置（2026-10-24）**：状态变为废止/被代替时自动移动文件到配置的过期作废目录；到期查询联查 file_index 排除该目录。

**时效性替代标准（2026-10-24）**：状态变化通知携带替代标准号；GB 家族替代标准自动写入 download_queue；废止状态自动移入过期作废。

**通知标准名（2026-10-24）**：NotificationMessage 增加 standard_name；时效性状态/失败/轮次汇总、查询失败、过期移动、替代补查、下载开始均拼接标准号与名称；聚合状态沿用名称。

> **路径类型守卫（2026-10-27，A-16）**：`paths.get_library_root()` 对 `storage.root_dir` 增加类型检查——非 `str` 直接抛 `TypeError`（**不能**用 `isinstance(..., os.PathLike)` 判定，MagicMock 会被其 `__subclasshook__` 误判为 PathLike）（消息为英文，避免 G-047）。起因：测试把 `MagicMock` 当 `cfg` 传入时，mock 的返回值曾被当作路径，在 CWD 建出 `mock.cfg.get()` 目录；守卫让这类错误快速失败，不再产生垃圾目录。

> **通知日志日期过滤（2026-10-29，A-26）**：`NotificationOps.get_logs` 对仅日期（`YYYY-MM-DD`）的 `start_date`/`end_date` 补时间边界（`T00:00:00`/`T23:59:59`）——原字符串比较会排除当日记录；带 `T` 的入参原样使用。

> **通知日志只读字段（2026-10-29，A-30）**：列表接口新增 `notify_event` 与按配置白名单裁剪的 `task_context`（默认 `duration_seconds`/`stage_tier`，新增键改 `notification.logs.task_context_whitelist`）；新增 `GET /api/notification/logs/{id}/diagnostics`（仅 admin，固定返回 callback_data/channel_message_ids/actions/attachments）。
> **通知日志 level 只读筛选（2026-12-01，C-01）**：列表接口新增 `level=info|warning|error` 参数，按落库 `level` 列精确匹配（新行真值、历史回填值；空列旧行不参与筛选），不改任何写路径与权限；口径见 ops 附录 §11。
> **通知配置分层（A-28，2026-10-30）**：新增 pilotstd/core/config/scope.py 归属判定（系统级：总开关/回调密钥；用户级：静音/规则/渠道凭证）；scripts/migrate_notification_scope.py 默认 dry-run，--apply 前备份 config 与 user_preferences/notification_policy，静音键写入偏好且保留 config 原键（回滚）。
> **A-28 更新（2026-10-30）**：渠道白名单键 `notification.channels.allowed` 归系统级；未知键告警一次；迁移脚本支持 `--reset`/`--force`，失败不写标记。
> **A-28 阶段二（2026-10-31）**：enabled_for(user_id) 组合系统 AND 用户；静音判定偏好优先、解析失败回退 config；_is_quiet_hours 兼容无参替身。
> **T-42（2026-10-31）**：渠道限流改为“码优先 + 关键词兜底”；已取证 企微 45009 / 飞书 99991400，钉钉/Telegram 保持兜底。
> **rate_limited_by（2026-10-31）**：限流命中日志从 debug 提升到 info（code/keyword），便于事后排查误判。
> **归档通知正文（2026-11-07）**：archive_complete 构建器始终写 `body`（count/skip/fail/dirs）；零搬移时 notification_log 也能看到“发生了什么”，不再只有标题。
> **公告回看/漏跑默认值（2026-11-07）**：`announcement.lookback_days=7`、`announcement.missed_after_hours=36` 写入配置默认值；抓取服务据此回看并告警，不影响 checkpoint 推进。
> **时效性检查病历（2026-11-07，v76）**：新增 `validity_check_log`，每次检查保存标准号/时间/证据/状态/来源/失败原因/结果 JSON；失败仍发 `validity_standard_failed`，保留期默认 90 天。
> **时效性中间报告真实进度（2026-11-10，P1-02）**：`_validity_pipeline._apply_validity_result` 每 10 条变化发的 `validity_batch_report`，`count` 改为已处理条数、`changed` 为累计变化数、`failed` 为累计失败数，不再硬编码 `0/10/0`；最终报告口径不变。
> **手动检查计数（2026-11-10，P1-01）**：`docker/api/validity.py` 手动 `/api/validity/run` 改传 `update_counters=True`，与定时任务同口径；`checked_count` 是轮次累计，`/api/validity/history` 是按日聚合。
> **auto_move_expired 默认值（2026-11-10，P1-07）**：`FACTORY_DEFAULTS["validity.auto_move_expired"]=True` 是 2026-11-07 的有意决策；`validity_checker.should_apply_side_effects` 的 docstring 与 26 D-03 已统一为“默认开启，显式 false 才不搬”。
> **死配置清理（2026-11-11，P2-02）**：`FACTORY_DEFAULTS` 删除旧的 `update_interval` 键；validity 读取统一 `total_weeks`，旧 config 键即使残留也不读；API 兼容响应 `update_interval` 仍由 `total_weeks*7` 计算。
> **时效性 L2 失败可见（2026-11-07）**：在线查询异常从 debug 提升为 warning，避免静默回落到 L3；查询结果仍只经 `standard_info_cache` 精确命中落盘，validity 本身不保存完整查询明细。
> **过期搬移并行期（2026-11-07）**：`validity.auto_move_expired` 默认开启；被代替标准在新标准 `implement_date` 前只标记/通知，实施日后补搬并发 `expire_standard_moved`。
> **并发写入原子化（2026-11-07）**：`FileIndexRepository.upsert()` 改为单条 `ON CONFLICT(file_path) DO UPDATE`；`ValidityChecker.register_new_standard()` 改为 `INSERT OR IGNORE ... WHERE NOT EXISTS` + `rowcount` 判断首次登记，消除两处 SELECT+INSERT 竞争。
> **管理员系统通知可见性（2026-11-07）**：`NotificationOps.get_logs/get_unread_count/mark_logs_read` 增加 `include_system`；admin 默认看“自己 + 系统通知（user_id=0/NULL）”，普通用户仍只看自己，all=true 才是全部用户。
> **企业形态重试（2026-11-07）**：钉钉企业卡片、飞书应用消息接入 `_with_retry`（429/5xx/网络退避）；企业卡片创建成功但投递失败时重试可能重复建卡，属不丢消息的取舍。
> **通知内容颗粒度（2026-11-29，v0.222.0）**：近 7 日生产审计（`docs/ops/2026-11-29-notification-granularity-audit.md`，PR #76）后按"源头按批收敛 + 明确分工"治理：①`archive_complete`/`standard_first_registered` 一批 1 条（批量链路 `archive_standards(notify=False)` 抑制逐条，由 `batch_download_complete` 运行汇总承载；正文补本批总数/成功/失败/失败号 top3/耗时 ≤6 行）；②`announce_fetch_summary`=逐站计数、`announcement_fetch_complete`=只发新增/异常（无新增无失败**不发**；定时与手动路径同一分工，手动路径逻辑收敛到 `pilotstd/announce/notifier.py::notify_manual_fetch`）；③`notification.suppress_nochange` **默认 True**（`scan_empty`/0 新增检查默认抑制，抑制时写 info 日志留痕，见 D-60；部分取代 D-38）；④`notification_delivery_failed` 按「渠道+错误类型」1 小时窗口聚合并带失败计数（`delivery_health.classify_error`），新增 `notification_delivery_recovered` 恢复通知（告警后连续成功达阈值发 1 条，一次告警配一条）；⑤日常桶聚合摘要（旧日志里的 `daily`）由 `_format_utils.format_daily_aggregated` 生成"分项计数 + 失败明细 ≤6 行"。构建器拆出 `_builders_archive.py`（归档族）与 `_builders_system_health.py`（投递健康族）守 G-049。契约由 `tests/test_notification_granularity.py`（23 例）与 `tests/announce/test_notifier.py` 锁定。
> **有效性通知颗粒度 + 名称缺口（2026-12-02，v0.254.0，迁移 v82）**：①**删除** `_apply_validity_result` 每 10 条变更的中间 `validity_batch_report`（生产 id=5368/5370：与最终报告同 event_type，聚合后 body 拼接两份、后一份重复前一份全部变更明细）；一轮只发 1 条终态报告，进度改由系统日志（每批 info）+ 任务中心承担。②级别按 N-02 收敛：`failed==0 → info`、部分失败 `warning`、全部失败 `error`，**`changed>0` 不再升级 warning**（此前把"未知→现行/即将实施"的正常变更误标 ⚠️）。③`change_detail` 按标准号去重并保留顺序，标题/文案改"本轮"口径。④名称回退链 `announcement_record → file_index → download_queue → standards → 本轮 L2 结果`，全空展示 i18n"（名称未获取）"；`check_standard()` L1/L2/L3 均回传名称，`standard_validity.std_name`（v82）在 `update_status()` 中补写（只填空不覆盖）。契约由 `tests/test_validity_notification_granularity.py` 与 `tests/test_migrate_v82_validity_std_name.py` 锁定。

> **A-21 v71（2026-10-31）**：notification_log/queue 加 user_id（DEFAULT 1）+ 回填 + 用户维度索引；读写路径未改，中间态仍单用户（全 1）。
> **A-21 第二步（2026-10-31）**：日志读写带 `user_id`；`GET /logs` 普通用户强制自身、`?all=true` 仅 admin、与 `user_id` 互斥 400；failed-items 已按 user 过滤；release 仍内部定时任务。

> **A-21 收口（2026-11-01）**：写路径 user_id 空值显式归 1；get_current_role fail-safe；日志读写按 user 隔离。


> **A-21 第三步 3a（2026-11-01）**：新增 NotificationContext（user/admin/system）；send_event 接收 context，默认 system 落库 0；消息携带 user_id；渠道凭据路径未改（仍 manager 构造时初始化）。
> **A-21 3b-4（2026-11-01）**：渠道实例按 user_id 缓存（`_channel_registry`）；system 事件投递到所有 admin，无 admin 不发；`msg.delivery_user_id` 决定投递 owner，`msg.user_id` 只记归属（system=0）。

> **A-21 3b-4 修正（2026-11-01）**：admin 角色查询改用 ADMIN_ROLE 参数，避免 G-028 硬编码；渠道缓存逻辑不变。


> **通知凭证（2026-11-02）**：CredentialHelper.set_channel 允许 proxy_url 空串显式清除；其它空串仍保留旧值（防误清 secret）。


> **凭证清空审计（2026-11-02）**：允许空串清除的字段=webhook_url/proxy_url/corpid/agentid/touser/robot_code/card_template_id/open_conversation_id/app_id/receive_id/receive_id_type/chat_id；secret/token/password 类仍保留旧值。前端所有字段均为可编辑 InputText/Password，无 disabled。


> **A 组通知契约（2026-11-02）**：webhook_url 三渠道改 mask=false（空串可清空）；wechat.token 改 text_password+mask；diff 复用 CLEARABLE_EMPTY_FIELDS。


> **2026-11-02 B 组**：新增 _announce_detail_models.py 承载公告明细响应模型，避免 announce_detail.py 越过 G-010。


> **2026-11-02 Telegram 编码**：发送 payload 改 ensure_ascii=False + charset=utf-8，避免中文被客户端显示为 \\uXXXX 转义。


> **2026-11-02 A-35 聚合隔离**：daily 聚合键加投递用户段（2/daily/u<id>），合并消息显式保留 user_id/delivery_user_id；修复收藏事件被并成 user_id=0 的 daily 通知。

> **2026-11-03 有效性检查接通**：`run_validity_check` / `_process_validity_batch` 新增 `query_engine` 透传，L2 适配器比对从「仅测试可达」变为运行时可走；三级结论带 `evidence`（L1/L2/L3），副作用（搬「过期作废」/替代标准入 `download_queue`）改为**仅 L2 且 `validity.auto_move_expired=true`** 才执行，默认关闭，L1 名称关键词命中只记录不搬文件。`docker/scheduler.py` 的定时任务原以无参方式被 APScheduler 调用（三个依赖恒为 None、检查静默且无 L2），现于函数内惰性从 `get_manager()` 补齐。契约见 `tests/test_batch3_validity_wiring.py`。

> **2026-11-03 按钮 token 归属**：`_dispatcher.send_now` 铸按钮 token 由 `host._user_id`（恒为 manager 默认用户 1）改为解析出的 `delivery_user_id`；非默认用户的交互通知不会再拿别人的凭据验签。后台任务（收藏下载/到期提醒/单条放弃）的 `send_event` 补 `NotificationContext(scope="user")`，日志与投递同时按用户（此前落 user_id=0 且投给默认用户）。契约见 `tests/test_batch4_queue_and_notify.py`。

> **2026-11-03 配置密钥加密补全**：`config/crypto.py` 的敏感后缀原只认点号形式（`.api_key` 等），`ocr.baidu_api_key`、`telegram.bot_token`、`dingtalk.app_secret`、`wechat.webhook_url`、`wechat_ip.encrypt_secret` 一直明文落盘；现补下划线写法与渠道字段，并在 `ConfigManager._load()` 检测到明文时**自愈写回**（`has_plaintext_sensitive`）。离线迁移脚本 `scripts/encrypt_config_secrets.py`。DB 侧 `user_credentials` 本来就是 Fernet 加密，未改动。契约见 `tests/test_batch5_security.py`。


> **2026-11-04 有效性 L1 修复（D3-2）**：`check_standard` 的 L1 改为**只信否定**——先读
> `announcement_match.result_json.status`，仅在「被代替/已废止」时直接采信；
> `announcement_record.std_name` 只作为“废止”的正证据（且排除修改单行），
> **不再因为“公告里出现过该标准号”就判现行并 return**，L2 适配器恢复可达。
> 修复前实测：公告记录存在时适配器调用 0 次、废止标准被判现行。契约：
> `tests/test_validity_l1_l2.py`（含修改单名称不污染本体）。

> **2026-11-04 废止搬家闭环（D3-1/D3-3/D3-4）**：`update_status` 改为**先搬文件、成功后再写库**；
> `_move_expired_file` 返回 `[(旧路径, 新路径)]`，任一文件移动失败返回 `None`，调用方据此
> **放弃写废止状态**（下轮重试），杜绝“库说废止、文件还在原位”。选取范围精确到 `part`
> 并排除 `std_name LIKE '%修改单%'`；移动成功后 `UPDATE file_index SET file_path=?, status=?`，
> 索引不再指向已不存在的旧路径。契约：`tests/test_validity_move_closure.py`。

> **2026-11-04 口径与并发（D3-5/D3-6）**：`checked_count` 只累加**成功**样本
> （失败/超时不计）；`round_completed` 的分母改为 `standard_number GLOB '[A-Z]*'`，
> 排除历史脏行。L2 检查改为受控并发（`validity.l2_concurrency`，默认 3），
> 只并发网络查询、DB 写入仍在主线程串行。`FileIndexQuery.get_full_info` 的 JOIN 由前缀 LIKE 改为
> **精确归一化键**（去斜杠代号+编号[.分部]-年代号），不再把 `GB/T 12340` 误配到 `GB/T 1234`。契约：`tests/test_batch3_edge_fixes.py`。

> **2026-11-04 审计补丁（搬家/保留期）**：`_move_expired_file` 部分失败时**回滚已搬文件**
> 再返回 None，避免下一轮拿失效旧路径无限重试；搬文件 SQL 改用 `logical_code IN (...)`
> 保留索引可用性，并同时按 `std_name` 与 `file_path` 排除修改单。
> 保留期清理区分时区：`audit_logs.timestamp` 是 UTC（`datetime('now')`），
> `pipeline_runs.created_at` 是本地时间（`datetime('now','localtime')`）。

> **2026-11-04 safe_move 权限修复**：`chmod(src, S_IWRITE)` 在 POSIX 上会清掉读位（0o200），
> 随后 `copy2` 读源文件触发 PermissionError，Linux 容器搬“过期作废”因此必然失败；
> 改为 `st_mode | S_IWRITE | S_IREAD` 保留读位。契约：`tests/test_validity_move_closure.py`。

> **2026-11-05 迁移前引导（database.py）**：空白库在 v23 前预建 `standard_info_cache`（v10 形态，v23 再补三列），
> v37 前按“无 user_id”重建 `notification_policy`（v35 已带该列且 UNIQUE 引用，SQLite 不能直接 DROP），v37 后补
> 唯一索引 `uq_policy_user_channel`。目的：让 v23/v37 走正常路径，不再靠 `except` 吞 `OperationalError`；
> 已执行迁移源码保持不可变（P-106）。契约：`tests/test_migrations_blank_db.py`。

> **2026-11-05 启动归档对账（archive_reconcile）**：应用启动时扫描 `file_index`，路径不存在的文件
> 到“过期作废”目录按同名回填；仍找不到记 WARNING；过期目录中未被 `file_index` 引用的文件移入
> `<root>/.recycle/expired_orphans/<时间戳>/`。用于兜底“搬运完成、DB 未提交”的强杀窗口（C-2）。

> **2026-12-13 V4-01/03 半截可查（archive_reconcile）**：同一启动对账新增“盘上有、`file_index`/`doc_index`
> 均无”的扫描，为每个未登记文件写一条 `audit_logs`（`action=ARCHIVE_ORPHAN`，detail 含 `path/reason/
> detected_at`）；**只记录，不自动登记/移动/删除**，不承诺 `pipeline_items` 状态收敛。按路径去重，
> 单轮最多 100 条；审计写失败只 WARNING，不阻断启动。同批清理 `_quarantine` 下的历史 `file_index`
> 行（`action=QUARANTINE_INDEX_REMOVED`），隔离文件不登记；审计写失败则不删，避免新的无痕删除。

> **2026-12-16 V4-01/03 修复**：启动对账对仍指向缺失路径的 `file_index` 行，若归档目录树中
> 恰好存在唯一同名未登记文件，则把 `file_index` 与 `standards.local_path` 改到该文件并写
> `ARCHIVE_PATH_REPAIRED` 审计；多名同名/多同名文件不猜，保留 `ARCHIVE_ORPHAN` 记录。

> **2026-12-13 V4-06 路径归一**：`path_guard.normalize_path` 统一剥离 Windows
> `\\?\`/`\\?\UNC\` 前缀后再 `realpath`，`get_allowed_roots` 与 `validate_path_in_root` 共用；
> 修复 `/api/scan` 返回带前缀路径、回传 `/api/archive` 被判越界 400。真正的文件 I/O 仍走
> `file_utils.ensure_long_path`；`/api/scan` 响应本身仍带前缀（已知残留，不写“已消除”）。

> **2026-11-05 文件移动与并发（B3/B4）**：`safe_move` 支持 Windows 长路径（>240 自动加 `\\?\` 前缀）、
> 源/目标被占用时 `PermissionError` 指数退避重试（3 次），临时文件改为 `pid+uuid` 防并发截断；
> 源文件最终仍被占用时回滚目标副本并返回 False（源保留、无重复文件；2026-11-05 晚修正）。`Database.execute` 对
> `database is locked` 增加 3 次指数退避重试，叠加 WAL + `busy_timeout=5000`。

> **2026-11-06 时间与并发（阶段 6）**：新增 `pilotstd/core/time_utils.py`（`now()/iso_now()/parse_iso()/to_iso()`），
> 所有业务时间统一输出带偏移量的 ISO 8601；v73 迁移把历史 `*_at`/`timestamp` 列的裸时间字符串补齐为
> `YYYY-MM-DDTHH:MM:SS+08:00`（已带偏移的值不动）。retention 查询改用 `datetime(col)` 比较，避免
> `T`/偏移量导致的字符串比较失效。

> **2026-11-08 静默吞错收口（U34-C2）**：`_validity_pipeline._std_name` 的 DB 查询失败**保持 `debug`**
> ——它只影响有效性详情列表的「名称」列（查不到就显示标准号），判定结果不变；已在 `except` 内补注释
> 说明「为什么只 debug、为什么不升级」，避免被后续普查误判为吞错。
> 同类「可选增强降级」还有 `query/routing/scorer.get_profile`（站点配置覆盖 → 默认权重）与
> `query/engine/_routing._resolve_base_route`（评分器失败 → 回退硬编码路由），均保留 debug + 注释。

> **2026-11-09 归档/索引日志升级（U-3/U-4 批 1）**：5 处 `debug` 升 `warning`——
> `config/manager.save`（写前备份失败，原配置仍在使用）、`download_utils._parse_csv_content`
> （下载列表解析失败，不再与「本来没有任务」同形）、`file_index.validate_paths`（删除无效索引记录失败，
> 脏记录会长期残留）、`file_utils.hash_file_content` 的 `getsize` 与读取两处（返回空哈希的契约不变，
> 但「文件被静默跳过索引/去重」可见）。manager 侧 6 处见 manager.md 同日条目。

> **2026-11-09 通知开关默认开 + health unknown（U-3/U-4 批 2a）**：
> `NotificationManager._read_user_enabled` 的**两条异常分支**（DB 查询失败 / 行缺列）由
> 「返回 `None` 让调用方回退」改为 **`warning` + 直接返回 `True`（通知开关默认开）**——
> 读不到配置不等于用户关掉了通知；`enabled_for` 的 `None → True` 回退逻辑对显式 `None` 仍保留。
> 同批（不属于本模块）`docker/api/health._is_private_ip` 非法 IP 由「静默 `False`（当公网 → 403）」
> 改为 **`None`（unknown）+ warning**；`health_check` 对 unknown 采取 **fail-safe 拒绝**——
> 额外记一条 warning 后返回 403（与公网同处理），**不因解析失败而放行**。

> **2026-11-09 通知渠道凭证读取失败可见化（U-3/U-4 批 2b）**：`NotificationManager._channel_credentials`
> 的 `except` 由 `debug` 升 `warning`（保留 i18n 键 `notification.manager.credential_read_failed`）——
> 单渠道读不到凭证时轮询继续、该渠道本轮不发送，属「单渠道失败继续」而非全局失败，故**不升 error**。

> **2026-11-13 P2-10 批 1（配置/文件工具/cache 逐条 triage）**：`ConfigManager._load()` 的
> 「主配置损坏 + 写前备份 `.bak` 也不可用」分支由 `debug` 升 **`warning`**——下一步即以工厂默认值
> 覆盖用户配置，是「静默丢配置」的唯一现场（`config/manager.py`）。同批评估的 `cache_manager`
> 三处 cache_config 读取回退、`file_utils` 三处清理失败、`file_index` 延迟查询回退、`name_resolution`
> 三处解析降级均保留 `debug`/空返回（回退即预期行为、无数据丢失、热路径防刷屏），理由逐条登记在
> `docs/debt/p2-10-silent-errors-triage.md`；G-050 基线随之 168 → 165。
> 契约：`tests/test_p2_10_silent_error_triage.py`。

> **2026-11-13 通知聚合 shutdown 后回调（P2-10 exit-1）**：`NotificationAggregator` 新增
> `_closed` 标记——`shutdown()` 置位后，晚到的 `_on_timer` / `_schedule_next` 直接返回，
> 不再续期或写 `debug` 日志。根因：pytest 捕获关闭后回调仍 `logger.debug`，线程内抛
> `ValueError: I/O operation on closed file`，导致「全绿但进程 exit 1」。契约：
> `tests/test_scheduler_timer_drift.py::test_timer_callback_after_shutdown_is_dropped`。

## 库根归位准入目录（path_rules，2026-12-14）

- 2026-12-14 用户裁定：库根 900 个文件留在库内、分目录归位；`path_rules` 新增
  `LEGAL_DIR_NAMES = {"标准图集", "工程资料", "参考资料"}` 与 `LEGAL_REL_DIRS = {"工程资料/图纸"}`，
  作为**额外**合法目录（标准分类目录仍由 `get_folder_name()` 决定，二者并集使用）。
- 判定：`is_legal_dir(name)` 只认顶层目录名；`is_legal_rel_path(rel_path)` 按相对库根路径的
  首段准入，允许 `工程资料/图纸` 等子目录，拒绝空串、绝对路径与 `..` 越界。
- 边界：这两项**不是**跳过目录——`@eaDir`/`.recycle` 仍只由 `SKIP_DIR_NAMES` 判定；
  扫描侧 `标准图集` 仍在 `scan.skip_folders` 中（配置口径），与本准入清单不互相替代。
- 回归：`tests/unit/core/test_path_rules.py`。

## 文件索引启动校验（2026-11-15 加固）

`FileIndexRepository.validate_paths()` 在启动后逐条检查 `file_index.file_path` 是否存在，失效则删除。
2026-11-11 21:41 远程容器启动时 `/standards` 挂载未就绪，该逻辑把 **820 条**索引全部删除
（日志：`file_index 启动校验完成（延迟 5.0s），清理 820 条失效记录`），导致 P2-11 的 TSG 证据丢失。

现加**批量删除保护**：总行数 ≥ `_MASS_DELETE_GUARD_MIN_ROWS`（50）且缺失占比 ≥
`_MASS_DELETE_GUARD_MISSING_RATIO`（0.9）时，判定为挂载/根目录异常，**跳过删除并 WARNING**，
交人工确认；小比例失效行仍正常清理。回归：`tests/test_file_index_validation_guard.py`。

2026-12-14（P1-11）：`validate_paths()` 删除前逐行写 `audit_logs`（action
`FILE_INDEX_INVALIDATE`，detail 含 `id` / `file_path` / `reason=path_missing` /
`missing_count` / `total_count`）；审计写失败或无 id 时该行**保留不删**，其余行继续；
启动日志输出被删 id 列表（前 50 条）。回归：`tests/test_p1_11_validate_paths_audit.py`
（逐行审计 / 审计失败不删 / 单行失败不影响其他行 / mass-delete 保护不写审计）。

## 标准号登记（2026-11-15 加固，P2-11 根因）

- `std_utils.build_standard_number(code, number, part, year)`：空代号/非法编号返回空串，杜绝 `" 11-2020"` 畸形键；`CANONICAL_KEY_RE` 定义规范形态。
- `ValidityChecker.register_new_standard`：只接受 `CODE number[.part]-year` 且无前导空格；畸形键拒绝并 WARNING。
- 背景：归档时 `logical_code` 为空会拼出前导空格键，线上 `standard_validity` 累计 7 条且每轮复检复现；数据修复（合并 5 / manual 2）已在线上快照副本验证，生产 apply 待窗口。

## 标准号解析加固（2026-11-15，P2-11 后续）

- `parse_std_number` 入口新增合订本残片归一（`47008-1947 010-2010` → `47008-2010`，不再把 1947 当年份）
  和 TSG 字母前缀通道（`TSG Z8002-2022` → code=TSG、number=8002、num_prefix=Z）。
- 背景：`bddc6943`（2026-08-20）的合订本归一只在 `scan/parser/_text_cleaner.py`，归档/validity 路径用的
  `parse_std_number` 未覆盖，导致 ` 47008-1947` 畸形键；回归见 `tests/test_p211_root_cause.py`。

## M1 工具补充（2026-11-15）

- `std_utils.build_standard_number` 增加 `num_prefix`（`TSG Z8002-2022` 保留 Z）；归档核销
  `_resolve_archived_pending` 同时尝试“无前缀键 + 带前缀键”，修复 Z 前缀 pending 漏核销。
- `_mini_bucket._record_no_result`/`_overflow._try_overflow_site`：查询未找到（None/哨兵）时
  计 `no_result`，与 `quota_exhausted`/`chain_exhausted` 并列。

## M2 P2 双用户隔离（2026-11-16）

- `_suppression_queue._QUEUE_MESSAGE_FIELDS` 增加 `delivery_user_id`，补发按队列 owner 选渠道；
  `enqueue` 保留 `user_id=0`（system 不再被写成 1）。
- `aggregate_keys.group_key` 增加 `u{origin}` 用户维度（批次键 `1·uN·batch·notify`、常规键
  `2·notify[·entity]·uN`、daily 仍 `2·daily·uN`）；`events_in_group`/`group_entity` 已兼容。
## 时效性变更详情补旧状态（2026-11-19）

- _record_change 接收 old_status，reason 输出“旧 → 新”，避免只显示“— 现行”。
- 缺旧值时用 `Status.UNKNOWN.value`，不得写死“未知”字面量——`#32-B` 收敛守卫
  （`tests/unit/core/test_status_convergence.py`）会扫出裸状态字面量并红灯。

- 2026-11-19：
alidity_replacement.is_backward_replacement() 判定年份倒退的 superseded_by（如 GB 30871-2022→2014 的“代替旧号”被误当新标准），避免降级替代通知。

- 2026-11-19：A-45 dry-run——`notification.dry_run=true` 时 `send_event` 只写日志不投递。

- 2026-11-19：dry-run 仅显式 	rue 生效（测试替身 MagicMock 不触发）。

## 注释语言规范化（2026-11-19）

- G-012 [LANG] 改为按词判定后，本模块注释里的英文普通词改为中文、裸标识符加反引号；
  仅注释与 docstring 变更，AST 比对无代码变化（全仓 504 行，见 27 日志 #81）。

## 配置单键安全写 update() / update_many()（2026-11-20）

- `ConfigManager.save()` 写的是**整个内存快照**；因此“长任务开始处构造实例、结束处 save”的写法，
  会把这期间其他实例写入的键整文件覆盖掉。
- 新增 `update(key, value)` / `update_many({...})`：**先 `reload()` 读盘，再改键，再写盘**，
  把覆盖窗口从“整个任务时长”压到毫秒级。只用于少量键的收尾记账。
- 已改造的调用点：`docker/scheduler._check_validity_schedule`（`validity.first_execution` / `next_run`）、
  `core/_validity_pipeline._finalize_validity_round`（`checked_count` / `round_count` / `round_completed`）。
- 事故来源：`wechat_ip.last_fail_key` 被时效任务收尾时的整文件覆盖冲掉，导致同一 IP 的 Cookie 失败
  每个周期重复通知（2026-11-20 生产实证，每 5~6 小时一条且无“已更新”通知）。
- 约束：批量改多个键仍应构造新实例后 `save()`；不要把 `update()` 用在需要原子改多键的场景。

## 配置结构版本与审计（半套机制 B4，2026-12-09）

- `CONFIG_SCHEMA_VERSION = 1`：`ConfigManager._load()` 在补默认值/键迁移后调用
  `_ensure_config_version()`，写入 `meta.config_version` 与 `meta.last_migrated_at`；
  已是当前版本则不重置时间戳。`config_version` property 供健康检查/排障读取。
- `save(audit=True)`：写盘成功后写 `SETTINGS_WRITE`（`resource=core://config`）；
  Win 设置页 `save_all_configs()` 传 `audit=True`，热路径默认 False。Web API 仍由 API 层审计。
- `core/audit.write_audit()` 失败改为：累计 `get_audit_failure_count()` + `ERROR` 日志
  （含 action/user/次数），不再只有 warning；审计仍是旁路，不阻断业务。

## 密钥治理：来源优先级 / 加密落盘 / 掩码回显（2026-11-29，v0.231.0）

- **来源优先级**：`环境变量 > config.json（Fernet 密文） > 旧明文 config.json`。
  `config/secrets.py` 是唯一数据源：`ENV_NAMES` / `CHANNEL_ENV_FIELDS`（`PILOTSTD_<CHANNEL>_<FIELD>`，
  兼容旧名 `OCR_*` / `WECHAT_IP_ENCRYPT_SECRET`）、`is_secret_key`、`mask_secret`、`resolve_secret`、
  `secret_source`；`ConfigManager.get()` 先查环境变量覆盖层（只读，不写回）。
- **加密落盘**：`crypto.py` 的敏感判定改为委托 `secrets.is_secret_key`，补齐渠道
  `corpsecret/token/encoding_aes_key/secret/app_key` 与 `*_password` 等历史盲区；`save()` 仍只加密
  内存→磁盘边界，内存中始终明文。
- **迁移**：`ConfigManager._load()` 检测到明文 → `migrate.migrate_plaintext_secrets()`：
  原文件改名备份 → 加密写回 → 校验 → 备份也加密；失败回滚、无明文 no-op（幂等）。
- **掩码回显**：`GET /api/settings` 的 OCR/查询密钥统一 `***`；`GET /api/notification/config`
  按 `channel_spec.mask` 掩码（2026-11-29 起 webhook_url 也掩码，URL 保留 `scheme://host`）；
  通知渠道凭据读取支持环境变量覆盖（`CredentialHelper.get_*`，写入合并用纯 DB 值，防止 env 落库）。
- **写入与审计**：`docker/api/settings.py` 的 `PUT /api/settings` 密钥字段
  掩码/留空=不修改、`null`=清除、明文=加密落盘；admin-only，审计 action=`SETTINGS_SECRET_WRITE`
  只记键名（不记值）。通知渠道凭据仍走用户级接口 + 变更告警 + 审计。
- **回滚/备份**：迁移备份为 `config.json.pre-secrets.<ts>.bak`（加密）；`.fernet_key` 必须独立备份，
  丢失即无法解密。边界见 `08-known-boundaries.md`「密钥治理边界」；测试
  `tests/test_secrets_governance.py`（优先级/迁移幂等回滚/掩码/审计/日志脱敏）。

## 公告原文/附件归档配置（2026-11-20）

- 新增 `announcement.save_raw_files`（默认 true）/ `announcement.raw_dir`（默认空 ⇒ `{data_dir}/announcements`）；
  由 `pilotstd/announcement/_raw_archive.py` 消费，抓取详情后落 HTML 与附件，失败只告警。
- 动因：此前目录只建不写、`attachment_path` 恒为空；见 `27` #90。


## 空目录清理统一口径（2026-11-20）

- `core/file_utils.remove_dir_if_empty(dirpath)`：仅当目录空或只剩系统垃圾文件（Thumbs.db/desktop.ini/~$）时删除，返回是否删除；
  `remove_empty_dirs()` 改为自底向上逐层调用它（修掉“只清一层”）。
- `monitor/scheduler._cleanup_empty_dirs` 与 `docker/api/clean-empty` 都复用该 helper，含垃圾文件的目录不再漏清；见 `27` #88。

## 注释语言警告清零（V-17 收口，2026-11-21）

- config/defaults.py、
ile_utils.py 内三处注释里的裸英文词改为中文表述，check_g_012_comment_density 全仓 0 阻断 0 警告。

## 时效性 last_status 初始化（U-1，2026-11-21）

- `ValidityChecker.register_new_standard` 入库即写 `last_status=未知`；
- `update_status` 首次检查 INSERT 写 `last_status=本次状态`；未变化分支对历史 NULL 一次性回填。
- 动因：此前只在“状态变化”时写该列，导致 740/824 行恒空、界面“上一状态”永远为空。

## 通知投递回退与链接/级别渲染（D-2 阶段 1，2026-11-21）

- 策略解析：策略表无行 + `notification.rules.*` 为空 → 回退“已启用渠道”（不再直接返回空）。
- 链接：构建期 `_links.absolutize_message_link()` 用 `notification.web_base_url` 把 `/standards/xxx` 变绝对地址；
  未配置/回环则清空（宁可不给链接，也不给坏链）。
- 级别：`renderer_base.level_prefix()` 只在 warning/error 加前缀，基类 `render()` 与飞书/钉钉卡片统一使用。

## 通知正文（body）颗粒度契约（2026-11-29，v0.232.0）

**问题取证**：生产 v0.227 只读实测，近 7 天 `notification_log` 按事件统计 `body=''`：
`announce_fetch_summary` 16/16、`announcement_fetch_complete` 16/16、`scan_empty` 14/14、
`notification_delivery_failed` 3/3、`auto_backup` 2/2、`scan_complete` 2/2、`batch_download_complete` 2/4；
而 `archive_complete` 0/20（已显式设置 body）。根因：52 个构建器里只有 3 个填 `body`，
其余把细节放在 `blocks`，而「通知日志/导出/仅正文渠道」读的是 `NotificationMessage.body` ⇒ 只剩标题。

**概念口径（用户裁定，详见 `docs/reference/notification-user-guide.md` §五）**：
- **颗粒度＝正文信息量**（对象/计数/结果/失败明细/时间窗口），靠每条的 `body` 承载；
- **防打扰＝同质重复条数**（批级汇总、`notification.suppress_nochange`、投递失败窗口聚合），只决定"是否发/发几条"；
- 两者**分开配置、分开验证**；聚合后的那一条仍必须细节完整，不得用"共 N 条"吞掉明细。

**实现（统一 helper，而非改 30+ 个构建器）**：
- `renderer_base.py` 新增 `text_body(message)`（用私有 `_BodyRenderer` 从 blocks 渲染纯文本，
  不含标题/级别/链接；列表块正文只取前 4 条）、`truncate_body()`（**≤6 行 / ≤2000 字符**，
  超行追加 `notification.body.truncated` 提示行，空白行不计入预算）、`ensure_body()`（保留构建器显式 body，
  做**正文契约剥离**（见下条「正文不得重复标题/级别前缀」）与长度收敛；空则从 blocks 生成）。
- 构建出口 `manager._build_message()` 统一调用 `ensure_body()`（含兜底构建器分支）——**所有事件、所有
  发送/落库/本地信号路径**都经过这里，新增构建器自动获得正文兜底，不需要各自实现。
- 落库出口 `_manager_ops.NotificationOps.log()`：同样执行 `ensure_body()`（`body` 为空时再用
  `text_body()` 渲染回退），保证 `notification_log.body` **永不为空、且不以标题/级别前缀开头**。
- 聚合摘要 `aggregate_buffer._build_summary()` 多条路径改用条目 `body` 首行（原先渲染首行是标题，
  聚合后 body 只剩一排标题、counts 被吞）；完整 blocks 仍全量合并，失败明细不丢。

**契约/回归**：`tests/test_notification_body_granularity.py`（表驱动 14 个高价值事件：body 非空、
≥20 字符、≤6 行、含关键数字/失败样本；开启 `suppress_nochange` 后聚合消息 body 仍含 counts；
落库回退与 2000 字符上限）。**未改**渠道渲染、聚合窗口、策略表与任何阈值。

### 公告聚合摘要按口径分行（2026-11-30，v0.233.0）

**问题取证**：生产企微实证（公告检查 + 逐站汇总的日常桶聚合）旧正文：
`公告检查完成 / 日常汇总：2 条通知 / 成功 2 · 警告 0 · 失败 0 / • 来源：手动 / • 总计: 0`。
"2 条通知"是**聚合条数**、"总计 0"是**公告新增数**，两套口径混排且都无标签，用户读成"总量 0"。

**可见路径**：企微**应用消息默认 `text` 模式**由 `WechatChannel._format_app_text()` 拼「标题 + body」
（`_send_app_text`，真机默认路径），所以 `body` 改版直接决定用户看到的文案；企微 markdown/卡片模式
按 blocks 渲染（Z-21 全量保留语义不变，本次未动）。

**改动（只改模板与摘要排版，不改聚合策略/时间窗/频控）**：
- `_format_utils.format_daily_aggregated()`：删除头行 `日常汇总：N 条通知`（与投递行重复且是歧义源），
  第 1 行固定为 `通知投递：成功 X · 警告 Y · 失败 Z`（三数之和＝聚合条数）；
  公告族事件（`announcement_check_complete` / `announce_fetch_summary` / `announcement_fetch_complete` /
  `announcement_fetch_failed`）按 `_ANNOUNCE_PRIORITY` **折叠成一条**语义段（取条目正文首行，
  构建器已写成 `公告抓取：新增 N 条`）；其余条目仍按"非 info 优先"逐条列首行（≤3 条 + 等 N 条）。
  逐站/分类明细**不丢**：合并消息保留全部条目的 blocks（Z-21 语义不变）。正文 ≤6 行。
- 构建器：`_builders_system._build_announcement_check_complete_message` 把来源并入标题
  （`公告检查完成（来源：手动）`），正文改为 `公告抓取：新增 N 条` + `分类：国标 … · 涉及标准 …`；
  `_builders_task_results._build_announce_fetch_summary_message` 统计行由 `总计: N` 改为
  `公告抓取：新增 N 条`（KeyValueBlock 的 key/value 两段 i18n）。
- 三语 i18n：新增/改写 `notification.announce.announcement_check_complete.{title.with_source,body.fetch_new,
  body.breakdown}`、`notification.announce.announce_fetch_summary.body.{total,total_value}`、
  `notification.aggregated.daily.counts`；删除已无消费方的 daily 头行键（原本文案为「日常汇总：N 条通知」）。

**Web 通知日志列表**：`web/src/views/NotificationLogsView.vue` 新增「内容摘要」列——取 `body` 首个非空行
（≤40 字符，超出省略号），悬浮 `title` 展示全文（≤200 字符），空正文显示 `—`；详情弹窗不变
（仍展示完整 body）。摘要/全文换算在 `useNotificationLogs.ts` 的 `bodySummary/bodyFullText`
（按 Unicode 字符截断，避免中文/emoji 被劈开）。列宽与标题列共用同一条截断规则（不新增布局字面量）。

**契约/回归**：`tests/test_notification_granularity.py`（日常桶语义段折叠、无"总计"行）与
`tests/test_notification_body_granularity.py`（公告聚合端到端：标题带来源、正文含「通知投递」「公告抓取」
两语义段、≤6 行、blocks 明细不丢）；前端 `NotificationLogsView.test.ts`（摘要截断/悬浮全文/空 body/三语）。

### 正文（body）不得重复标题 / 级别前缀（2026-11-30，v0.240.0）

**问题取证**（近 30 天生产 `notification_log`，`body` 首行以 `title` 开头的条数）：
`batch_summary` 1238、`security_alert` 253、`daily` 39、`task_result` 24、`anomaly_alert` 14、
`favorite_created` 2、`scan_empty` 2。实例：`batch_query_summary` 的
`body == "⚠️ 警告\n标准查询完成\n\n查询完成，共 367 条结果"`（级别前缀行 + 标题都进了 body）。

**根因**：0.237.0 只修了「聚合单条摘要用 `render()` 含标题」与「企微 app 文本去重」两个**产生点**；
但 **body 契约本身**仍允许标题/级别前缀进入正文 ⇒ 日志「内容摘要」列重复、markdown 渠道标题重复、
历史脏数据在补发/重试时继续外发。

**修法（唯一出口 `ensure_body`，不改渠道发送语义）**：
- `renderer_base.plain_heading()`：标题等价形式归一化（`#`/`##` heading、`**粗体**`、`*斜体*`），
  与 `MarkdownRenderer`/Telegram 的标题渲染形态一致；`channels/wechat.py` 的 app 文本去重改为复用它
  （消除两套「这行是不是标题」判定）。
- `renderer_base.strip_duplicate_lead(body, title, prefix)`：剥掉正文**首部**与 `title` 相同的行
  （可连续多行）、与 `level_prefix(level)` 相同的行；级别前缀行在正文中**一律删除**（级别由渲染层在
  标题后只补一次）。**只剥整行相同内容**，不做子串匹配——标题是正文前缀（标题「扫描完成」、正文首行
  「扫描完成，共 3 个文件」）时必须保留，否则会吞业务正文。
- `ensure_body()`：剥离后为空时用三语 i18n `notification.body.title_only_fallback`
  （「详情见通知记录」/「詳情見通知記錄」/「See the notification log for details」）兜底，
  **绝不为空、绝不回退成标题**；仅记录 `logger.debug`（`# i18n-allow`），不影响发送。
- **三处出口统一执行**：构建出口 `manager._build_message()`、**发送出口 `_dispatcher.send_now()`**
  （覆盖聚合摘要、静默补发、渠道重试等绕过构建出口的消息）、落库出口 `NotificationOps.log()`；
  安全告警直连路径 `security_notifier._build_security_message()`（不经主链）与回调重试
  `callback_service`（从历史日志行重建消息）也各自过闸。

**Web 日志/导出**：`notification_log.body` 新数据不再重复标题，「内容摘要」列自然受益（前端零改动）。
**历史脏数据不回填**（近 30 天已入库的重复标题仍在日志里，只保证新写入与重试发送干净）。

**契约/回归**：`tests/test_notification_body_contract.py`（表驱动全部 47 个构建器 + 已知命中 7 类事件
精确断言 + 标题等价形式/幂等/过度剥离边界 + 落库与发送出口；`NotificationOps.log` 写入 body 也满足契约）；
`tests/test_aggregate_buffer.py`、`tests/unit/core/notification/test_message_builders_snapshot.py`
的 0.237.0 遗留旧断言同步（原断言"摘要含标题 / pending→warning"，属被修复的缺陷行为）。

## 零渠道事件可见性（D-2 缺口①补强，2026-11-21）

- `_dispatcher.send_event` 在目标渠道为空时不再只打日志：写一行 `channel='none'`、`status='skipped'`
  的记录（`notification.record_unconfigured_events` 可关闭），Web 端把 `none` 显示为“未配置渠道”。
- 目的：新装用户零渠道时，“丢了哪些事件”在站内可查；首次登录引导配置渠道另见 G-45。
## 零渠道可见性：配置与兼容（2026-11-21）

- 开关 `notification.record_unconfigured_events`（默认 true）：false 时恢复“只打日志、不落库”的旧行为。
- 兼容：测试替身没有 `_cfg` 属性时按“记录”处理，避免替身差异造成行为分叉（`test_notification_visibility` 已锁定语义边界）。
- `status='skipped'` 的两个来源：① 全局关闭投递但记录（真实渠道）；② 零渠道用户事件（`channel='none'`）。

## 本地收尾四项（2026-11-21）

- 能力声明：`interaction.ChannelCapabilities` 增 `supports_image/supports_mention/supports_buttons`，
  `channel_capabilities()` 为单一来源矩阵（企微 mention、飞书/TG buttons、钉钉全 False、四家无图）。
- 菜单工厂：`menu.service.MENU_CLIENT_FACTORIES` 注册表替代 if/elif，未知渠道仍返回钉钉 unsupported。
- pending 判定：`pending_service.resolve_reason/mark_missing_files` 识别“有路径但文件不存在 → file_missing”。

- 配置键 `pending.mark_missing_enabled`（默认 true）与 `pending.mark_missing_cron`（默认 `30 3 * * *`）
  控制 A-46 的 pending 缺失标记定时任务；挂载保护判据复用 `file_index._is_mass_delete_anomaly`。

### 通知菜单客户端：配置值去空白（2026-11-22；2026-11-29 扩到读取/保存/使用三处）

`pilotstd/core/notification/menu/clients.py` 的 `WecomMenuClient` / `FeishuMenuClient` 在构造时对配置值统一
`str(...).strip()`（企业微信 `corpid/corpsecret/agentid`；飞书 `app_id/app_secret/chat_id`）。
原因：生产实测 `agentid=" 1000002"`（前导空格）会被拼进 OAuth/菜单 URL，触发“URL 含非法字符”并让菜单同步 500。

**2026-11-29 统一口径（A-27 第二期）**：只靠客户端构造兜底不够（其它构造路径/通知发送链路同样会中招），
改为**三处归一**：读取（`_credentials.get_channel/get_all`、`menu.service._config_channel`）、
保存（`_credentials.set_channel`，落库即干净）、使用（`WecomMenuClient` / `WechatChannel` 构造）。
归一函数 `_credentials.normalize_credential_values()` 对字符串 `.strip()`、非字符串转 `str`（**数字字符串保持数字**，不转 int）。
**DB 存量脏值读取时即被归一**，无需立刻改库；运维仍建议清理配置本身（见 `08-known-boundaries.md` §29）。

## 迁移锁获取：不得在清理失败时 continue（2026-11-23，NEW-02）

`Database._acquire_migration_lock` 在 `except FileExistsError` 分支里会尝试清理陈旧锁，
原实现在清理失败时执行 `except OSError: continue`。

**问题**：`continue` 会**跳过后面的超时判断**直接回到 `while True`。
一旦锁文件持续不可读（权限不足、被其他进程占用、路径异常），
就变成**死循环、永不返回 `False`** —— 调用方永远拿不到「拿不到锁」的结论，
表现为迁移流程挂死且无任何日志。

**修法**：清理失败只 `logger.warning` 记录，然后**落到超时判断**，
让调用方在 `timeout` 后拿到明确的 `False`。

**守护**：`tests/test_db_migration_lock_loop.py`（3 例）——
锁不可读时在超时内返回 `False`（断言耗时上界，防回归成死循环）/ 正常获取 /
陈旧锁清理后获取。

> 同类模式提醒：`except: continue` 比 `except: pass` 更隐蔽（看起来像正常循环控制流），
> 2026-11-23 起 G-050 门禁已能识别它（见 `scripts/check_g_050_silent_errors.py`）。

## file_index 启动校验：按父目录 scandir 替代逐条 stat（2026-11-23，NEW-05）

`FileIndexRepository.validate_paths` 原逐条 `os.path.exists()`，万级索引 = 万次 stat；
Windows + 网络挂载下每次可达毫秒级，启动校验明显变慢。

**修法**：新增模块级 `_find_missing_rows()`，按**父目录分组**，每目录只 `os.scandir`
一次拿到真实文件名集合，组内判断退化为集合查找。目录不存在/不可读时该组全判失效
（与 `exists=False` 语义一致）。

**兼容**：检测到 `os.path.exists` 被测试替身替换时走逐条路径，保证既有
`@patch("os.path.exists")` 测试语义不变。

**守护**：`tests/test_file_index_validate_scandir.py`（6 例）。

## pending_service 写入：批量查重替代逐条 SELECT（2026-11-23，NEW-04）

`PendingService.record_pending` 原对每条 item 先 `SELECT id ... WHERE standard_number=?`
再决定 INSERT，批量 500 条 = 500 次 SELECT。

**修法**：新增 `_existing_pending_numbers()`，分批
`SELECT standard_number ... WHERE status='pending' AND standard_number IN (...)`
一次拿已存在集合；按 500 一批（SQLite 变量上限 999）。

**兼容**：db 无 `fetchall` 时回退逐条 `fetchone`，不破坏既有测试替身。

**守护**：`tests/test_pending_record_no_n_plus_one.py`（4 例）。

## DB 线程连接回收（2026-11-23，NEW-41）

`Database._all_conns` 累积所有线程的连接；`threading.local` 的连接在线程结束后
**不会自动关闭**，线程 churn 场景（`_batch_dispatcher` / worker 线程）会持续累积。

**修法**：给「当前线程的 `threading.local` 对象」挂 `weakref.finalize` ——
线程退出后 `_local` 条目被回收，回调关闭该线程的连接并从 `_all_conns` 移除。
`_all_conns` 的增删加锁；`close_all()` 改为快照遍历（避免与 finalize 并发）。

**关键实测约束**：`sqlite3.Connection` **不支持弱引用**
（`TypeError: cannot create weak reference to 'sqlite3.Connection' object`），
故锚点必须是 `threading.local` 而不是 conn 本身。

**守护**：`tests/test_db_conn_reclaim.py`（6 例，含该约束的固化断言）。

## 通知日志/队列的批量写（2026-11-24，NEW-21 / NEW-22）

**NEW-21（`_suppression_queue.expire`）**：原实现先 `SELECT id` 再逐条
`UPDATE ... WHERE id=?`（N+1 次往返）。改为**一条 UPDATE**（同样的 WHERE 条件），
用 `rowcount` 取影响行数 —— 往返从 N+1 降到 1。

**NEW-22（`_manager_ops.mark_logs_read`）**：原实现逐条 `UPDATE ... WHERE id = ?`。
改为一条 `WHERE id IN (...)`。作用域过滤**复用** `_log_scope.user_clause`，
与 `mark_one` 完全同口径（admin + include_system 时纳入系统通知，否则只更新本人）。

**注意**：`mark_logs_read` 的返回契约分两种 —— 无 `user_id` 时返回「请求条数」
（保持既有调用方契约），有 `user_id` 时返回真实受影响行数。

**守护**：`tests/test_notification_unread_isolation.py`（9 例）、
`tests/test_notification_stage1a_identity.py`、`test_notification_stage1b_fields.py`。

## file_index 查询：get_all 支持可选分页（2026-11-24，NEW-26）

`FileIndexQuery.get_all()` 原无 `LIMIT`，万级索引会整表载入内存
（每行还有 dict 包装开销）。

**修法**：新增**可选**分页参数 `limit` / `offset`：
- `limit=None`（默认）**保持原行为**，兼容既有调用方，零风险；
- 传 `limit` 时只取一页（`LIMIT ? OFFSET ?`），供列表展示 / 分批处理使用。

需要遍历全表的调用方应改成分页循环（`offset` 递增），而不是一次取完。

## 注释中的代码标识符用反引号包裹（2026-11-24，NEW-46）

G-012 的 `[LANG]` 检查要求注释全部用中文，但会**先剔除反引号内内容**再判定。
历史上有 20 条违规长期挂着（不阻断 ⇒ 永远不会被清理）。

违规词都是普通英文小写词，但实际身份是代码标识符：

| 词 | 实际身份 | 规范写法 |
|---|---|---|
| `px`（从 `20px` 切出） | CSS 数值单位 | `` `20px` `` |
| `polish` / `ensurePolished` / `sizeHint` | Qt 方法名 | `` `polish` `` |
| `text-transform` / `box-shadow` | CSS 属性名 | `` `text-transform` `` |

**规范**：注释里引用代码标识符时用反引号包裹 —— 这是 Markdown 的标准写法，
读者一眼看出是代码而非普通英文词，同时被 G-012 正确识别为标识符豁免。

本文件涉及的 `notification/_manager_ops.py` 与 `_suppression_queue.py` 已按此规范清理。

## ASME 字母系列编号拆号修复（2026-11-24，P1-7.1）

`parse_std_number` 的 variant 分支复用共享 token 正则 `STD_CODE_TOKEN_PATTERN`，该正则代号段允许
**尾随数字**，导致 ASME 字母系列被截断：

| 输入 | 修复前 | 修复后 |
|---|---|---|
| `ASME B16.5-2020` | `code=ASMEB1 / number=6 / part=5` | `code=ASME / number=16 / part=5 / year=2020` |
| `ASME B16.5` / `ASME B31.3` / `ASME Y14.5` | `None`（识别不出） | 均可解析（`year` 缺省为 `0`） |

**修法**：解析链在 variant 分支**之前**新增 `_try_parse_letter_series`（配套 `_LETTER_SERIES_RE`），
精确匹配 `<代号> <B|C|Y><序号>[.部分][-年份]`，返回 `num_prefix` = 分类字母。
**未改** `STD_CODE_TOKEN_PATTERN`（公告提取共用，保持跨层不变量）。

**后果修复**：`match_result` 对「站点返回与本地完全同号」不再判 `mismatch`
（修复前 `ASME B16.5-2020` 自己和自己比不过）。

**回归**：`tests/test_std_utils_asme.py`（22 例）；缺口依据见
`docs/plans/2026-11-24-p1-api-asme-gap.md` §2.2 / §3.2-B1 / §4-G1。
**残留**：BPVC 卷/册/篇、`API STD/RP` 类型词、前端 `standardParser.ts` 未在本次范围（P1/P2 批次）。

## 状态统计口径：作废计入废止族（2026-11-24，P1-5）

生产 88 条「未知」中 58 条实为 `Status.VOIDED`（作废）。`ABOLISHED_STATUSES` 本就含「作废」，
但聚合与筛选只认「废止 + 被代替」，造成**系统内部口径自相矛盾**（状态页「未知」与筛选结果冲突）。

- `get_status_stats()`（`_file_index_query.py`，首页卡片数据源）：`expired` 补 `Status.VOIDED`。
- `standard_service.get_stats()` / `_map_filter_status()`：同步补「作废」（详见 manager 文档）。

口径：**废止族 = 废止 + 被代替 + 作废**；`unknown` 为三分类补集。
回归：`tests/unit/core/test_file_index_query_snapshot.py::test_voided_counted_in_expired`。

## 状态口径：`未生效` 读取侧别名 + API 过滤契约单一事实源（2026-11-25，批次 11）

P1-5 复核（`docs/plans/2026-11-25-p1-unknown-refresh.md` §5.1/§5.3）暴露两个口径漏洞，
本批在 `pilotstd/core/status.py` 收口：

1. **`未生效` 历史兼容别名**：生产 10 条 `file_index.status='未生效'` 的公告口径 **10/10 = 即将实施**
   （不同数据源对同一语义的两种写法，不是两个状态）。`_STATUS_ALIASES` 增加 `未生效 → 即将实施`，
   因此 `status_key('未生效')='upcoming'`、`resolve_status_filter('未生效')='即将实施'`，
   `/api/standards/status?status=未生效` 与 `?status=upcoming` **结果集完全一致**（20 条）。
   **该别名是历史兼容别名（C3 存量清洗后自然收敛）**：批次 12 清洗后两个入参仍返回同一集合。
2. **API 过滤契约单一事实源**：新增 `API_FILTER_ACCEPTED_VALUES`（英文契约键 ∪ 9 个中文数据值 ∪
   历史别名），`API_VALID_STATUSES` 由其派生（此前手写 3 个展示桶、与端点实收 9 值不一致；
   `docker/api/standards.py` 的死常量 `_VALID_STATUSES` 已删除）。端点对**非空且无法识别**的
   `status` 显式返回 **400**（此前静默忽略过滤 → `?status=未生效` 返回全表 776，P0）。
   空值 / 纯空白仍表示「不筛选」。
3. **写入端归一**：`normalize_status_for_write()` 把 `未生效 → 即将实施`、`已废止 → 废止`
   （落库拼写保持 DB 既有数据值），由 `manager/organize/organizer.py` 的 `file_index.upsert` 调用。

**契约测试**：`tests/unit/core/test_status_contract.py`（枚举 × 端点接受性、非法值 400、
`未生效`/`即将实施`/`upcoming` 同集合）；**集成实测**：
`tests/test_standards_status_caliber.py`（生产分布夹具 776 条：`?status=未生效` → 20 条、
每条 `status=即将实施`、`status_key=upcoming`；`withdrawn`=174、`voided`=58、`unknown`=30）。

## 通知渲染：企微模板卡片字段补齐 + auto_backup 跨渠道不对称（2026-11-24，P1-6）

摸底结论：44 个事件里，**企微应用形态（模板卡片）** 比 TG 少核心字段，影响 34/44 事件；
另有反向缺陷导致 TG 整条丢失。均已按最小 diff 修复。

| 缺陷 | 根因 | 修法 |
|---|---|---|
| **TG `auto_backup` 整条丢失** | `docker/scheduler.py` 传 float `size_mb` → `_builders_system.py` 原样进 `KeyValueBlock.value` → `renderer_telegram.py` 的 `re.sub` 抛 `TypeError`（生产实证 `notification_log` id=2034） | 构建器出口统一 `str(value)`（`path` 一并转换），一处覆盖四渠道 |
| 企微卡片看不出级别 | `main_title.desc` 恒为空 | 补 `level_prefix(message.level)`（info 为空串，不留噪声）；**只在此处补一次**，避免降级文本二次前缀 |
| 企微卡片点不开对象 | 未消费 `message.link` | `message.link` 作为 `jump_list` **首项**（`title` 取 `notification.renderer.detail`），`card_action` 自动指向它；既有 `view_detail` 动作保留为后续项 |
| 企微卡片列表丢计数/全量链接 | `_render_list` 未渲染 `total`/`detail_url` | 补「共 N 条」+「查看完整列表：URL」文本行（卡片 `desc` 为纯文本，**刻意不抄** Markdown 的 `[文案](url)` 以免出现裸方括号） |

**跨渠道不对称风险点（已登记）**：非 `str` 值进入 `Block.value` 时，TG 渲染器会崩、企微正常
（因为企微卡片不渲染该块）。构建器层统一 `str()` 是当前的防线；后续新增渲染器需注意同一约束。

**回归锚点**：`tests/test_notification_renderer.py::TestAutoBackupTelegramRender`、
`tests/test_notification_wechat_card.py` 第 3 节（级别前缀「恰好一次」/降级不重复/link→jump_list/与 web 动作共存/列表计数）。
**缺口依据**：`docs/plans/2026-11-24-p1-notification-parity.md` §4、§5.1。

## P1 批次 B：企微降级分段 / markdown 补标题 / 安全告警应用形态 / BPVC 与 API 类型词（2026-11-24）

依据 `docs/plans/2026-11-24-p1-notification-parity.md` 与 `2026-11-24-p1-api-asme-gap.md`。

### 渠道与渲染
| 项 | 修复前 | 修复后 |
|---|---|---|
| 企微应用形态「卡片拒收→文本降级」 | `text[:2000]` **字符**截断（2000 汉字≈6000 字节 > 企微 2048 字节上限）→ 丢尾部/再被拒 | 改用 `split_for_channel(text, "wecom")`（字节口径、段间「续 N/M」）**逐段发送**；任一段失败即整体失败 |
| `MarkdownRenderer` 无 blocks 消息 | body-only（如 `task_progress`）丢标题 | 补 `## <标题>`，与 Telegram 同口径；**仅 markdown 渲染器**（企微/钉钉 Webhook + 企微应用降级文本），基类与 `DesktopRenderer` 仍逐字 |
| `security_notifier._channel_instance` | 只认 `webhook_url` → 生产企微应用形态被静默跳过 | **应用形态优先**（corpid+agentid+corpsecret → `WechatChannel` 6 参构造），Webhook 兜底 |

### 编号解析（新增 2 个子模块，故子模块数 140 → 142）
- **BPVC 卷/册/篇**：新增 `pilotstd/core/std_utils_bpvc.py`（`_try_parse_bpvc`），支持
  `BPVC.VIII.1-2021` / `BPVC.IX-2021` / `BPVC.II.D` / `BPVC.II.D.M-2021` / `Section VIII Div.1` / `Section II Part D`；
  口径：卷号→`number`（罗马→阿伯）、Div→`part`、册/篇字母→`num_suffix`、年份缺省 `0`。插在解析链最前。
- **API 类型词**：新增 `pilotstd/core/std_utils_api.py`（`_try_parse_api_typed`），
  `API <类型词> <序号>[字母后缀][.分册][-年份]` 的类型词（`API_TYPES` + Q 系列）回填 `num_prefix`；
  variant 分支补 token 拆分兜底。
- **扫描侧**：`scan/parser/_constants.py` 的 `_ASME_BPVC_RE` 扩 `Section/Div(ision)/Part/册篇字母`
  （捕获组口径 1=卷 / 2=分册 / 3=册篇字母 / 4=年份，加 `(?!\d)` 防分册号吃年份）；
  `_exact_matcher.py` 同步取值并写 `num_suffix`。
- **已知边界**：册/篇字母复用 `num_suffix` 属语义约定变更，`get_full_number()`/`make_standard_filename()`
  的罗马分支不补点号（显示 `ASME IID-2021` 而非 `II.D`），需改 `models.py`/`file_utils.py`（未在本批范围）；
  扫描侧 BPVC **无年份**写法仍被 `validate_result` 拒绝。

**回归锚点**：`tests/test_std_utils_asme.py`、`tests/unit/scan/parser/test_bpvc_section_snapshot.py`、
`tests/unit/core/notification/test_message_builders_snapshot.py::TestObjectInMessage`、
`tests/test_notification_wechat_card.py`、`tests/test_notification_security_channel_form.py`。

### 查询输入容错与四分类通知（0.240.0，fix/query-input-classification）

- **输入解析**：新增 `pilotstd/core/query_input.py`——`parse_query_input(text) -> QueryInput`
  （`parsed/normalized/kind/original/reason`）+ `split_query_inputs()` 多行切分。
  形态闭集 `number / mixed_with_name / name_only / unrecognized`；名称+编号混输
  （生产真机 `TSG 气瓶安全技术规程 23-2021`）、全角破折号/空格/数字（NFKC）、噪声前缀、
  `TSG Z 8001-2021` 子类型前缀都在此归一。`std_utils.parse_std_number` 在同批增加
  「NFKC → 去中文 → 内嵌正则」三级兜底（仍走原严格解析链，语法定义只一份），
  公告/对账等既有调用方自动受益；无年份「代号+数字」沿用旧 `_try_parse_fallback` 口径。
- **结果四分类**：`pilotstd/query/models.py` 的 `QueryResult.result_kind`
  （`matched/not_found/unrecognized/site_failed`，空值按 `resolved_kind()` 推断）+ `input_kind`/`raw_input`；
  `BatchQueryStats` 扩 `unrecognized`/`failed`（`errors` 保留为 `failed` 同口径别名），
  `from_results` 单一来源，`total = found + not_found + unrecognized + failed`。
- **通知语义**：`_query_notify.py` 产出通知计划——只有 `site_failed` 逐条发 `query_failed`(error)；
  `not_found` 进 `batch_query_summary` 明细；`unrecognized` 汇总为一条引导
  （全未识别走 `query_empty` 引导形态，标题「标准号未识别」+ 原输入前 5 条）。
  级别：全成功 info / 有未收录·未识别 warning / 有站点失败 error。
  事件规格：`batch_query_summary` levels 增 `error`、payload_keys 增四分类与明细键；
  `query_empty` payload_keys 增引导形态键（与 `tests/test_notification_e2e.py::TRIGGER_KEYS` 同批）。
- **回归锚点**：`tests/unit/core/test_query_input_parse.py`、
  `tests/unit/manager/test_query_result_classification.py`、
  `tests/unit/core/notification/test_query_notification_classification.py`、
  `tests/unit/manager/facade/test_query_finalize_notifications.py`、
  `tests/integration/test_query_input_e2e.py`。


## 归档对账：目录树只走一遍（2026-11-25，方向 C 深度扫描）

`pilotstd/core/archive_reconcile.py` 的启动期对账原实现在「每条丢失记录」里
`expire_dir.rglob(name)` —— 丢失 N 条就要扫 N 遍「过期作废」目录树，O(N × 文件数)。
**修法**：一次遍历建 `文件名 → 路径列表` 索引，丢失项查找变字典命中；同一份文件列表
随后复用于孤儿清理（全函数只走一遍目录树）。

**回归**：`tests/unit/core/test_n_plus_one_batching.py::TestReconcileSingleWalk`
（含 `Path.rglob` 调用次数断言 = 1）。

## ASME/API 编号规则与表示层修复（2026-11-25，批次10 / P1-7.1）

已查阅：`docs/plans/2026-11-25-p1-api-refresh.md` §2 逐条矩阵 / §3.1 F1·F3·F6 / §3.2 R2；
`docs/plans/2026-11-24-p1-api-asme-gap.md` §4 G3·G6·G7。

- **ASME 系列词不再污染代号**：新增 `std_utils_asme.py`（`_try_parse_asme_series`，吸收原
  `_try_parse_letter_series`），解析链位于 `_try_parse_bpvc` 之后、`_try_parse_api_typed` 之前：
  分类字母系列 `ASME B16.5`/`Y14.5`/`C1`（`B`/`Y`/`C`→`num_prefix`）、系列词 `ASME PTC 4-2013`
  与 `ASME CSD-1-2024`（`PTC`/`CSD`→`num_prefix`，修复前代号被吞成 `ASMEPTC`/`ASMECSD`）、
  三级编号 `ASME A112.18.1/CSA B125.1`（联合段只取主标准，第三级 `.1`→`num_suffix`）。
- **API 后缀/联合标准**：`std_utils_api.py` 重写 `_try_parse_api_typed`：类型词 + 序号 +
  多段字母后缀（`6D`/`5CT`/`2A-WSD`/`938-C`）+ 分册（`579-1`/`MPMS 11.1`）+ 联合标准
  （`API 579-1/ASME FFS-1` 取 `/` 前主标准）+ 版次（`11th` → `year=0`）。
- **表示层唯一实现**：新增 `std_number_format.py`（`format_standard_number`），
  `build_standard_number` 与 `models.ParsedStdInfo.get_full_number` 共用：
  修复双前缀 `ASME BB16.5-2020`、双后缀 `API SPEC 6DD-2021`、BPVC 丢卷册
  （`ASME BPVC.VIII.1-2025`）、类型词与序号粘连（`API STD 610`）；
  `build_standard_number` 增加 `num_suffix` 参数；`CANONICAL_KEY_RE` 放开字母前缀/类型词/BPVC 键，
  `validity_checker.register_new_standard` 不再把合法 ASME/BY 系列与 BPVC 键判畸形。
- **下载文件名**：`make_standard_filename` 委托表示层（`num_prefix`/`num_suffix` 生效），
  `download/engine.py` 经新增 `download/filename_parts.py` 提取字段后传入。

**回归锚点**：`tests/unit/core/test_std_utils_api_asme_series.py`、
`tests/unit/core/test_std_number_format.py`、`tests/test_std_utils_asme.py`、
`tests/test_p211_root_cause.py`。

## 通知 P0 收口：TG 链接转义 / 企微卡片契约 / 降级类型 / 聚合与模板口径（2026-11-25，批次 9）

依据 `docs/plans/2026-11-25-p1-notify-refresh.md` §4（D1~D9）。本批为**渠道级**收口：
模板字段层已在上批闭合，但「实际发出的报文」仍可能整条丢失或被平台拒收。

### 根因 → 修法

| 缺陷 | 根因（文件:行） | 修法 |
|---|---|---|
| **D2 TG 带 link 的 7 事件整条丢失** | `renderer_base.py` 的 `BlockRenderer.render()` 在**逐块转义之后**拼接 `detail_link_line()`（裸 URL），Telegram 未覆盖该追加段 ⇒ `.`/`-`/`_` 等 MarkdownV2 保留字符未转义，`parse_mode=MarkdownV2` 下 Telegram 返回 400 `can't parse entities` | 基座新增可覆盖钩子 `_render_level_line()` / `_render_detail_line()`；`renderer_telegram.py` 覆盖为官方**内联链接** `[详情](URL)`（官方规则：链接目标只需转义 `)` 与 `\`），且前缀行也走渠道转义。其它渠道默认钩子输出与改动前逐字一致 |
| **D1 企微 `template_card` 不满足官方契约**（44/44 缺 `card_image`、条目 `title` 恒空、列表可超 4、无 base 时无 `card_action`） | `renderer_wecom_card.py` 只产出"已被第三方语料实证"的字段，官方正文未取证项被省略 | **保留 `news_notice`**（官方：`card_image`/`image_text_area` 必填其一、`card_action` 必填、`vertical_content_list` ≤4 且条目 `title` 必填、`jump_list` ≤3；见 `https://developer.work.weixin.qq.com/document/path/101032` 与 `.../101839`）。修法：无图时输出**站内静态透明占位图** `{站点根}/notification-card.png`（新增 `web/public/notification-card.png`，1×1 透明 PNG）；条目按「行内自然分隔符（`：`/` | `）→ 标题 + 正文」拆分且 `title` 必填；超 4 条**截断为前 3 条 + 计数尾行**（`notification.wecom.card.more`）；`jump_list` 截到 3；有跳转 URL 时 `card_action` 必产出 |
| **D1 无 base 时的取舍** | 未配置 `notification.web_base_url` 时没有合法动作 URL（`jump_list` 为空） | 按项目既有原则「宁可不给链接，也不给坏链」**不产出非法卡**：渠道层改发**应用 markdown 消息**（见 D3）。卡型三选一结论：`text_notice` 同样要求 `card_action` 且没有 `vertical_content_list` 多行结构 ⇒ 不改卡型 |
| **D3 降级消息类型选错** | `channels/wechat.py::_send_app_text` 用 `msgtype=text` 发 `MarkdownRenderer` 输出（用户看到字面 `##`/`**`/`[x](url)`） | 降级首选拔高为 `msgtype=markdown`（应用消息支持、≤2048 字节、与 Webhook 同渲染器/同分段）：新增 `_send_app_markdown()`；`text` 降为**最后兜底**（卡与 markdown 都失败时） |
| **D4 卡片 desc 含字面 markdown** | `renderer_wecom_card.py::_render_list` 输出 `**标题**` 与 `- ` 前缀，而卡片 `desc` 是纯文本 | `_render_list` 改纯文本标题 + `•` 项目符号；条目构建再统一 `_plain_text()` 兜底去 `**`/`__`/列表前缀/裸链接语法 |
| **D5 body-only 140 字符硬截断** | `render_wecom_card` 旧路径 `str(body)[:140]` | 按行/按句末标点切块（`_split_long_line`，单块 ≤112 字），逐块进 `vertical_content_list`，超 4 条由计数尾行提示，**不丢尾部信息** |
| **D6 卡片 desc 宽 140>112** | `textwrap.wrap(width=140)` | `desc` 上限收敛到官方建议 **112** 字（`_CARD_DESC_WIDTH`） |
| **D7-1 聚合后 `event_type` 被改成类别名** | `aggregate_buffer.py::_send_merged` 把分组键还原的类别名写进 `merged.event_type`（日常桶落库 `daily`） | 改取**首条真实事件名** `first_msg.event_type or event_type`；类别名仍由 `notify_event` 承载 |
| **D7-2 聚合摘要首行退化为级别前缀** | `_build_summary` 取 `render(msg).split("\n")[0]`，warning/error 首行是 `⚠️ 警告` | 新增 `_first_content_line()`：跳过与外层一致的 `level_prefix` 行后取首个非空行 |
| **D7-3 日志接口 `level` 恒 info** | `docker/api/notification_logs.py::_business_level(event_type)` 拿真实事件名与 `security_alert`/`task_failure` 两个**类别名**比较 | 三级口径：① 事件声明里**级别唯一**的事件直接用真实级别；② 类别名映射（优先 `notify_event`，`anomaly_alert` 归 warning）；③ 其余 info。列表与分布端点共用同一函数 |
| **D8 `normalize_failed`「2 条失败」但明细 1 条** | producer 的 `total` 是批次总数，`failed_items` 只带当前处理的那条 | 正文条数在有明细时取明细条数（无明细保留旧口径），与明细块「共 N 条」一致 |
| **D9 `open_logs` 死路径 + `notification_log.failed_items` 恒空** | `_links.attach_web_actions()` 依赖 `message.failed_items`，但全库无构建器设置该字段 | **修复而非删除**：新增 `_links.with_failed_items()`，在构建出口 `manager._build_message()` 统一把 payload 的 `failed_items` 搬到消息字段；聚合时按条目合并（`_send_merged` 的 `failed_items` 并集）。副作用（正面）：`open_logs` 与 `GET /api/notification/logs/{log_id}/failed-items` 恢复可达 |

### 验证（2026-11-25，本工作树真实构建器 + 真实渲染器实跑）

- **44 事件 × 2 场景（`web_base_url` 配/不配）= 88 条渲染记录**：渲染异常 **0**、i18n 键泄漏 **0**；
  7 个带 link 事件的 TG 输出全部通过独立 MarkdownV2 校验（URL 里 `.`/`-`/`_` 不再触发 400）；
- **卡片契约 44/44**（base 已配置场景）：`card_image.url`/`card_action.url` 齐、`jump_list` ≤3、
  `vertical_content_list` ≤4、条目 `title` 全非空、`desc` ≤112、无字面 `**`/`- `；
- **渠道出站矩阵 88/88**：base 已配置 ⇒ 44/44 `msgtype=template_card`；base 未配置 ⇒
  44/44 应用 `msgtype=markdown`（不再发必被 40058 拒收的卡，也不再发 markdown 源码 `text`）；
- 单测：`tests/test_notification_tg_markdownv2_link.py`、`tests/test_notification_wecom_card_contract.py`、
  `tests/test_notification_aggregate_contract.py`，以及既有 `tests/test_notification_wechat_card.py`、
  `tests/test_notification_security_channel_form.py`（直连安全告警无动作时按 D1 改发 markdown）。

### 已知边界（本批不闭合）

- **多级别事件的真实级别**：2026-12-01 v79（N-01）起 `notification_log.level` 列已落库
  （写入端取 `msg.level`），列表/分布接口优先读列；**v79 之前的历史行**是迁移时按
  "事件声明唯一级别 / 类别名"回填的**保守值**（多级别事件一律 `info`），
  **不可用于统计断言**（详见 `docs/onboarding/27-implementation-log.md` 本批记录）。
- **历史 vs 新数据可统计口径（C-01，0.245.0）**：字段级可信度与分界版本——
  `level`（v79 起真值 / 历史保守回填）、`body`（v0.232 起非空、v0.240 起不含标题/级别前缀）、
  `event_type`（v0.237 起聚合行取真实事件，历史是类别名）、`failed_items.error_type`
  （v0.243 起分类，历史恒 `unknown`）、`error_msg`（v0.242 起脱敏，历史可能含凭据明文）。
  历史数据**不回填**（不可逆/无法还原），只提供口径声明 + 只读筛选（`GET /api/notification/logs?level=`）；
  完整矩阵与只读 SQL 示例见 `docs/ops/2026-12-01-production-notification-30d-evidence.md` §11。
- **错误文本脱敏**：v79 同批（N-05）在落库/日志出口统一掩码渠道凭据（bot token /
  webhook key / corpsecret / access_token / Authorization），只保留协议/主机/错误码；
  边界与不覆盖项见 `docs/onboarding/08-known-boundaries.md`。
- 企微对卡片的**实际 errcode** 仍只能靠维护窗口真机验证（本批为官方契约 + 错误码口径推断）；
  未配置 `web_base_url` 的部署将一直走应用 markdown（卡片视觉不出现，但信息量不丢）。
- `web/public/notification-card.png` 是 1×1 透明占位图（`card_image` 必填但通知无配图）；
  若将来支持真实配图，替换该静态资源即可，无需改代码。

### 企微卡片边界（2026-11-25，批次 9 合并注记）

- `web_base_url` 未配置时，企微**不发 `news_notice` 卡片**（`card_action` 必填但没有合法动作 URL），
  改发应用 `msgtype=markdown`；配置后 44/44 事件走合法卡片。
- 卡片占位图用站内 `web/public/notification-card.png`（随 Web 构建进 `dist/`，缺失只影响空白不影响契约）。
- 卡片列表硬上限：`vertical_content_list` ≤4、`jump_list` ≤3、`desc` ≤112 字符；超限截断并带「共 N 条」尾行。

### 渠道限流按码判定（T-42 收口，2026-11-26）

`pilotstd/core/notification/channels/base.py` 的 `CHANNEL_RATE_LIMIT_CODES` 已补齐四家取证结果：

| 渠道 | 限流码 | 来源 |
|---|---|---|
| 企微 | 45009 | 企微官方「主动调用频率限制」文档 |
| 飞书 | 99991400 | 飞书官方「频控策略」文档 |
| 钉钉 | **90018** | 钉钉官方「调用频率限制」文档（本次新取证） |
| Telegram | 无业务码 | 仅 HTTP 429 + `retry_after` 头/文本 |

判定顺序：**码优先，未命中码回退关键词**（`looks_rate_limited`）；命中路径均打
`rate_limited_by=code|keyword` 日志便于生产归因。回归：`tests/test_channel_rate_limit_codes.py`。

### 企微应用消息改为纯文本（借鉴 MoviePilot，2026-11-26）

**真机问题**：企微应用消息用 `markdown`/`template_card` 时，微信插件端显示「暂不支持此消息类型」，
排版依赖客户端差异 → 崩坏。

**MP 取证**：MoviePilot `app/modules/wechat/wechat.py` 对自建应用**只发 `msgtype=text`**：
`title\n正文`（连续空行折叠）、末尾追加 `点击查看：{link}`、按 UTF-8 2048 字节分段、
端点带 `safe=0/enable_id_trans=0/enable_duplicate_check=0`。

**落地**：`WechatChannel._send_by_app` 默认 `text`（`_format_app_text`）；`markdown`/`card` 为显式选项
（`PILOTSTD_WECHAT_APP_FORMAT`）；Webhook（群机器人）继续 markdown。
对比与取证见 `docs/plans/2026-11-26-mp-notification-borrow.md`。

### 站内访问地址 `web_base_url` 可配置（2026-11-26）

此前该键只在 `config.json` 默认值里，**没有任何 API/UI 读写入口** → 通知永远提示「未配置站内访问地址」。
现 `GET /api/notification/config` 下发、`PUT` 接受（校验与发送侧 `_links.resolve_web_base` 同口径：
必须 http(s) 绝对地址且非回环），Web 设置页新增「站内访问地址」输入框（三语）。

**2026-11-26 补记（0.209.1）**：纯文本模式的「点击查看」链接来源为 message.link **或** actions 里

iew_detail/open_logs 的 rgs.url（多数事件只有 actions）——修复首版纯文本无链接的问题。

**2026-11-26 补记（0.209.2）**：真机截图暴露两处纯文本排版缺陷并修复 —— ① builder 的 ody 首行常等于标题
⇒ 	itle\nbody 标题重复；② 正文已带「详情：url」时再追加「点击查看」⇒ 链接重复。现做**标题首行去重**与
**链接包含去重**（正文已含同 URL 则不再追加）。

**2026-11-26 补记（阶段二，0.209.3）**：_builders_system.py 的 uto_backup 注释按 G-012 规范改写
（英文标识符加反引号），行为零变化；同批：标准状态统计拆「即将实施」桶（manager.md）、探针 A-40 口径收窄。

**2026-11-27 补记（聚合搜索 P0）**：`pilotstd/core/config/defaults.py` 新增 6 个配置键
`query.aggregate.enabled / max_concurrency / per_site_timeout / max_sites / per_site_min_interval / total_budget`
（**默认 enabled=false**，关闭时聚合端点返回 409 且零网络请求）。实现与验证见 `docs/architecture/modules/query.md`
与 `docs/plans/2026-11-27-aggregate-matrix-3sites.md`。
**2026-11-29 P1 补记**：`pilotstd/core/config/defaults.py` 追加聚合键
`query.aggregate.per_site_limit`（默认 10）与 `query.aggregate.keyword_sites`（关键词候选站列表），
均有默认值；`query.aggregate.enabled` 自 2026-11-29 投产起默认 true（见下文投产补记）。
**2026-11-29 R7 补记（0.230.0）**：追加排序键 `query.aggregate.site_weights`（站点权重字典，
默认 gov/官方源 1.1~1.3、样例/商业聚合源 0.7~0.9，未登记站点回退 1.0）；
与 `pilotstd/query/aggregation_ranking.DEFAULT_SITE_WEIGHTS` 一致（测试锁定），
排序模型与 `rank_score`/`rank_reason` 契约见 `docs/architecture/modules/query.md` 的「排序模型与可解释性」。
**2026-12-16 PF-01 补记**：追加 `query.aggregate.local_timeout`（默认 2.0s）作为本地公告源独立超时；
`query.aggregate` 的本地源与外部站点并行，本地超时只落 local `timeout` 站点摘要，不拖累外部结果。

### A-27 第一期收口：企微 3+5 + Telegram 命令列表（2026-11-29，v0.213.0）

用户裁定第一期只做**企微（3 个一级 + 5 个二级）**与 **Telegram 命令列表**；飞书/钉钉/Windows 托盘**冻结**
（代码保留、默认关闭、不扩展，状态接口以 `phase1=false`/`frozen=true` 明示，不当作第一期交付能力）。

- **默认模板**：`pilotstd/core/config/defaults.py` 的 `WECHAT_MENU_ITEMS`（2 个分组共 5 个二级 + 1 个一级 `view`）
  与 `TELEGRAM_MENU_ITEMS`（3 条命令，命令带站内路由 `url`）；均随出厂默认值下发且 `enabled=false`
  ⇒ 默认零渠道请求、不影响现有通知。菜单文案走 `notification.menu.*` 三语 i18n 键，不在代码里硬编码中文。
- **点击复用现有路由（不新起导航）**：企微 `view` 的相对路由在 `WecomMenuClient.create_menu()` 里经
  `_links.absolute_link()` + `resolve_web_base()` 拼成 `notification.web_base_url` 下的绝对地址；
  未配置基址时**发请求前显式失败**（`MenuResult.code="config"`，同步端点返回 400 可读原因）。
  Telegram 命令回复（`service.reply_telegram_command`）同样用 `_links` 拼链接、复用既有渠道实例 `send()`
  （转义/分段/重试不重写），命令 → 路由映射与企微同源于 `notification.menus.telegram`（`service.command_routes()`）。
- **API**：`GET /api/notification/menu/config`（读配置，admin，结构非法 400）；`GET /api/notification/menu/status`
  响应增加 `phase1`/`frozen` 两个口径字段。
- **边界**：Telegram 命令回复目前接在**长轮询**分发路径（默认 `receive_mode=long_poll`）；`webhook` 模式仍只处理
  按钮回调，命令回复尚未接线（A-27 后续项）。飞书群菜单/钉钉 unsupported 客户端的既有实现不在第一期验收范围。
- **契约**：`tests/test_notification_menu_phase1.py`（20 例：默认模板/i18n/默认关闭零请求/URL 绝对化/缺基址失败/
  setMyCommands/命令回复/GET 配置/冻结口径）。

**2026-11-29 投产补记**：`query.aggregate.enabled` 默认值由 `false` 改为 **`true`**（用户拍板投产）。
关闭时行为不变（零网络请求 + 409）；边界已压测：断网/超时/0 结果/全站失败均返回可解释结果，
UI 有失败站点可见区与 409 内联提示（P2 视图测试覆盖）。

## 备份演练通知与 `auto_backup` 载荷扩展（2026-11-29）

新增 `notification/_builders_backup_drill.py`（`_build_backup_drill_message`）：备份可恢复性演练结果
**复用 `auto_backup` 事件**（不新增事件，避免前端事件标签/订阅面扩散），`_builders_system._build_auto_backup_message`
在 `data["mode"] == "drill"` 时委托到该模块，按通过/未通过给出不同标题与 `info`/`error` 级别。
`event_spec_data.py` 的 `auto_backup.payload_keys` 同步加入 `mode`（触发点：`pilotstd/manager/backup_drill.py`；
日常备份仍只传 `success`/`backup_path`/`size_mb`/`error`）。

三语文案键 `notification.system.backup_drill.*`（标题/正文/原因码）与 `reason.*` 三语齐备；
原因码（`no_backup`/`corrupted`/...）由演练报告产出、构建器翻译，未登记码回退 `reason.unknown`。
回归：`tests/test_backup_drill.py::TestI18nAndBuilder`。

## 自动备份通知三态级别（2026-12-01，v0.246.0，N-02 口径收敛）

生产 `notification_log` 中出现 `auto_backup` 事件正文含「❌ 错误 / 备份可恢复性校验未通过」
而 `level=warning` 的组合（历史行级别是 v79 按类别 `anomaly_alert` 保守回填的推断值，见
`docs/onboarding/08-known-boundaries.md`「历史通知数据可统计口径边界」）。新数据改为构建器
**显式三态**落库，不再靠事件规格/类别名反推：

| 情形 | 级别 |
|---|---|
| 备份失败 / 校验未通过（`success=False`，含演练报告 `ok=false`） | `error` |
| 备份成功但存在告警（非致命错误文本 / `size_mb` 无法读取或为 0 / `elapsed_ms` ≥ 阈值） | `warning` |
| 备份成功且无告警 | `info` |

- **构建器拆分（守 G-049）**：`_build_auto_backup_message` 从 `_builders_system.py`（有效行
  348/350）迁到新增 `notification/_builders_auto_backup.py`，由 `_builders_system` 再导出保持
  既有导入面；演练 `mode="drill"` 仍委托 `_builders_backup_drill.py`（`ok=false` ⇒ `error`，与
  备份失败同口径）。
- **事件规格**：`event_spec_data.py` 的 `auto_backup` 级别闭集由 `("info","error")` 扩为
  `("info","warning","error")`，`payload_keys` 增加可选 `elapsed_ms`（当前调度器不传，传入即判耗时）。
- **三语文案**：新增 `notification.system.auto_backup.title.warning` /
  `body.warning` / `warning.size` / `warning.slow`（zh_CN / zh_TW / en 齐备）。
- 回归：`tests/test_backup_drill.py::TestAutoBackupLevelMatrix`（表驱动三态 + 演练一致性 + 三语）、
  `tests/test_notification_level_matrix.py`（规格级别闭集断言）。

### 数据完整性周巡检与 SQLite 增长治理（2026-11-29，v0.218.0）

新增只读优先的运维巡检（`pilotstd/monitor/`，与文件监控模块同包但**互不依赖**）：

- **对账四组关系**（`pilotstd/monitor/reconcile_checks.py`）：`file_index` ↔ 磁盘文件；
  `pending_lookup` ↔ `file_index`（未闭环 / 丢失未标）；`favorite_downloads` ↔ 终态
  （`done` 路径无效 / 孤儿公告引用 / 非终态停滞）；`announcement_record` ↔ `file_index`
  （近期公告窗口内 `matched=1` 却无索引 / 标准号不可解析）。只报告漂移，**不删/不改业务数据**；
  挂载异常沿用 `pilotstd/core/file_index.py` 的既有保护跳过，不误报全表缺失。
- **周巡检编排**（`pilotstd/monitor/data_reconcile.py`）：汇总四组结果 + 数据库体检为结构化报告，
  最近报告落 `cache_config` 状态键 `monitor_state.data_reconcile_report`（非业务表）；
  **0.274.22** 报告 schema 2 增 `guard_checks[]`（六项只读数值，实现
  `pilotstd/monitor/guard_checks.py`，不改变 drift/severity/告警口径）：
  隔离区增长、附件一致性、目录环比、备份年龄、缓存过期、外部终态；
  `fix_safe=True`（默认关闭）只复用 `pending_service.mark_missing_files` 标 `reason='file_missing'`
  （不删行、不改 status）。发现漂移/超阈值时经既有通知体系发**一条** `data_reconcile_alert` 汇总
  （`wechat` 为出厂默认渠道；`data_reconcile_alert` 的 EventSpec/i18n 三语/构建器按既有契约登记，
  `topic_index_data.json` 的 `topic_by_event` 登记为 `error` 主题——与 `notification_delivery_failed`
  同属「系统健康异常」口径，桌面聚合分组语义不变）。
- **SQLite 增长治理**（`pilotstd/monitor/db_health.py`）：只读统计库文件体积（主文件 + WAL + SHM）、
  各表行数 Top、`notification_log`/`audit_logs`/`pipeline_runs`/`query_metrics` 留存概览；
  阈值 `monitor.db_size.warn_mb`（默认 500）/ `critical_mb`（默认 1024）决定 `ok/warning/error`。
  `VACUUM` **只**经 admin 端点或运维脚本手动触发（不在 cron 自动跑），前置守卫：备份存在 +
  能拿到写锁（`BEGIN IMMEDIATE` 探测无长事务），否则拒绝且不执行。
- **调度**：`docker/scheduler.py` 的 cron 注册表新增 `data_reconcile`，默认 `0 3 * * 0`（每周日 03:00）、
  `monitor.data_reconcile.enabled` 默认开启；job 函数在 `docker/app.py` 注册（`run_scheduled`）。
  不进设置页（无前端开关，按“有意排除”登记在 `tests/test_settings_scheduler_sync.py`）。
- **API**（admin 鉴权；写端点显式 `@require_role("admin")`）：
  `GET /api/monitor/data-reconcile/report`（最近报告，只读）、
  `POST /api/monitor/data-reconcile/run`（手动触发 + 落报告 + 写审计）、
  `GET /api/monitor/db-health`（库体检）、
  `POST /api/monitor/db-health/vacuum`（`confirm=true` + 守卫，手动 VACUUM + 写审计）。
- **离线脚本**：`scripts/ops/data_reconcile.py --dry-run`（零写入：不落报告/不修复）/
  `--fix-safe`（显式打开可逆修复）/ `--vacuum`（手动 VACUUM）。
- **契约**：`tests/test_monitor_data_reconcile.py`（四组正反例/通知载荷/cron/API 权限）、
  `tests/test_monitor_db_health.py`（体积与留存/阈值/VACUUM 成功与三条失败路径/dry-run 零写）。
- **v0.234.0 口径修正（2026-11-30）**：组 4b「公告命中标准在索引无对应」判据对齐
  `announcement/matcher.py::_find_in_file_index`——代号归一 + 编号命中即算有对应（另含
  `superseded_by` 被代替号回退），`part`/`year` 不参与。旧精确键口径把「分部号命名差异 /
  新版未下载 / 被代替号命中」误报为索引丢失（生产实测 450 → 1）。同批新增离线干跑修复脚本
  `scripts/ops/data_reconcile_repair.py`（默认 dry-run；`--apply` 需 `--yes`，单事务 + 审计 + 幂等；
  收藏路径/孤儿引用改指、公告类 only-observe）与取证报告
  `docs/ops/2026-11-30-data-integrity-remediation.md`；新增 `tests/ops/test_data_reconcile_repair.py`
  及 4b 口径测试。

## 下载能力三表（v77，2026-11-29）

`db/_migrate_v77_download_capability.py` 建 `download_site` / `download_type` / `site_download_capability`
三表并 seed 现有下载规则（唯一出口 `openstd_download`：GB 家族全文、`requires_hcno=1`；其余标准类型
`unsupported`）。判定服务在 `pilotstd/download/capability_service.py`（能力表优先、表缺失回退代码规则），
供聚合页 `GET /api/download/capabilities` 批量标注与 `engine._find_adapter` 共用。
表结构与行为矩阵见 `docs/reference/download-pipeline.md` §9；设计见
`docs/plans/2026-11-29-download-capability-table-design.md`。迁移幂等（`IF NOT EXISTS` + `INSERT OR IGNORE`），
重复执行不重复插行；不改动既有表，回滚只需保留/忽略未被读取的三表。

## 后台任务可观测性（2026-11-29，v0.228.0）

目标：个人自用部署下「任务跑没跑、卡在哪、失败几次」不再只能翻容器日志。本批为**读侧能力**，
不新增任何手动触发端点，不自动重启任务。

### 执行历史记录链路

- `docker/scheduler.py::register_job_func()` 把注册表内**全部**任务包上观测装饰器：
  普通任务走 `pilotstd/core/task_status.py::capture_task_error`（记录 + 异常上报）；
  `validity_check` / `auto_backup` 保留既有独立异常链路，改用 `observe_task_error`
  （只落库、不重复通知、异常原样抛出）。
- 手动立即执行入口（如 `POST /api/maintenance/backup-drill/run`）用
  `observe_task_run(task_id, trigger="manual")` 包裹，同样进入执行历史；**2026-12-06 起**
  手动入口与 cron 共用进程级单飞锁（`pilotstd/core/task_single_flight.py`），拿不到锁的
  后到轮落 `skipped / reason_code=locked` 历史，不并发执行（见下文「周期任务单飞锁」）。
- 记录字段：任务 id、触发方式（`cron` / `manual` / `startup`）、开始/结束时间、耗时毫秒、
  结果、错误摘要（统一截断 1000 字符）。**v0.244.0（批次4）**起结果细分
  `success` / `partial` / `error`（历史值，读侧归一 `failed`）/ `skipped`，并新增
  `reason_code`（`network/auth/timeout/data_missing/permission/unknown`；跳过码 `locked`
  表示「同一任务已有执行者，本轮跳过」，不进失败原因统计）、`summary`（可读摘要）、
  四个计数（`processed/succeeded/failed/skipped`）。装饰器统一产出：任务返回计数 dict
  （如 `scan_and_index` 的 `indexed/skipped/failed`）即自动摘取；也可显式
  `mark_task_counts()` / `mark_task_partial()`。**有失败且有成功 ⇒ `partial`**——这是消除
  生产「30 天全 success 全绿假象」的核心维度。
  DB 中失败沿用历史值 `error`，读侧归一为 `failed`（老记录/老调用方零破坏）。
- 跳过语义：`mark_task_skipped()` 用于「任务被主动跳过」（如 pending 缺失判定的挂载保护）；
  `mark_task_failed(reason, reason_code=None)` 用于「正常返回但业务失败」（如备份返回 False）。

### 数据模型（v78 / v81 迁移）

`task_execution_history` 在执行历史表基础上补齐/放宽（不新建第二张历史表，避免双写与口径分裂）：

| 列 | 说明 |
|----|------|
| `task_name` | 任务 id（如 `auto_scan`） |
| `started_at` | 开始时间（UTC ISO 8601；老记录可能为空） |
| `finished_at` | 结束时间（UTC ISO 8601） |
| `duration_ms` | 耗时毫秒 |
| `status` | `success` / `partial` / `failed` / `error` / `skipped`（v78 放宽 CHECK 允许 `skipped`；v81 再允许 `partial`/`failed`） |
| `error_message` | 错误摘要（≤1000 字符；落库存真、API 展示侧脱敏） |
| `trigger` | `cron` / `manual` / `startup`（v78 新增，历史行回填 `cron`） |
| `reason_code` | 失败原因稳定机器键（v81；`network/auth/timeout/data_missing/permission/unknown`） |
| `summary` | 可读摘要（v81；后端三语模板 `task_run.summary.*` 生成） |
| `processed_count` / `succeeded_count` / `failed_count` / `skipped_count` | 本次执行计数（v81） |

**历史行保守回填**：v81 之前的历史记录没有计数/原因/摘要，新列一律保持 `NULL`（不把历史
`success` 猜成"全部处理成功"）。历史数据只可用于"跑没跑/耗时"展示，**不可用于成功率与原因
分布统计**；API 读取历史失败行时按错误文案做只读原因回放（不写库）。

容量控制沿用既有清理策略：**30 天过期 + 每任务最多 2000 条**（每 10 次写入触发一次节流清理）。
按每分钟任务估算，单任务保留约 33 小时；30 天窗口内健康统计足够，库不会无限增长。

### 管道链路指标（v81，`pilotstd/task/pipeline_store.py`）

`pipeline_runs` 增四列（历史行保持"未知"，不伪造阶段耗时/终态）：

| 列 | 说明 |
|----|------|
| `stage_metrics` | JSON：`{step: {status, started_at, finished_at, duration_ms, counts, error}}` |
| `outcome` | run 终态 `success` / `partial` / `failed` / `stopped` / `interrupted`；历史行空串=unknown |
| `finished_at` | run 结束时间 |
| `trigger` | `web` / `auto` / `manual` |

- `update_step()` 签名不变：进入阶段自动记 `started_at`，完成/失败自动折算 `duration_ms`
  并摘取 `step_results` 中的数字计数——四个 Web 端点零改动即获得链路指标；
  `archive` 完成时按 moved/failed 推导 run 终态（有失败但有成功 ⇒ `partial`）。
- 自动管道（`pilotstd/manager/facade/_auto.py`）此前**完全不写 `pipeline_runs`**（生产 30 天
  仅 3 行的根因），现经 `pilotstd/task/pipeline_metrics.py` 创建 run 并按
  scan/query/download/archive 四阶段记指标；写失败只记日志、不阻断业务。
- 只读 API（`docker/api/_monitor_pipeline.py`，admin）：`GET /api/monitor/pipeline-runs?limit=`
  与 `GET /api/monitor/pipeline-runs/{run_id}`（阶段耗时/计数/错误；run 不存在 404）。

### 停滞检测（`pilotstd/monitor/task_health.py`，纯函数只读）

- 预期周期：优先由 APScheduler 触发器推导（`IntervalTrigger.interval` / `CronTrigger` 采样两次
  点火时间差），推导失败回退静态默认表；改 cron 配置后判定随真实周期变化。
- 锚点：最近一次**成功**结束时间；没有成功记录时退化为最近一次执行。
- 判据：`now - 锚点 > 预期周期 × 1.5` ⇒ 超期（`overdue`）；连续失败 ≥3 次 ⇒
  `consecutive_failures`；注册在案但无任何记录 ⇒ `never_run`。
- 输出：每任务最近状态、成功率（成功 /（成功+partial+失败），跳过不计入分母）、连续失败数、
  `partial_count`、平均耗时、停滞标记与**结构化原因**（`{code, message_key, detail}`；
  `consecutive_failures` 的 detail 是最近失败的脱敏摘要，并带
  `last_failure_reason_code/key` 供三语展示）；**只报告，不自动重启任务**。
- 多进程部署时只有持有调度器锁的 worker 有任务快照；无快照的 worker 把任务标为
  `registered=false`，不误报停滞、也不隐藏历史。

### 只读 API（admin 鉴权）

| 端点 | 说明 |
|------|------|
| `GET /api/monitor/task-runs?task_id=&limit=&offset=` | 执行历史分页；`limit` 1~100（默认 20），`offset` ≥0；返回 `{total, limit, offset, items}`，item 含原始 `status`、归一 `result`（`success/partial/failed/skipped/unknown`）、`reason_code`/`reason_key`/`summary`/`counts`；`error_summary` 已脱敏 |
| `GET /api/monitor/task-health` | 每任务健康摘要；`reasons` 结构化 `[{code, message_key, detail}]`（`reason_codes` 纯码列表兼容旧前端），连续失败带最近失败 `last_failure_reason_code/key/detail`；含 `partial_count` |
| `GET /api/monitor/pipeline-runs?limit=&offset=` | 最近批处理链路摘要（`outcome`、`trigger`、总耗时、每阶段 `stages`、`items_summary`）；只读；`items_summary` 复用主线 `pipeline_items` 批级汇总（`by_status`/succeeded/failed/batch_status），阶段 `items` 为其 `by_status` 经 `item_status.item_stage()` 折算 |
| `GET /api/monitor/pipeline-runs/{run_id}` | 单次批处理阶段耗时/计数、`items_summary` 与 `step_results`（不存在 404） |
| `GET /api/scheduler/history` | **旧历史入口**（page/size），与 `/api/monitor/task-runs` 共用 `pilotstd/monitor/task_runs.py` 的行映射与 `finished_at DESC, id DESC` 排序；同一 run 两页口径一致（T-05 单一事实源） |

实现位置：`docker/api/monitor.py` + `docker/api/_monitor_pipeline.py` + `docker/api/scheduler.py`；
前端只读面板 `/monitor/tasks`（`web/src/views/MonitorTasksView.vue`）展示任务列表、可展开的
最近 5 次执行记录与「链路（最近批处理）」区块（`web/src/components/monitor/PipelineRunsPanel.vue`），
三语文案、App* 组件。`/scheduler` 与 `/monitor/tasks` 的任务列统一走
`web/src/config/taskLabels.ts::TASK_LABEL_KEYS`：主字段显示 `task_name.*` 三语任务名，
副行小字保留原始 task id 供排障，未登记 id 回退原 id。

### 边界与契约

- 本批**无写端点**：不提供「立即执行 / 重启 / 清理历史」按钮，历史清理由调度器节流自动完成。
- 记录写入失败只记日志，不影响任务本身返回；通知失败与执行记录解耦（不重复上报）。
- **脱敏口径**：`error_message` 落库存真、对外展示脱敏（复用
  `pilotstd/core/notification/_redact.py::redact_message`）；`summary` 生成时即脱敏。
- **与主线 v80 `pipeline_items` 的口径分工**：`pipeline_runs` 阶段指标（本迁移 v81）是
  **阶段操作计数**；`pipeline_items` 逐条状态（主线 v80）是**每条标准的状态/阶段历史**。
  两者并存、互不重复建表：`docker/api/_monitor_pipeline.py` 的链路视图同时消费
  （`items_summary` = `PipelineItemStore.summary()`，阶段 `items` = 其 `by_status` 经
  `item_status.item_stage()` 折算），本迁移只给 `pipeline_runs` 增量叠加四列。
- 契约测试：`tests/test_monitor_task_runs.py`（v78 迁移与历史回填、成功/异常/跳过/手动记录、
  停滞规则、API 分页与鉴权）、`tests/test_task_history_partial.py`（v81 迁移、partial 判定、
  原因分类/脱敏、结构化 reasons、两历史入口口径统一）、
  `tests/test_pipeline_run_metrics.py`（自动管道 5 阶段、阶段耗时/计数、run 终态、
  链路只读 API 契约、复用主线 `pipeline_items` 汇总）；前端 `web/src/views/MonitorTasksView.test.ts`
  + `web/src/components/monitor/PipelineRunsPanel.test.ts` + `web/src/api/monitorTasks.test.ts`。

## 周期任务单飞锁（2026-12-06，0.270.3 主线整合位）

**生产实证（缺失，不是巧合）**：名称回填 `validity_name_backfill` 的 cron 与手动触发会
**重叠执行**——12-04 三轮任务历史（149776 12:04:37–12:09:41、149783 12:07:23–12:12:14、
149794 12:09:57–12:15:09）时间交叠；12-06 09:31 cron（157041）与 09:32 manual（157045）同样
交叠，两轮都报 found=3 / found=2、remaining 都=9，而实际空名只从 12→9（**重复查/重复写同一批
空名行**，`found` 与 `remaining` 不能直接相减，见 `docs/onboarding/08-known-boundaries.md`
「并发回填边界」）。维护 op 有 op 级单飞锁，**周期任务此前没有**。

**新增 `pilotstd/core/task_single_flight.py`（纯标准库，无 Qt/docker 依赖）**：

- 进程级 `dict[task_name, threading.Lock]`（注册表读写受独立 `_REGISTRY_GUARD` 保护）；
- `acquire(task_name) -> bool`（non-blocking）/ `release(task_name)` / `is_running(task_name)`
  （只读观测）/ `single_flight(task_name)` 上下文管理器；**锁粒度=task_name**，不同任务互不阻塞；
- 非重入（同线程二次获取也返回 `False`），跨线程释放**有意允许**（手动触发「请求线程 acquire →
  后台线程 finally release」的交接）；未获取即释放抛 `RuntimeError`（不静默）；
- 进程退出不泄漏（内核回收）；异常路径由调用方 `try/finally` 保证释放；
- **只保证单进程内互斥**：多副本部署需换 DB/文件锁（当前为单容器单进程调度器，与维护 op 的
  进程内锁边界一致）。

**接入统一任务入口（同一把锁，逐任务 key）**：

| 入口 | 行为 |
|------|------|
| `capture_task_error`（APScheduler 周期任务主入口） | 先 `acquire`；失败 ⇒ 落 `skipped / reason_code=locked` 历史后**直接返回**（任务体不执行）；`finally` 释放 |
| `observe_task_run`（手动/上下文入口） | 默认 `single_flight=True`：失败 ⇒ 先落 locked 历史，再在 **yield 之前**抛 `TaskSkippedLocked`（with 块不执行）；已持锁调用方传 `single_flight=False` |
| `try_observe_task_run(task_name, body, ...)` | **可跳过任务体**的回调式入口：拿不到锁返回 `(False, None)` 且 body 不执行；body 异常按 observe 语义记录后原样抛出；`lock_held=True` 供已持锁线程交接 |
| 维护 op（`maintenance_op_dry_run` / `maintenance_op_apply`） | **已有 op 级单飞锁**（`_acquire_op_lock`），显式 `single_flight=False`，不重复实现 |

**名称回填（cron + manual 互斥）**：`docker/scheduler._backfill_validity_names(trigger, *, lock_held=False)`
内部走 `try_observe_task_run`；手动入口 `docker/name_backfill_trigger.py` 统一用全局锁
（`TASK_VALIDITY_NAME_BACKFILL`）——请求线程 `acquire` 失败即 `{"started": false,
"reason": "already_running"}`（**不执行、不落历史**，抢先那轮的历史行已能解释数据变化）；
成功则后台线程 `lock_held=True` 转交，执行完释放。cron 撞上手动在跑时落
`skipped=locked` 的 cron 行（任务历史可见），不并发写。

**历史行样例（`task_execution_history`）**：

| task_name | status | trigger | reason_code | summary | counts |
|---|---|---|---|---|---|
| `validity_name_backfill` | `skipped` | `cron` | `locked` | 已有同任务在运行，本次跳过（locked） | 四列 NULL（未处理任何条目，不伪造 0） |

i18n 三语新增 `task_run.summary.locked`（zh_CN/zh_TW/en）；前端 `monitor_tasks.run_reason.locked`
（三语）供 `/monitor/tasks` 展示 `reason_key`。**无 schema 变更**：`status` 允许 `skipped`
（v78）、`reason_code` 列（v81）均已存在，回滚只需回退代码。

**测试**：`tests/unit/core/test_task_single_flight.py`（锁语义/并发唯一赢家/跨线程释放/误用放大）、
`tests/test_task_single_flight_runs.py`（cron 并发一轮执行一轮 skipped=locked、manual 撞 cron
`started=false` 不新增记录、manual 在跑时 cron 落 locked 且 body 不执行、异常后锁释放、
不同任务互不阻塞、cron+manual 各一条不双写、三语摘要/前端 reason key）；
`tests/test_docker_name_backfill_trigger.py` 同步 `lock_held=True` 交接断言。


## 迁移 v80：`pipeline_items` + 收藏下载链阶段列（2026-12-01，v0.243.0）

`_migrate_v80_pipeline_items.py`（`CURRENT_SCHEMA_VERSION` 79 → 80；本 lane 原编 v79，与
主线 0.242.0 的 N-01 通知级别落库撞号后顺延）做两件事，整体幂等：

1. 建 `pipeline_items` 逐条状态子表（列/索引见 `docs/reference/download-pipeline.md` §11.1），
   承载一次管道运行内每条标准的状态、失败分类与阶段历史；
2. 给 `favorite_downloads` 补 `stage` / `stage_started_at` / `stage_finished_at`，
   并按 status 回填存量阶段（downloading→download、archiving→archive、done→done；
   failed/pending 留空由读侧回退，不做猜测）。

**为什么同版本号**：两项都是颗粒度审计批次3 的同一批 schema 变更，拆两个版本号只会拉长
迁移链；表/列均 `IF NOT EXISTS`/`PRAGMA` 判定后补，重复执行零副作用（
`tests/test_pipeline_items_store.py` 锁幂等）。后续任务链路指标整合时该迁移内容不变，
新迁移顺延为 v81（见上「迁移 v81」）。

## 合并后 lint 修复（2026-12-03，v0.256.0）

- `core/config/dpapi.py`：`ctypes.WinError` 仅 Windows 存在，新增 `_win_error()` 用 `getattr` 兜底（Linux/CI 回退 `OSError`），修复 CI mypy `attr-defined`；不改变 DPAPI 行为。

## 凭证密钥材料公开化 + 名称查询日志级别（2026-12-03，v0.256.0）

- `core/config/crypto.py::get_fernet_key_material()`：公开返回 Fernet Key material（DPAPI 密文自动解密、首次初始化先走 `_get_fernet`）；凭证指纹不再读取 `cryptography` 私有属性 `_signing_key/_encryption_key`（新版 rust Fernet 无这些属性，CI 实证 AttributeError）；
- `core/validity_checker_support._fetch_name` 查询失败日志保持 **DEBUG**（0.254 重构误升 INFO 会刷屏；测试契约 `test_c2_log_levels` 锁定）。

## 有效性名称静默 L2 回填（2026-12-03，v0.257.0）

**问题**：`standard_validity` 共 1196 行，其中 **146 行**在 `announcement_record` / `file_index` / `download_queue` / `standards` 四源均无名称；v82 迁移已建 `std_name` 列并只能补四源，而既有检查轮次按 `validity.check_ratio` 抽样，这 146 行里很多不会进入检查窗口。用户裁定：**自动 L2 轮询补齐**，抓不到保留「（名称未获取）」，不人工干预。

**新增模块 `pilotstd/core/validity_name_backfill.py`（纯 Core，无 Qt/无 FastAPI）**：

- `backfill_missing_names(db, query_engine=None, limit=50, timeout_seconds=900, batch_interval=..., dry_run=False)`：空名行两阶段轮转取批（见下节「名称回填轮转」）；单条 `parse_std_number` 校验 → `query_engine.query_standards([(code, number, year, "", None, "")])`（与 `ValidityChecker._check_l2` 同口径）取 `standard_name`（兼容 `found_name`）→ 非空则 `write_std_name` 补写；每条尝试批量推进 `name_backfill_attempted_at`；返回 `{checked, found, missing, failed, attempted, remaining, selected, timed_out, dry_run, samples, elapsed_ms, skipped}`。
- `run_scheduled_backfill(db=None, query_engine=None, config=None)`：读配置执行一轮；`validity.name_backfill_enabled=False` ⇒ 返回 `skipped="disabled"` 且不建 DB 连接；`query_engine=None` ⇒ `skipped="no_query_engine"`。
- `record_task_outcome(stats)`：仅在 `observe_task_run` 块内调用；`succeeded=found`、`failed=failed`、`skipped=missing`（严格守恒 `processed == succeeded+failed+skipped`；`partial` 由框架按 `failed>0` 判定），摘要用 i18n 模板 `task_run.summary.name_backfill` →「处理 N 条：补名 X / 无名称 Y / 失败 Z / 剩余 R」。
- **边界**：只补 `std_name`，不改 `status` / `next_check_at` / 计数、不做替代标准入库；不发任何通知事件；单条解析/查询异常只降级并计数；总预算超时即停、剩余行下一轮继续；`write_std_name` 只填空，人工修正的非空名称不被覆盖。
- **节流/预算**：行间节流复用 `validity.batch_interval`（默认 5s，`_pause` 非正值不等待）；总预算默认 900s；每轮条数 `validity.name_backfill_limit`（默认 50）。写成功即非空出队，下一轮自然处理其余行。
- **日志**：每轮仅一条 INFO 汇总（`有效性名称回填完成: ...`），单条失败 warning 带标准号；无逐条 INFO（防刷屏）。
- 测试：`tests/unit/core/test_validity_name_backfill.py`（选行/limit/`found_name` 回退/查询失败/不可解析/dry_run/二次运行出队/异常隔离/超时预算/配置关闭与无引擎跳过）。

**调度接线（`docker/scheduler.py`）**：新增 `_backfill_validity_names`，内部 `observe_task_run("validity_name_backfill", trigger="cron")` 留痕、异常吞掉不外抛（避免 `_scheduler_error_listener` 发用户通知）；`start_scheduler` 在 `validity.name_backfill_enabled=True` 时用 `IntervalTrigger(hours=validity.name_backfill_interval_hours, start_date=now+5min)` 注册（启动错峰 5 分钟）。**不改 Win 端调度**（Win 无后台调度）。

## 构建器静态注册表 + 打包产物自检（2026-12-03，v0.260.0）

**问题**：v0.259.0 Release exe 启动即 `ModuleNotFoundError: pilotstd.core.notification._builders_monitor`。`event_spec_data.py` 的 47 条 `builder_ref` 是字符串，`event_spec` 按设计不静态 import 构建器，PyInstaller 静态分析看不到；CI 又因未 `pip install -e .` 导致 `collect_submodules("pilotstd")` 隔离子进程 import 失败、静默返回 []，Release PYZ 缺 45 个纯动态导入模块。

**新增 `notification/_builders_registry.py`（Core，无 Qt）**：

- 静态 import 全部 14 个 `_builders_*` 模块，模块导入期构建 `builder_ref -> callable` 注册表（打包器静态可见，不再依赖运行期动态 import 正确性）。
- `resolve_builder(ref)`：注册表优先；未登记 ref 才走 importlib 兼容兜底；未知 ref 抛 `BuilderResolutionError`（含 ref 原件）。
- `iter_expected_builder_refs()`（47 条）/ `builder_module_names()`（14 个稳定名单）/ `missing_builder_refs()` / `assert_all_builders_resolvable()` / `init_event_builders(specs)`（per-event 隔离初始化）。
- 消费方：`event_spec.builder_callable()` 改为注册表优先；`manager._init_event_builders` 用 `init_event_builders` 做隔离，失败事件记入 `_disabled_event_builders` 不拖死启动。
- 打包契约：`pilotstd/platform/win_required_modules.py` 显式清单 + `desktop/PilotStd.spec` 构建期断言 + `scripts/verify_win_bundle.py` PYZ 校验（onefile exe 内嵌 PYZ）。

**新增 `core/selfcheck.py`（`PilotStd.exe --selfcheck`）**：在 Qt 初始化之前返回，验证 14/14 构建器可解析、4 个运行时数据文件（`topic_index_data.json` / `user_moments_data.json` / `source_code_corrections.json` / `config/site_capabilities.yaml`）可读、`pilotstd.manager.settings_manager` 与 `ctypes.wintypes` 可 import（`win32crypt` 可选 warning）；写 JSON 报告（`--report`），失败 exit 2，不弹窗、不写业务数据。测试：`tests/test_notification_builder_registry.py`、`tests/test_selfcheck.py`、`tests/test_desktop_packaging_contract.py`、`tests/test_ci_workflow_contract.py`。

## 名称回填轮转（队头饥饿修复，2026-12-03，v0.261.0 / 迁移 v83）

**生产实证**：v0.259.0 `task_execution_history` 中 `validity_name_backfill` 连续三轮（00:47 / 02:21 / 05:29 UTC）均为 `processed_count=50, succeeded_count=0, failed_count=0, skipped_count=50`、`summary="处理 50 条，全部成功"`、约 7 分钟/轮。根因：选行只按 `last_checked_at ASC NULLS FIRST, created_at ASC LIMIT 50`，且**只有查到名称才会让行出队**——队头 50 条（多为 2026-07 创建、`last_checked_at=NULL` 的旧行）L2 查不到名称 ⇒ 每轮重复处理同一批，其余 364 条空名行永久饥饿。

**迁移 v83（`db/_migrate_v83_name_backfill_rotation.py`）**：`standard_validity` 幂等增列 `name_backfill_attempted_at TEXT`（可空、无默认、不回填；历史行 NULL = 从未尝试）。`CURRENT_SCHEMA_VERSION` 82→83。

**轮转实现（两阶段）**：
1. **首轮尝试**：`WHERE COALESCE(std_name,'')='' AND name_backfill_attempted_at IS NULL ORDER BY last_checked_at ASC NULLS FIRST, created_at ASC LIMIT ?` —— 一个循环内每行只试一次，不重复查询；
2. **重试轮**：无「从未尝试」行时 `ORDER BY name_backfill_attempted_at ASC NULLS FIRST, last_checked_at ASC NULLS FIRST, created_at ASC LIMIT ?` —— 全部行都试过一轮后才按最久未尝试优先重试。

**写口径**：每条尝试（found / missing / failed / 不可解析 / 空标准号）都在本轮结束时用**一次 `executemany`（同一事务）**推进本批 selected id 的 `name_backfill_attempted_at=now`；`dry_run` **不写** `std_name` 也不推进 attempted_at；超时未处理的行不推进（下一轮仍优先）。补名仍走 `write_std_name`（只填空、不覆盖人工名）。

**任务历史口径（消除「全部成功」误导）**：`succeeded=found`、`failed=failed`（框架按 `failed>0` 判定 `partial`）、`skipped=missing`（L2 无名称）；**严格守恒** `processed == succeeded + failed + skipped`，不与摘要重复计失败；摘要走 i18n `task_run.summary.name_backfill` →「处理 50 条：补名 X / 无名称 Y / 失败 Z / 剩余 N」。`task_status.mark_task_counts()` 新增可选 `summary` 参数（跳过/异常状态仍用标准模板，不被覆盖）。

**预期收敛**：生产 364 条空名行按 50 条/6h ≈ 8 轮 ≈ **2 天**走完首轮循环（之后进入重试轮）；补名比例待观察。

**测试**：`tests/test_migrate_v83_name_backfill_rotation.py`（列/可空/幂等/旧库升级/表缺失/PRAGMA 失败）；`tests/unit/core/test_validity_name_backfill_rotation.py`（120 条真实 SQLite：50/50/20 三轮覆盖不重复、循环后重试、未尝试优先、补名不覆盖、dry_run 不写、失败/不可解析/空号推进 attempted_at）；`tests/unit/core/test_validity_name_backfill.py`（两阶段 SQL/摘要口径/mock 轮转）；`tests/test_task_history_partial.py`（显式摘要覆盖与异常不掩盖）；`tests/test_docker_scheduler.py`（计数口径）。

**回滚**：代码回退即可恢复旧选行（新列保留无害、`NULL` 等价「从未尝试」）。**不要删列**：SQLite 旧版本不支持 `DROP COLUMN`，删列需重建表且有数据风险；保留列 + 回退代码是唯一安全回滚方式。


## L2 查询入参口径修复（名称回填 found=0，2026-12-04，v0.262.0）

**生产实证（v0.261.0 已部署，schema 83）**：轮转已生效（`name_backfill_attempted_at` 每轮推进、批次变化），但 `validity_name_backfill` 连续多轮 `found=0 / missing=50`，364 条空名不降。抽样验证这些行经**正常查询 API 都能拿到名称**（`GB/T 5293-1999` / `GB/T 3104-1982` / `GB/T 50392-2016` / `GB/T 7724-2008` 等）⇒ 不是网络/站点问题，而是回填调用的**标准号编码传错**。

**根因（代码级）**：`validity_name_backfill._query_standard_name` 与 `ValidityChecker._check_l2` 都传入 `parsed["code"]`（归一化去斜杠值 `GBT`/`NBT`）且只传 6 元组。适配器按 logical_code 拼检索词 ⇒ `GBT 5293-1999` 匹配不到站点上的 `GB/T 5293-1999`；`TSG Z 001-2020` 还会丢 `num_prefix=Z`。对照生产正常查询路径 `manager/scheduled_service.query_by_numbers` 的注释与实现：必须用 `parsed.get("raw_code") or parsed["code"]` 作 logical_code，并传 7 元组 `(raw_code, number, year, "", part, num_prefix, num_suffix)`。

**修复（单一实现）**：`validity_checker_support.build_l2_query_item(parsed)` 成为 `query_engine.query_standards()` 入参的唯一构造点——`raw_code` 优先、缺失/为空回退 `code`；`part` 只透传真 int；`num_prefix`/`num_suffix` 原样透传。`_query_standard_name` 与 `_check_l2` 均改用它，避免两处再次漂移。

**运维即时验证（不必等 6h）**：`POST /api/validity/name-backfill/run`（admin + CSRF）后台单飞跑一轮：`{"started": true, "reason": ""}` 表示已启动；进行中返回 `started=false / reason=already_running`（不并发、不排队）。任务历史 `trigger=manual`，结果看 `succeeded_count`（=found）与摘要「补名」数。也可等下一轮 6h 调度。

**测试**：`tests/unit/core/test_l2_query_item.py`（helper 契约 + `_check_l2` 捕获入参：`("GB/T", 5293, 1999, "", None, "", "")`、TSG Z 前缀、DB35/T、raw_code 缺失/为空回退）；`tests/unit/core/test_validity_name_backfill.py`（回填 found=1 且 `write_std_name` 被调用；对照修复前 `GBT` 必 missing）；`tests/test_docker_name_backfill_trigger.py` 与 `tests/test_api_validity_name_backfill_run.py`（单飞/权限/CSRF）。

**回滚**：回退代码即可；**无 schema 变更**（schema 保持 83），无需数据修复。

## 打包自检增补：主题/QSS 生成产物 + Windows manifest（2026-12-04，v0.263.0）

**背景**：v0.263.0 Win 视觉令牌收口（见 `ui.md` §Win 视觉令牌收口）把全局 QSS 配色改为生成产物，
并把 DPI awareness 交给 `desktop/PilotStd.manifest`。两者都是"源码测试绿、打包产物可能坏"的
典型对象（生成产物漏打包/过期、manifest 未进包），故纳入 `PilotStd.exe --selfcheck`（仍不 import Qt）。

**`core/selfcheck.py` 增补两项检查（Qt 初始化前返回）**：

- `theme:qss-keys` / `theme:qss-render` / `theme:dark-names`：import `pilotstd.ui.tokens_generated`
  与 `pilotstd.ui.themes`（`pilotstd/ui/__init__.py` 已改 PEP 562 惰性导出，不会拉起 PyQt6），
  断言 4 主题 × 20 键 QSS 配色、模板占位符全部可填、四主题 `generate_qss()` 非空且无残留占位符、
  暗色主题名非空；回滚快照 `pilotstd/ui/legacy_qss_colors.json` 缺失只记 warning（不影响发布）；
- `manifest:dpi`：从包根（冻结态 `_MEIPASS/PilotStd.manifest`；源码态 `desktop/PilotStd.manifest`）
  读回 manifest，正则断言 `dpiAware=true/pm` 与 `dpiAwareness=PerMonitorV2`；
  缺失/未声明即自检失败（exit 2），不允许产出无 DPI 声明的发布包。

**构建期双保险**：`desktop/PilotStd.spec` 在 datas 前断言 manifest 存在且含 `PerMonitorV2`
（缺失 `SystemExit`），`EXE(manifest=...)` 显式引用，manifest 与回滚快照作为 datas 进包。

**测试**：`tests/test_selfcheck.py`（+5 例：报告含四项检查、manifest 正/反例、主题产物自洽、
仍不 import PyQt6）；`tests/test_desktop_packaging_contract.py` 同批补 manifest/datas 契约。

**回滚**：回退 `selfcheck.py` 与 spec/manifest 即可；不涉及数据与 schema。

## Win 启动后台自检（归档管道 v2，2026-12-08，D7）

**背景**：归档管道 v2 要求 Win 端启动后能自检**标准库根**是否可用（U 盘/只读共享/网络盘
挂载异常是 Win 便携形态的常见故障），但自检本身**不得阻塞主窗口、不得写库根、只读库/U 盘
必须明确跳过**。既有两个自检都不能承担：`core/selfcheck.py` 是 `PilotStd.exe --selfcheck`
的打包产物冒烟（Qt 初始化前返回），`ui/core/_self_check.py` 依赖 MainWindow/Handler（UI 专用）。
故新增 **`core/_self_check.py`**（无 Qt/FastAPI 依赖：线程/检查/报告全在 Core）。

**入口与接线**：

- `start_background_self_check(config=None, library_root=None, report_path=None)`：`main.py`
  桌面 GUI 分支经 `_start_startup_self_check(logger)` 调用；**daemon 线程** + 进程级单飞
  （重复调用返回 `None`），`thread.start()` 立即返回，主窗口初始化不等它；线程创建/装配失败
  只记 ERROR 并释放单飞状态。
- `run_startup_self_check(...)`：同步收集 → 写报告 → 汇总日志；**任何异常都转成报告里的
  `self_check:run` failed 检查项 + ERROR 日志**，调用方永不收到异常。
- 接线位置在 `main.py` **单实例锁之后、`ui.main_window.run` 之前**：第二实例直接退出、不重复
  跑自检；放在 Qt 入口之外是为了让未装 PyQt6 的后端 job 也能测启动接线。

**库根解析（只读口径）**：`resolve_library_root(config)` 按
`STANDARD_ROOT` → 配置 `storage.root_dir` → 默认 `~/标准` 解析，与
`config/paths.py::get_library_root()` 同口径但**不创建目录**（后者会 `makedirs`，自检不能用）。
无 `config` 对象时**直接只读 `config.json`** 的 `storage.root_dir`（不经 `ConfigManager`——
后者首跑/迁移会写盘，自检要求只读），只取该一个键、文件缺失/损坏退回默认值。

**只读判定（不写探测文件）**：`is_library_read_only(root)` = Windows 卷写保护
（`GetVolumeInformationW` 的 `FILE_READ_ONLY_VOLUME`，U 盘只读的可靠信号）**或**
`CreateFileW(GENERIC_WRITE)` 以 `FILE_FLAG_BACKUP_SEMANTICS` 打开目录被 ACL 拒绝
（拒写目录/只读共享，不创建文件）**或** `os.access(root, os.W_OK)` 为假。Windows 的
`os.access` 只看只读属性、不查 ACL，故 ACL 探测先行；**全程不向库根创建写探测文件**——
库是生产归档区，启动自检只许读。

**报告**：默认 `<host_paths.current().data_dir>/logs/startup_self_check.json`（数据目录下
`logs/`：便携=`<exe 同级>/data/logs`、开发=仓库 `data/logs`、%APPDATA%/%TEMP% 回退=回退根
`logs`），**不写程序目录/_MEIPASS**。
字段：`schema` / `checked_at`（ISO 8601）/ `library_root` / `skipped` / `skip_reason` /
`ok` / `checks[]`（`name` / `result` ∈ ok·failed·skipped / `detail` / `skip_reason`）/
`report_path` / `report_written`。

**跳过语义（明确不误报）**：

| 场景 | 结果 |
|---|---|
| 库根只读（U 盘写保护/只读共享） | `skipped=true`、`skip_reason=library_read_only`；`library:writable` 结果 `skipped` 并写明原因；`ok` 仍为 true（只读不算失败） |
| 库根不存在（首次运行/未配置） | `skipped=true`、`skip_reason=library_missing`；`library:readable`/`library:writable` 均 `skipped`；启动不因自检受阻 |
| 库根存在但不可读 / 报告写不进 | 检查项 `failed`（`ok=false`）或 `report_written=false`，只记 ERROR + 报告，**不抛、不阻断** |

**Win 打包**：模块仅用标准库（`json/logging/os/sys/threading/pathlib` + `.time_utils`），
被 `main.py` 静态 import，`collect_submodules("pilotstd")` 已覆盖；**`desktop/PilotStd.spec`
与 `platform/win_required_modules.py` 均无需新增条目/依赖**（非动态字符串导入）。

**测试**：`tests/test_startup_self_check.py`（18 例：报告字段/默认路径、只读库 skip 与原因、
卷只读与 `os.access` 回退、库根缺失 skip、不可读 failed+ERROR、报告写失败 ERROR、后台非阻塞
daemon、后台吞错 ERROR、单飞、不 import Qt/FastAPI、库根解析三种来源、`main.py` 启动接线
helper 与 GUI 分支 mock 集成）。

**回滚**：删除 `core/_self_check.py` 与 `main.py` 的 `_start_startup_self_check()` 定义/调用即可；
报告文件可再生（`logs/startup_self_check.json` 可留可删），不涉及 schema/迁移/生产数据。

## 网络探测配置键（2026-12-04，v0.264.0，Win 便携 B 战役）

`FACTORY_DEFAULTS` 新增三个 JSON 配置键（`pilotstd/core/config/defaults.py`），供桌面端网络
三态探测使用；**服务端不读取**（容器有 Web 后端，不需要 socket 探测）：

| 配置键 | 默认值 | 说明 |
|---|---|---|
| `network.probe_targets` | `["223.5.5.5:443", "1.1.1.1:443"]` | TCP 探测目标列表；每项 `"host:port"` 或 `{"host","port"}`；任一连通即在线 |
| `network.probe_timeout_seconds` | `1.5` | 单目标连接超时（秒）；非法/<=0 回退默认 |
| `network.probe_interval_seconds` | `5.0` | 后台探测间隔（秒）；非法/<=0 回退默认，低于 1s 夹紧 |

- **默认值 = 改造前硬编码逐字一致**，不配配置时行为不变（`SocketNetworkProbe` 旧参数
  `("223.5.5.5",443)/("1.1.1.1",443)`、`timeout=1.5`、`DEFAULT_PROBE_INTERVAL_SECONDS=5.0`）。
- 解析/回退/去重在 `pilotstd/platform/network_probe_config.py`（Desktop 层纯函数；
  Core 只登记默认值，不做探测）。非法/空配置回退默认并 WARNING，**不让网络底座静默失效**。
- 为什么放 Core 的 `FACTORY_DEFAULTS`：`ConfigManager` 是唯一读写入口，且 G-052 文档漂移
  门禁以它作配置键事实源；新增键必须同时登记在此，否则文档引用会被判"配置键不存在"。
- 守护：`tests/unit/platform/test_network_probe_config.py`、`tests/test_core.py::TestConfigDefaults`。

## 名称回填运维收口（2026-12-05，v0.267.0，迁移 v84）

### A. 手动触发任务历史（可观测性缺陷修复）
生产 v0.266.0 部署后 4 次 `POST /api/validity/name-backfill/run` 均 `started=true` 且空名下降
（29→16→13→12），但 `task_execution_history` 无 manual 行（cron 行正常；证据等级中高——NAS
06:55 后不可达，06:42 后日志缺失）。根因链：`task_status._record()` 把 `write_execution_record()`
异常 **`logger.exception` 静默吞掉**（无重试/补偿/失败可见），且 `task_history._get_db()`
**每次写库都新建 `Database`**（pragma + 迁移 checksum + 新连接，后台线程/网络卷上更脆弱）。

修复（唯一写入口，类内全覆盖）：
- `task_history._get_db()` 改为**进程级按库路径缓存** Database（线程本地连接仍每线程新建）；
- 写失败兜底链：正常连接 → **全新独立 sqlite3 连接直写**（绕开 `Database.__init__`）→
  **补偿 spool** `<data_dir>/task_history_spool.jsonl`（JSONL + fsync）→ `ERROR` 留痕；
  `write_execution_record()` 返回是否落库（`False` 时 `_record` 记 `NOT persisted` ERROR 并在
  内存缓存标 `history_write_ok=false`）；下次成功写入/手动入口自动 `flush_execution_record_spool()` 补写；
- `observe_task_run(..., db=...)` 支持显式注入可用连接；手动入口在调度器导入/调用失败时
  同步补一条 `trigger=manual` 的 error 行（不再「返回 started=true 却查不到任何记录」）；
- cron 行为不回归（`trigger=cron`、counts/summary 同口径，`tests/test_manual_backfill_history.py` 锁定）。
- **2026-12-06 复核（重要）**：生产最终 `task_execution_history` 中 manual 行**存在**
  （151827/151841/151852 等），当时“无 manual 行”是读取时机过早/观测未看到后续行；
  **根因未证实**，本节的缓存/兜底链修复按**防御性保留**，不得当作已证实根因引用
  （边界见 `docs/onboarding/08-known-boundaries.md` 同条、dossier D-22）。

### B. 分部族名回填（迁移 v84）
`GB/T 713-2023`/`GB/T 985-2008` 属多部分体系，生产 `file_index` 无分部分行导致 DB 已知分部
回退不触发。按用户拍板（**不写「第1部分…」到基号行**）：
- `validity_part_family.build_part_series_candidate()`：仅「基号无 part + 语义白名单代号族
  （GB/GB/T/GB/Z/HG/T/SH/T/JB/T/SY/T/NB/SH/T/YB/T/AQ/T）」生成**唯一** `.1` 候选；不盲拼任意 part；
- `infer_part_family_name()`：候选命中后 `derive_part_family_name()` 剥离尾部
  `第[一二三四五六七八九十百0-9]+部分[：:、\s].*$`（及英文 `Part N` 变体）得**族名**；
  命中但无后缀 ⇒ `sub_part_name_unresolvable`（不写）；候选未命中 ⇒ `index_missing_part`；
  两者进回填 stats（`reason_codes`）与任务摘要（i18n `task_run.summary.name_backfill_reasons`），不静默；
- `write_std_name(..., source='sub_part_inferred')` 写 `std_name_source`（**只填空，不覆盖人工/已有**）；
  缺省 source 走改造前 SQL（零行为变化）；
- 回滚：`UPDATE standard_validity SET std_name='',std_name_source='' WHERE std_name_source='sub_part_inferred';`
- 守护：`tests/unit/core/test_validity_part_family.py`（32 例）、
  `tests/test_migrate_v84_std_name_source.py`（6 例）、`tests/unit/core/test_validity_name_backfill.py`（19 例）。

### C. 脏数据清洗（维护 op，不自动执行）
`standard_validity` 3 条无意义脏记录（`" 19001-2020"`、`WORD 3503-2017`、`WORD 3543-2017`）
由维护 op `standard_validity_dirty_cleanup` 清洗：plan 识别已知模式（前后空白 / `WORD ` 前缀 /
代号缺失仅数字）并列出 `id/原值/模式/动作`，apply 只删计划行、自动备份、审计
`STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE 同事务、幂等收敛。实现见
`pilotstd/monitor/validity_dirty_cleanup.py` 与 `docs/architecture/modules/maintenance.md`；
运行手册 `docs/ops/2026-12-05-name-backfill-ops-runbook.md`。

### D. 失败原因观测（2026-12-06，v0.270.2 修复）
生产 12 条空名中 **id=536 `" 19001-2020"`**（前导空格、代号缺失）经 `parse_std_number` 返回
`None` ⇒ 回填 outcome `unparsable` ⇒ `failed=1`；旧任务模板在 `status=error` 时覆盖业务摘要，
导致历史只显示“执行异常：-”，没有失败原因。修复：
- stats 新增 `failed_reasons`（unparsable/parse_failed/query_failed 计数）；
- 任务摘要追加 i18n `task_run.summary.name_backfill_failed_reasons`（如 `unparsable=1`）；
- `task_status._record`：`status=error` 且 **有 error_msg（异常）** 时仍用标准错误模板；
  error 且无 error_msg（纯计数失败）时保留业务摘要，避免观测缺口；
- 不可解析行同时 logger.warning 带标准号；守护：`tests/unit/core/test_validity_name_backfill.py`
  新增 `test_summary_includes_failed_reasons`。
- 2026-12-06 apply 脏数据清洗后 id=536 已删除，该 `failed=1` 随之消失。

## 能力书版本契约（2026-12-07，#7）

- **模块**：`pilotstd/core/capability_book_version.py`——`book_version: "YYYYMMDD.N"`
  （8 位真实日期 + N≥1；同日递增/跨日重置）的**唯一解析/格式化实现**；非法/日期不存在/N<1
  返回 `None`（按缺失处理，不抛）。比较语义 = `(date, N)` 元组。
- **使用方**：`pilotstd/platform/capability_book_bootstrap.py`（Win 启动比对）与
  `pilotstd/core/selfcheck.py`（打包自检 `capability_book:version`）。
- **双实现边界**：Docker `docker/bootstrap_capabilities.py` 因“启动脚本不 import pilotstd”
  保留独立实现；两边解析/比对规则由 `tests/test_win_capability_book_bootstrap.py`
  的跨实现矩阵测试锁定（`parse_book_version` 逐值一致 + 场景动作一致）。
- **配置单源**：`pilotstd/core/config/defaults.py::FACTORY_DEFAULTS` 新增
  `watchdog.auto_archive`（默认 true；Win 文件监听落盘是否自动归档，#9）。
- **自检增强（`pilotstd/core/selfcheck.py`）**：新增 `capability_book:version`（包内能力书
  `book_version` 缺失/非法 → 自检失败）与 `theme:qss-dims`（QSS 布局尺寸逐项等于生成 `TOKENS`、
  结构模板无未令牌化 px）；源码态与冻结态共用 `collect_selfcheck_results()`。

## 归档管道 v2 迁移 v85（2026-12-08）

- **迁移**：`pilotstd/core/db/_migrate_v85_archive_pipeline_v2.py`，`CURRENT_SCHEMA_VERSION 84→85`；
  Database 迁移前自动备份；`downgrade_v85()` 提供 down（DROP doc_index + 撤 file_index 软删列）。
- **新增 `doc_index`**：`path UNIQUE / sha256 / size / source(archive|fallback|legacy) /
  reason / status(active|missing) / created_at / updated_at / missing_at`；与标准索引分离，
  **不参与标准命中**；存量 891 按 `source=legacy` 补登记，不追溯新文件规则。
- **标准索引缺件字段**：`file_index.file_status`（active/missing）+ `missing_at`，供 D1 软删，
  不覆盖既有 `status`（标准现行/废止语义）。
- **边界**：一个 path 只能登记到标准索引或 doc_index 之一；统一入口
  `pilotstd/monitor/file_registration.py`（`FileRegistrationService`）做跨表互斥；
  `pilotstd/monitor/doc_index.py` 是 doc_index 唯一 upsert/缺失标记入口。
- **门禁**：G-012 schema/checksum、dead_api、G-013；形态测试见
  `tests/test_archive_pipeline_v2_migration.py` 与 `tests/test_archive_pipeline_v2_registration.py`。
- **稀疏库兼容**：v85 对 `file_index` 补列前先确认表存在（跳跃升级库无该表时跳列不炸）；
  标准登记状态使用 `Status.ACTIVE.value`，不写裸字面量。

## 登记判活三分（0.274.9 / Q5，2026-12-10）

- 新增 `pilotstd/core/registration_validity.py`：`classify_registration` /
  `find_live_by_hash` / `find_live_duplicate` / `find_live_by_path`。
- 三分：路径存在+active=重复；路径存在+missing=复活仍重复；路径不存在=死账标 missing、不算重复。
- `find_by_hash` 保留给移动修复；判重入口统一 `find_live_by_hash`（扫描/镜像先用）。
- 批量/只读场景：`filter_live_rows` 过滤并落 missing/复活；`is_live_registration` 纯判断
  （不改库）供 pending、data_repair、baseline 的只读候选使用。
- 2026-12-10：`notification/aggregate_buffer` 清理循环变量 `t` 改名 `timer`（F402，行为不变）。

## 写侧一致性补记（0.274.15）

- `notification/_manager_ops.cleanup_logs` 清理写 `NOTIFICATION_LOG_CLEANUP` 审计；
- `monitor/data_reconcile_ops.cleanup_missing_registrations` 写 `MISSING_REGISTRATION_CLEANUP`
  审计（file_index_cleared/doc_index_cleared/restored）。

## 配置/会话审计（0.274.15，V2-16/17）

- `ConfigManager._ensure_config_version` 记录迁移来源；`save(audit=True)` 时写
  `CONFIG_MIGRATE`（from/to），避免配置加载期递归初始化数据库。
- `docker/session_store.cleanup_expired` 清理写 `SESSION_CLEANUP`（removed）。

## retire 原语（0.274.17，PR2）

- `pilotstd/core/retire.py::retire_path(path, *, root, quarantine_root=None, reason, ledger=None)`：
  唯一移动原语；缺省隔离根 `<root>/_quarantine/retention/<YYYYMMDD>/<相对路径>`，
  附件显式传自己的 `quarantine_root`；只移动、不删除，可选 ledger 写审计。

## 保留期清理统一执行器（0.274.17，PR3）

- `pilotstd/core/retention.py`：`preview_sql` / `build_result` / `merge_ranges` /
  `apply_id_statements` / `split_by_existence`，统一五组 retention 的
  `would_delete` + `time_range`（dry-run）与 `deleted` + `audit_id`（apply）结果形状。
- 不变量：**审计先行**（`write_audit(..., db=<同库>, strict=True)`，失败整组跳过，
  不删行/不移文件）；dry-run 不写审计、不删行、不移文件。`write_audit` 新增
  `db`/`strict` 可选参数与 `audit_logs.id` 返回值，旧的旁路吞错语义不变。
- 五组：`task_history.cleanup_task_history`（30 天 + 每任务 2000 条）、
  `_manager_ops.cleanup_logs_report`（通知日志）、
  `data_reconcile_ops.cleanup_missing_registrations`（缺件软删登记）、
  `docker/scheduler.py::_cleanup_retention`（audit_logs/pipeline_runs，先写本轮审计
  再删 `< cutoff`，审计行因比 cutoff 新而在自身清理中存活）、
  `backup_paths.prune_old_backups_report`（备份经 `retire_path` 移入
  `<backup_dir>/_quarantine/retention/<YYYYMMDD>/`，不再直接删除）。

## 保留期扩展组（0.274.21，P2-25）

- `pilotstd/core/retention_groups.py`：隔离区/指标/批次清理。`cleanup_quarantine`
  （`_quarantine` 到期文件，审计先行后移除；已隔离不再二次移隔离）、`cleanup_query_metrics`
  （`recorded_at` 保留期）、`cleanup_batch_state`（`updated_at` 保留期；仍被 `query_metrics`
  引用的行跳过，记 `skipped_with_metrics`）。行级清理先把完整行导出到
  `<data>/_quarantine/retention/<日期>/db/<表>_<ns>.json`，再写审计并 DELETE；导出/审计失败
  都不删行。
- `pilotstd/core/retention_attachments.py`：公告附件不设天数，按
  `retention.announcement_max_gb`（默认 5GB）或所在盘余量比例
  `retention.announcement_min_free_ratio`（默认 0.2）触发；只清**无引用**
  （`announcements.attachment_url` 无对应）且**无失败证据**（`parse_status='failed'` 或未解决
  `fetch_failures` 消息命中）的附件，最旧优先；每条审计先行后经 `retire_path` 移入隔离区。
- `docker/scheduler.py::_cleanup_retention`：原 audit/pipeline 组后追加上述四组，结果放
  `groups`，顶层 `would_delete`/`deleted` 为汇总；配置键见 `retention.*`。
- 回归：`tests/test_retention_groups_027421.py`（隔离区/指标/批次/附件 dry-run、审计先行、
  审计失败不删/不移、引用与失败证据保留、阈值不触发）。
- **0.274.22 补丁**：`cleanup_quarantine` 在 `os.unlink` 前补写位，兼容归档产生的只读文件
  （Windows/SMB）；删除失败仍按条记 `failed` 并 warning，不伪报 deleted。新增只读文件回归。

## 设置 Schema 归属（2026-12-15）

- `SettingDef` 增加 `scope`（`server`/`client`/`both`）与 `consumer`（一句消费说明）；Web schema
  仅含 `server`/`both`，客户端专属项放入 `CLIENT_SCHEMA`，不再从 Web schema/API 露出。
- `get_client_schema()` / `get_all_schema_defs()` 供归属审计与 Win 侧引用；`validation_errors()`
  校验 scope 合法、consumer 必填、Web schema 不得混入 client。
- 回归：`tests/test_settings_scope_gate.py`、`tests/test_settings_e2e_consistency.py`。

## 2026-12-19 Stage B PR3：WinError 10013 出站被拦截原因码（WR-01-I1）

- `network_errors.REASON_OUTBOUND_BLOCKED="outbound_blocked"`：`_TEXT_RULES` 最前匹配
  `[winerror 10013]`/`winerror 10013`/`wsaeacces`，免被通用 `connection`/`权限` 规则吞掉；
  加入 `ALL_REASONS`、`download_reason` 同码，**不列入可重试白名单**。三语 `network.reason.*`
  文案为“出站被拦截，检查防火墙”。
- `task_reason.REASON_OUTBOUND_BLOCKED` 加入 `_KEYWORD_RULES` 最前与 `ALL_REASON_CODES`；
  `reason_message_key` 生成 `monitor_tasks.run_reason.outbound_blocked`，Web 三语 locale 同步补键。
- 回归：`tests/test_stageb_pr3_regressions.py`、`tests/test_task_history_partial.py`、
  `tests/unit/core/test_network_errors.py`。
## 2026-12-19 注释治理阶段 B A1a：core/config + core/db 分支意图注释

- 仅补 why 注释（无任何可执行语句/格式化/重排改动；逐文件 AST before==after）：覆盖 triage 最终判 A 的
  53 条（`core/db` + `core/config` 177 条候选中的 A 档）：配置迁移/密钥降级的安全代价、缓存/版本损坏
  默认值、迁移裸 except 的幂等范围与广义异常被吞风险、备份空串哨兵、校验和源码缺失回退、WAL 回退、
  迁移锁 30s 无心跳可能误删长迁移等；具体触发/正常路径/后果写在分支旁。
- 独立抽检：首轮 18 条 22.2% 泛泛/编造→打回；重写错误“新库”断言、不可达守卫理由、v69 自愈与阈值
  措辞后，二轮 18 条 5.56%，唯一 CG-0796 再改为如实披露无心跳风险；最终 4 条复核 4/4 属实、0% 泛泛/编造。
- 验证：相关 config/db/migration 测试 54 文件 **459 passed**；ruff check 0；AST 15 文件全等；
  A1a A 53/53 紧邻 why 注释。阶段 B 清单/报告基准 `origin/main @ 858d897f`。

## 2026-12-19 注释治理阶段 B B1：分支意图注释

- 范围：pilotstd/core（除已写 db/config），本轮给 **60 条 triage A** 补 why 注释（触发范围/正常路径为何不走/后果与代价）；不写 B/C，未改逻辑。
- 仅注释改动：逐文件 Python AST before==after；Web 仅新增/改 `//`；相关测试与独立抽检通过后合批。


## Win 收尾同步（2026-12-19）

- `core/db/_migration_lock.py`（+1 子模块）OS advisory 迁移锁：msvcrt/fcntl 持句柄，进程死亡内核释放；锁文件持久不 unlink，权限/打开异常按 timeout 失败，不再按 mtime 删锁。`core/config/migrate.py` 明文备份删除失败改为如实报残留路径和“需人工清理”；`core/config/defaults.py` 新增 `announcement.since_date` 默认空（仅配置默认，无 DB schema 变更）。

- **WG-05 Win本地通知兜底（v0.279+）**：`notification/manager.py send_event`仅当`_local_sink`存在且system无管理员时使用本地单owner投递；无本地sink的Web仍拒绝不绕过管理员权限、不建账号。`_dispatcher.py`仅在通知启用时投本地托盘，sink成功记`desktop/success`、异常记`desktop/failed+原因码`；通知关闭只走既有skipped不投托盘不写sent。


### 2026-12-30 合并后 CI 修复（注释同步）

- `pilotstd/core/db/_migration_checksum.py` 仅补充 G-064 意图注释（manifest 原始/标准化 checksum 优先返回的原因，避免冻结环境取不到源码或环境差异），无逻辑/行为变更；校验和语义与既有测试不变。

### 2027-01-02 GOV-12 时间工具与 fetch_failures 写入语义（显式 UTC）

- `pilotstd/core/time_utils.py` 新增 `iso_now_utc()`（秒级 UTC `+00:00`）；`iso_now()`/`parse_iso()`/`to_iso()` 语义不变。
- `fetch_failures` 三个写入点（服务端 persistence、Win 附件归档、Docker 后台解析）显式写 `created_at = iso_now_utc()`，不再依赖 SQLite `CURRENT_TIMESTAMP` 的 UTC naive；v73 历史误标修复脚本/回滚见 `docs/ops/repair-fetch-failure-timestamps.md`（生产未执行，DEP-02 待窗口）。

### 2027-01-02 GOV-09 通知构建语言与日期（C1–C6）

- `pilotstd/i18n/__init__.py` 新增 `build_language_scope(lang | None)`：显式语言作用域；`None` 沿用调用线程上下文（服务端语义不变）。
- `NotificationManager.set_build_language(lang)` 显式构建语言：`_build_message` 与聚合器（`aggregate_buffer._send_merged` 的摘要/事件格式化器）都在该语言作用域内输出，使 Win worker/定时器线程构建的通知也用 UI 语言（不再依赖 ContextVar 继承）。
- 构建器日期改用 `pilotstd.i18n.datetime_format`（仅可解析 ISO 本地化，失败/任意串原文回退）：C1 `_builders_validity`、C2 `_format_utils` 聚合（去掉 `[:16]` 截断）、C3 `_builders_defense`、C4 `_builders_system`、C5 `_builders_system_security`、C6 `_builders_batch`。历史 `notification_log.title/body` 明确为创建时快照、不重绘（契约见 `docs/architecture/notification-system.md` 第六节）。
