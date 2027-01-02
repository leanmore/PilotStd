# 08 · 当前边界与已知坑

> 这一份不是“待办清单”，而是**避免新人把现状当设计**。  
> 读完后你应该能判断：哪些现象是“设计如此”，哪些是“当前缺口”，哪些是“不能顺手修的历史包袱”。

---

## 一、快速表

| # | 现象 | 类型 | 影响 |
|---|---|---|---|
| 1 | Web 五段式下载件不进入归档 | 已修复（v0.171.0 部署） | 前端把下载成功项加入归档 items；后端重复策略待确认 |
| 2 | Docker monitor 只 scan + archive | 已修复（触发主链） | 去抖/锁 + auto_run；空目录清理保留 |
| 3 | Win watcher 落盘自动归档 | 已修复（2026-12-07） | 去抖后走既有 `archive_standards`；`watchdog.auto_archive=false` 退回只索引 |
| 4 | `standard_validity` 不是归档第一权威 | 设计边界 | 与 `file_index`/Query 可能不一致 |
| 5 | `standard_validity` 存在畸形键 | 历史数据缺陷 | 按表查询/搬移会漏 |
| 6 | Word 重解析使用空 scan.code_mapping | 实现缺陷 | TSG 等进入 `T 未知行业(T)` |
| 7 | 手动/一键下载任务不持久化 | 已修复（2026-11-07） | 任务落 `task_queue`；重启自动重试未完成，有次数上限 |
| 8 | 规范化只预览，归档忽略 `new_filename` | 已修复（2026-11-07） | 归档以预览名（`final_name`）为准；重名冲突走待确认 |
| 9 | 归档通知按“每次调用”发 | 已修复（2026-11-07） | 一次 auto_run 共用 batch_scope；零搬移仍发且正文完整 |
| 10 | DB 写存在 SELECT+INSERT 竞争 | 已修复（2026-11-07） | file_index 原子 UPSERT；validity 首次登记 INSERT OR IGNORE |
| 11 | monitor 懒加载 manager 无锁 | 已修（2026-11-11） | `get_scheduler()` / `docker.manager.get_manager()` 单例加锁 + `_mgr_lock` 双检；100 线程/`threading.Timer` 测试只 1 个 manager |
| 12 | `validity_check_queue` 表不存在 | 已修复（v75） | 队列建表 + 60s 消费；见 #12 详述 |
| 13 | `/api/auto` 未传 `root_path`（原缺陷，P2-09 已修） | 已修复（2026-11-10）；**2026-12-07 #10 补反代子路径** | `storage.inbox_dir`（默认 `/inbox`）传入；#10 追加 `X-Forwarded-Prefix`/`PILOTSTD_ROOT_PATH` → `scope["root_path"]`（只影响 URL，不进文件路径）与 Web `VITE_BASE_PATH`；见文末「反代子路径部署边界」 |
| 14 | 下载侧长期只有 `openstd_download`：非 GB 无适配器，采标 GB 受版权限制 | **2026-12-07 #11 起有第 2 出口**（重庆 DB50）；其余非 GB 仍无适配器 | GB → openstd；DB50/DB50/T → `cqis_download`（重庆平台全文 PDF）；采标 GB 仍按版权跳过；其它非 GB（AQ/HG/ASME…）仍"无下载适配器" |
| 15 | Web TaskView 没有“停止”按钮 | 已修复（Web B；Win A 不变） | `/task` 停止按钮；阶段间协作式停止 |
| 16 | 通知重试覆盖不均：钉钉企业卡片/飞书应用消息单次请求 | 已修复（2026-11-07） | 两条路径接入 `_with_retry`；429/5xx 退避重试 |
| 17 | 通知未读数与列表口径不一致 | 已修复（v0.171.0 + 管理员系统通知） | 普通用户按自身；管理员默认含系统通知；all=true 才是全部用户 |
| 18 | 通知日志按渠道各写一行，Web 铃铛直接展示导致同一事件重复 | 已修复（Web 展示层） | 铃铛按事件去重、角标按事件计数；日志页仍保留渠道明细；2026-11-10 补：铃铛按钮固定 2.5rem；2026-11-18 二次修复：真根因是顶栏 `v-show=isHovered` 在鼠标移入弹层后把铃铛隐藏，锚点变 0；已改为 Popover 打开期间顶栏保持显示（11-10 的“固定宽度”是假闭合，已更正） |
| 19 | 可信 IP 自动更新依赖浏览器，Docker 镜像未装 Playwright/Chromium | 已修复并部署（P1-10；2026-11-14 状态刷新） | 镜像内 `cloakbrowser==0.7.2` + `playwright==1.64.1`（构建期 import smoke），CloakBrowser 自带定制 Chromium；仍需 license key 和首次二进制下载 |
| 20 | 时效性检查只落状态，不落查询明细 | 已修复（v76 建表；2026-11-13 v0.182.0 部署，远程 schema 76） | `validity_check_log` 保存证据/来源/失败原因/结果 JSON；**当前只写不读**（生产/前端无 SELECT，仅测试读）→ 诊断出口将来走**只读 API**，不要直接查表；复审点：v0.19x 仍无读路径则评估降级为归档表（避免无读侧的表随 schema 演进无声长大） |
| 21 | 公告定时任务漏跑/晚发布公告可能漏抓 | 已修复（2026-11-07） | checkpoint 保留；定时多回看 7 天；超过 36 小时未成功抓取会在完成通知中告警 |
| 22 | v49 迁移会清空 `user_preferences` 真实偏好数据 | 历史数据缺陷（不修） | 仅影响 v48 及更早的库升级；受 P-106 约束不可修，见 #22 |
| 23 | Docker monitor 只处理**新文件事件**，启动时不扫 `/inbox` 存量 | 已修复并部署验证（2026-11-13 v0.182.0：826 文件首次补扫；2026-11-14 状态刷新） | 启动补扫 `_catch_up_existing`：按目录分批 + watermark；实测 22:34 重启后 `跳过 605 个旧文件` 未重复处理；见 #23 详述与 P3-16 |
| 24 | `file_index` 启动校验按"容器内路径是否存在"删除记录，挂载未就绪时可能整表清空 | 已加保护（2026-11-15）：缺失 ≥90% 且总行数 ≥50 时跳过删除并 WARNING | 事故：2026-11-11 21:41 远程启动时 `/standards` 未就绪，820 条全部被删（日志 `清理 820 条失效记录`），P2-11 的 TSG 证据随之丢失；见 [归因记录](../records/2026-11-15-p3-16-p2-11-attribution.md) 与 `tests/test_file_index_validation_guard.py` |
| 25 | 归档登记 `standard_validity` 时若 `logical_code` 为空，会拼出 `" 11-2020"` 这类畸形键 | 已修复（2026-11-15）：`build_standard_number` 空代号返回空串 → 归档从文件名补解析 → 仍无则跳过；`register_new_standard` 增加规范键守卫 | 根因与验证见 [归因记录](../records/2026-11-15-p3-16-p2-11-attribution.md) 五；回归 `tests/test_p211_root_cause.py` |
| 26 | **monitor 实时路径：旧目录正常、新目录不触发** | 已知限制（2026-11-15） | 572 文件写入既有目录 → 572 事件触发；12:29 后新建 TSG 目录（33 文件）→ 零触发（推断新目录未建 watch）。新目录投放必须 `docker compose restart` 走补扫（mtime>watermark）；旧目录可实时。修复见 A-44 |
| 27 | **通知内容颗粒度**（单标准逐条发 / 公告同义双发 / 每日空扫描 / 投递失败链式告警） | 已修复（2026-11-29，v0.222.0） | 批级汇总 1 条；公告 summary/complete 分工（complete 只发新增/异常）；`scan_empty` 默认抑制且留痕；投递失败按「渠道+错误类型」1 小时聚合 + 恢复通知。见 #9 详述 |
| 28 | **高价值通知 `body` 为空**（正文细节只在 blocks） | 已修复（2026-11-29，v0.232.0） | 10 类事件生产实测 body 100% 为空（日志/导出一片空白）；构建出口统一 `ensure_body` 从 blocks 生成 ≤6 行正文，落库出口兜底；颗粒度与防打扰概念在用户指南 §五 分开定义。见 #9 详述 |
| 29 | **投递失败 `error_msg` 含渠道凭据明文**（`notification_log.error_msg` 现存 `https://api.telegram.org/bot<token>/...`、webhook URL `key=`/`corpsecret=` 片段） | 已修复（2026-12-01，v0.242.0） | 落库/正文/应用日志出口统一经 `_redact.redact_secrets` 掩码 bot token / webhook key / corpsecret / access_token / Authorization；主机名/HTTP 码保留可排障；**已泄漏 token 需轮换（安全处置，用户决定时机）**；边界见文末「通知错误文本脱敏边界」 |
| 30 | **通知 `level` 未落库 / 有失败仍发 info / 标题无对象** | 已修复（2026-12-01，v0.242.0） | v79 给 `notification_log` 加 `level` 列并落真实业务级别；`archive_complete`/`normalize_complete`/`announcement_fetch_complete` 按失败语义升 warning/error（全失败 error）；标题带数量/对象。**历史 level 为迁移保守回填值，不可用于统计断言** |
| 31 | **历史通知数据口径不可回溯**（`level` 回填、`body` 空/含标题、`event_type` 类别化、`error_msg` 含凭据、`failed_items` 恒 unknown） | 已收口（2026-12-01，v0.245.0，C-01）：**不回填**，只声明口径 + API 只读 `level=` 筛选 | 历史 vs 新数据分界按**版本**（`level` v0.242/v79、`body` 非空 v0.232、正文契约 v0.240、真实 `event_type` v0.237、失败分类 v0.243、脱敏 v0.242）；字段级可信度矩阵 + 只读 SQL 示例见 [30 天证据附录 §11](../ops/2026-12-01-production-notification-30d-evidence.md)；历史行禁止导出 `error_msg`、不可按真实级别/失败类型统计 |
| 32 | **有效性报告重复 + 级别误报 + 快照语义混乱**（`validity_batch_report` 中间进度与终态同事件聚合，`aggregated_count=2` body 两份；正常"未知→现行"被标 ⚠️ 警告） | 已修复（2026-12-02，v0.254.0） | 删除"每 10 条变更"中间报告，一轮 1 条终态报告；级别按 N-02（无失败 info / 部分失败 warning / 全失败 error），`changed` 不再触发 warning；文案改"本轮"口径；`change_detail` 按标准号去重。见 #9 详述 |
| 33 | **扫描"无法识别"原因一律误报"文件格式无法识别"**（生产 804 文件/29 未识别中 PDF/DOC/DOCX 实为标准号识别失败） | 已修复（2026-12-02，v0.254.0） | 新增 `scan/filename_classifier.py` 纯函数：格式不支持 / 公告·文号 / 非标准资料 / 缺年份 / 标准号无法识别；`_scan.py` 两条路径共用，`failed_files` 仍只保留 path/reason。见 scan.md 同名章节 |
| 34 | **有效性变更明细缺标准名称**（`standard_validity` 无名称列；`_std_name` 只查公告表；L2 查询名被丢弃） | 已修复（2026-12-02，v0.254.0，迁移 v82） | 名称回退链 announcement → file_index → download_queue → standards → 本轮 L2；全空展示"（名称未获取）"；`standard_validity.std_name` 增列并四源保守回填（只填空不覆盖）；`check_standard()` L1/L2/L3 回传名称，`update_status()` 补写 |
| 35 | **名称回填队头饥饿**（`validity_name_backfill` 连续三轮 `processed=50, succeeded=0, skipped=50`；同一批查不到名称的行每轮重复处理，364 条空名行永远轮不到） | 已修复（2026-12-03，v0.261.0，迁移 v83） | `standard_validity` 增 `name_backfill_attempted_at`；两阶段轮转（未尝试优先 → attempted_at 最久优先重试），每条尝试都推进；任务历史严格守恒口径 + 新摘要格式。见第 35 条详述 |
| 36 | **名称回填 found=0 / `missing=50`**（v0.261.0 轮转已生效、每轮换批，但连续多轮补名 0；364 条空名不降） | 已修复（2026-12-04，v0.262.0） | 根因是 L2 入参编码：传去斜杠 `code`（`GBT`）+ 6 元组 ⇒ 检索词 `GBT 5293-1999` 匹配不到 `GB/T 5293-1999`。抽 `build_l2_query_item()`（`raw_code` 优先 + 7 元组），回填与 `_check_l2` 共用；**新增运维即时触发 API**。见第 36 条详述 |
| 37 | **手动触发名称回填「跑了但历史无 manual 行」**（v0.266.0 部署后 4 次触发均 `started=true`、空名下降，但 `task_execution_history` 无 manual 行） | **防御性保留（2026-12-06 复核：manual 行实际存在，根因未证实；不是已修缺陷）** | 写库失败兜底链：Database 缓存 → 独立连接直写 → 补偿 spool + ERROR（不再静默吞异常）；手动入口导入/调用失败也补 manual error 行。见下文「手动触发任务历史边界」 |
| 38 | **分部系列名称语义**（`GB/T 713-2023` 等基号查不到名称；禁止把 `GB/T 713.1` 的「第1部分…」名称写到基号行） | 已收口（2026-12-05，v0.267.0，迁移 v84） | 只允许有界 `.1` 语义候选 + 族名剥离 + `std_name_source='sub_part_inferred'` 标记；推不出族名不写并记 `sub_part_name_unresolvable`/`index_missing_part`。见下文「分部族名回填边界」 |
| 39 | **`standard_validity` 3 条无意义脏记录**（`" 19001-2020"`、`WORD 3503-2017`、`WORD 3543-2017`） | **已执行**（2026-12-06 09:37 生产 apply，v0.267.0 维护 op）：`planned_deletes=3`、`applied_rows=3`、`scanned=1196`、`clean=1193`；备份 `pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`；`audit_log_id=12668`；id 536/1626/1627 查无；复验 planned=0。见 `docs/ops/2026-12-06-nas-recovery-verification.md` §三、CHANGELOG | `standard_validity_dirty_cleanup` 维护 op：plan 列 `id/原值/模式/动作`，apply 只删计划行 + 自动备份 + 审计 + 单事务；不猜标准号。见维护操作模块文档与运行手册 |
| 40 | **反代/子路径部署时 API/静态资源/路由基址错误**（`baseURL:'/api'` 写死、FastAPI 无 `root_path`） | 已修复（2026-12-07，#10，未发版） | Web 由 `VITE_BASE_PATH` 构建基址 + `import.meta.env.BASE_URL` 派生 API/路由；后端读 `X-Forwarded-Prefix`/`PILOTSTD_ROOT_PATH` 写 `scope["root_path"]`（只影响 URL 生成）；`/api/auto` 的源目录仍是容器路径 `/inbox`。见文末「反代子路径部署边界」 |
| 41 | **非 GB 标准无下载出口**（`DB50` 地方标准全文 PDF） | 已落地 1 个真实可复现出口（2026-12-07，#11，未发版） | `pilotstd/download/adapters/cqis_download.py`：DB50/DB50/T → 重庆平台 `AttachmentUrl` PDF；能力判定走 `CODE_TO_DOWNLOAD_SITE` 代码兜底（能力表 seed 未新增行，schema 不变）。见文末「非 GB 下载出口边界」 |
| 42 | **`GB/T 713.7-2023` 文件去向未知**（`file_index` 无行） | **已确认在盘（2026-12-07）；当前索引状态待只读复核（DEP-05）** | NAS 库共享盘 `Y:\standards\GBT 713.7-2023 …不锈钢和耐热钢.pdf`，1,547,184 B、`%PDF`；`file_index` 无行属索引缺口（当时在库根，未归档/未索引）。12-14 归位 900 条清单不含该族且库根归 0，见文末与开放项台账 DEP-05 |

---

## 二、逐条说明

### 1. Web 五段式：下载件不进入归档（已修；2026-11-09 移除 10 条上限）

**原证据（修复前）**

- 原实现：`web/src/views/TaskView.vue` 的 `archiveItems` 只来自 scan.files + `normalizeResult`，`downloadResult` 只用于汇总；
- `docker/api/archive.py` 只接收请求体 `items[].source_path`，不读下载结果；
- 下载落 `get_library_root()`（Docker `/standards`）根目录，不写 `file_index`；
- `TaskView` 只对 `match_status==='exact'` 且非采标的结果发起下载，并用 `.slice(0, 10)` **最多 10 条**。

**已修**

- 下载结果中 `status=success` 且有 `saved_path` 的项，解析标准号后并入 `archiveItems`；按 `source_path` 去重，避免与扫描件重复；
- **2026-11-09（P0-01）**：移除 `.slice(0, 10)`。下载引擎自己按 `download.batch_size=10` 分批限流，**选择阶段截断**会让第 11 条起静默不下载；现在全部 exact 非采标项都交给 `postDownload`。
- 回归：`TaskView.test.ts` 新增“20 个 exact 项全部进入下载、归档 payload 21 条”用例；全量 `pnpm test` **355 passed**。

**影响（修复前）**

- 本次“一键处理”下载的文件留在 `/standards` 根目录；
- 不在分类目录、不在 `file_index`、不在 `standard_validity`；
- 只有用户之后再次手动扫描 `/standards` 并归档，才会被处理；
- 且一次只下载前 10 条，其余标准没有下载件可归档。

**不要误判**

- 这不是“Win 一键的问题”；Win 一键走 `auto_run_stream`，是闭环的（见 [`01-positioning.md`](01-positioning.md)）。
- 10 条上限不是“下载引擎的限流”；引擎的 `download.batch_size` 是分批节奏，不会丢弃余下任务。

**回滚**

- 还原 `TaskView.vue` 的下载选择块与新增测试；不影响后端归档接口。

---

### 2. Docker monitor：只 scan + archive（已修，改为触发主链）

**修复（2026-11-07）**

- `_on_file` 不再自己 `scan_directory + archive_standards`；
- 改为按父目录去抖/加锁，调用现有主链 `mgr.auto_run(source_root)`；
- 主链负责 scan/query/download/archive/兜底；
- manager 懒加载仍有 `_mgr_lock` 双检；
- 归档后调用 `_cleanup_empty_dirs(watch_path, source_root)`；
- 同一目录 10 秒内只触发一次，避免多文件事件重复跑主链；
- **2026-11-10（P1-05）**：启动时 `MonitorStats.load_today()` 从 `monitor_stats` 恢复当天 processed/success/failed，重启不再归零；DB 失败 warning 后保持 0，不阻断启动；
- 回归：`test_monitor_archive_e2e.py` + `test_monitor_cleanup.py` → 7 passed；`test_monitor.py` 含恢复/失败降级用例。

**历史证据（修复前）**

- `pilotstd/monitor/scheduler.py::_on_file`：`scan_directory(dirname(path))` → `archive_standards`；
- 没有 query/download/fallback/clean；
- 每个文件事件都扫描整个目录，重复处理明显。

**影响**

- 监控投放的文件可能：
  - 没有 `effect_status`（不查有效性）；
  - 不补下载；
  - 无标准号文件/跳过目录留在 Inbox；
  - 空目录不清理；
  - 每文件一条归档通知。

> **2026-11-10 U38 复测**：当前 `_on_file` 已调用 `auto_run`，`effect_status` 与 `organize_fallback` 都走主链（C22/C23 通过）；**空目录清理（C21）已于 2026-11-20 修复**：`_cleanup_empty_dirs` 不再对 `start==watch_root` 直接 `return 0`，改为清子树并沿父链向上收空祖先（遇非空即停、`watch_root` 本身保留）；同批修掉“只含 Thumbs.db 的目录永远清不掉”与 `remove_empty_dirs` 只清一层，`/api/clean-empty` 已同口径，见 `27` #88。

**不要误判**

- 不是“设计成轻量监控”；历史 commit 明确“归档从未实现”，后来才补归档（见 [`03-architecture.md`](03-architecture.md)）。
- Win 桌面不走这个 `_on_file`。

---

### 3. Win watcher：落盘后自动归档（2026-12-07 起；旧行为=只更新索引）

**证据**

- `pilotstd/ui/main_window/parts/_actions_ops.py`：`watchdog.enabled` 才 `mgr.start_watching()`；
- `pilotstd/scan/watcher.py::FileWatchHandler._handle_new_or_modified()`：哈希 → 解析 →
  `file_index.upsert()` → **去抖 timer（默认 2s）** → 门面注入的 `archive_callback`；
- 归档回调 = `pilotstd/manager/facade/_watch_archive.py::archive_watched_file()`：解析标准号 →
  计算目标路径（环终止：目标==源 / 目标已存在同内容 → 跳过）→ 既有归档入口
  `archive_standards([parsed], notify=False)`；失败/跳过逐条按 `outcome/reason_code/reason` 记日志；
- 开关：`watchdog.enabled`（默认 false，是否启动监听）与 `watchdog.auto_archive`（默认 true，
  false 时退回“只更新索引”旧行为）；新增配置键在 `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS` 单源；
- 归档移动本身会再发 watchdog 事件：目标路径等于源路径时**不再归档**（环终止判据由
  `OrganizerCore.target_path()` 与 organizer 同一 `FileMover` 实现提供）。

**影响**

- 开启后是“落盘即整理”（单文件归档不刷批次通知）；批量/手动归档仍走 UI 的 ArchiveWorker；
- 不要把 Win watcher 与 Docker monitor 混为一谈：Docker monitor 触发整条 `auto_run`（含查询/下载），
  Win watcher 只触发**归档**这一步（不会发起网络查询）。

---

### 4. `standard_validity` 不是归档第一权威

**证据**

- `effect_status` 来自 `QueryClassifier._write_back_results()`（`QueryResult.status`）；
- `archive_standards()` 只 `register_new_standard()` 写“未知”，不读 `standard_validity`；
- 归档目录由 `FileMover` 根据 `p.effect_status` 决定。

**影响**

- Query 说废止 → 归档进“过期作废”；
- `standard_validity` 可能仍是“未知”；
- `/api/stats` 看 `file_index`，`/api/export/standards` 看 `standard_validity`，两边可能不一致。

**如果要改**

- 先决定优先级（L2 实时 > 表历史 > L1 猜测）；
- 必须先修畸形键；
- 归档要同步写表或先查表，处理并发/唯一键。

---

### 5. `standard_validity` 的历史畸形键

**证据**

- 批次前备份：803 条中 709 条 `standard_number` 形如 `' 1234-2020'`（前导空格、缺代号）；
- 706 条可由 `file_index` 的 `(number, year)` 唯一还原；
- 历史来源与 `c4b7d861`（前端归档漏传 `logical_code` 导致 `未知行业()`）相关；迁移脚本只修 `file_index`，未修 `standard_validity`。

**影响**

- 按 `standard_number` 精确匹配会漏；
- 不要默认“表里都是规范键”。

**如果要修**

- 先 dry-run 统计：唯一可还原/歧义/无匹配；
- 备份后再更新；
- 处理与正确键的重复合并；
- 详细方案见 [`12-data-repair-plan.md`](12-data-repair-plan.md)（仅方案，未执行）。

---

### 6. Word 重解析：空 scan.code_mapping → `T 未知行业(T)`

**证据**

- `pilotstd/manager/organize/organizer.py:41`：
  `StandardParser(self._cfg.get("scan.code_mapping", {}))`；
- `_organize_word_item()` 用这个解析器重解析 `.doc/.docx`；
- `_exact_match_group()` 对 `TSG 3001-2009` 匹配成 `T/SG`；
- `get_folder_name("T/SG")` → base `T` → `T 未知行业(T)`；
- 只有 Word 分支重解析，PDF 走扫描器解析器，通常进 `TSG` 目录。

**影响**

- TSG 等 Word 文件目录错误；
- `file_index.logical_code` 写 `T/SG`；
- `standard_validity` 写 `T/SG ...`，与 `TSG ...` 形成第三套身份。

**如果要修**

- 用 `build_code_mapping()` 构造 `_std_parser`，或直接用主流程 `p` 的 `logical_code/number/year`；
- 保留“无标准号 Word → 镜像”行为；
- 现有 `TestOrganizeWordItem` 用例需要同步调整。

---

### 7. 手动/一键下载任务不持久化

**证据**

- `DownloadTask` 是内存 dataclass（`pilotstd/download/models.py`）；
- `DownloadEngine.download_batch()` 返回后任务结束；
- `task_queue` 有 `DOWNLOAD` 类型但没有真实 handler；
- 只有 `favorite_downloads` 是持久化状态机。

**影响**

- 重启/崩溃丢失未完成下载；
- 不会自动重试（收藏链除外）；
- `.part` 只会被清理，不续传。

**已做（2026-11-07，下载任务 + Web 管道）**

- 下载任务落 `task_queue`（task_type=download），状态/重试次数/错误可查；
- 服务启动后自动重试未完成下载，超过 `max_retries` 保持 failed；
- Web 五段式另有阶段级续跑（见下）；
- 下载引擎本身仍不做 HTTP 断点续传。

- Web 五段式增加“服务重启 → interrupted → 阶段级继续”：
  - 后端启动把 running/stopping 标为 interrupted；
  - `/task` 显示“继续任务”，从最后一次完整阶段继续；
  - 不自动续跑半阶段。
- 这不等于下载任务持久化：`DownloadTask` 仍是内存对象，见上面原证据。

**如果要修下载任务**

- 新增下载任务表或复用 `task_queue` + 注册 handler；
- 定义 `pending/running/failed/retry/abandoned`；
- 幂等，避免重启后重复下载/归档。

---

### 8. 规范化：预览，不是文件操作

**证据**

- `normalize_files_stream()` 只计算 `normalized/folder`，不 `safe_move`、不写 `file_index`；
- Web `postArchive()` 不使用 `new_filename`；`docker/api/archive.py` 也没有该字段；
- Win `NormalizeWorker` 只更新表格，`on_save_to_folder()` 才归档；
- CLI `normalize` 明确“不移动”。

**影响**

- 用户可能以为“规范化”已经改名；
- 预览与最终归档可能漂移（入口字段不同）。

**如果要改**

- 把规范化降级为可选预览，而不是主链强制步骤；
- 或让归档显式使用预览结果（需要处理冲突/一致性）。

---

### 18. 通知铃铛按渠道重复展示（已修）

**原因**

- `notification_log` 是**每渠道一行**（Web/企微/钉钉/飞书/Telegram），便于排查投递；
- 铃铛 `GET /api/notification/logs` 不做去重，直接按行展示；
- 同一事件启用两个渠道时，铃铛出现两条，角标也按渠道计数。

**修复（2026-11-07，Web 展示层）**

- 铃铛按 `event_type + standard_number + sent_at + title + body` 去重；
- 角标按去重后事件计数；
- 点击一条时，把同事件的其他渠道副本一起标记已读；
- 日志页仍保留每渠道明细，不影响诊断。

### 19. 可信 IP 自动更新缺浏览器（部分修复）

**原因**

- `pilotstd/wechat_ip/browser.py` 优先 CloakBrowser，回退 Playwright；
- `docker/requirements-docker.txt` 没有 `playwright`，Dockerfile 也没安装 Chromium；
- 因此 Docker 内 `WechatIPUpdater` 启动必失败；
- 原 `run_check` 只捕获 `BrowserError`，ImportError 等异常只进后台线程日志，用户看不到。

**已修（2026-11-07）**

- `run_check` 捕获所有异常，写回 `error` 并发失败通知；
- 状态页不再用空 URL 校验 Cookie，避免误报“Cookie 失效”；
- 定时读取 Cookie 不再回退到公开默认密钥。

**A1 方案（2026-11-07 已接入）**

- Docker 依赖加入 `cloakbrowser==0.7.1`；它自带定制 Chromium，不再需要原版 Chromium；
- Dockerfile 安装 `playwright install-deps chromium` 与中文字体；
- `CLOAKBROWSER_LICENSE_KEY` 通过 compose/.env 注入；
- 定制 Chromium 缓存放 `/app/data/cloakbrowser`（随 `./data` 卷持久化）；
- 容器启动时用 `python -m cloakbrowser install` 预装内核，`binary_info()` 判断是否可执行；
- `WechatIPUpdater` 使用 `launch_persistent_context` 保持企业微信登录态；
- 首次启动下载约 200MB 定制 Chromium，离线/无 key 时会失败并通知。

### 9. 通知聚合的现状

**证据**

- `archive_standards()` 每次调用都 `ensure_batch_key("arch")`，不同调用不同批次键；
- 归档即使 `moved=0` 也发 `archive_complete`；
- 企微卡片无 `card_action` 时可能 42045，降级文本；
- Telegram 429 常见。

**影响**

- 大批量时可能每文件一条通知；
- 聚合器对 `scan_complete`/`standard_first_registered` 有效，对归档不一定；
- 通知日志里大量 `failed`/`429`。

**已改（2026-11-07）**

- `moved=0` 仍发 `archive_complete`；正文包含 count/skip/fail/dirs，不再只有标题；
- `archive_standards` payload 增加 total/skipped_exists/failed；
- `notification_log.body` 对归档事件不再为空。
- **刻意不抑制零计数**：用户要求零搬移也要可追踪；
- 一次 `auto_run` 在 `batch_scope("imp")` 内完成 scan/query/download/archive，归档复用同一批次键；
- 批量通知收敛为一条管道汇总 + 必要的归档正文，不再按文件逐条发。

**如果要改**

- 监控/批处理共用一个批次键；
- 渠道层做全局限流/重试；
- 企微无卡片动作时直接文本。

**已改（2026-11-29，v0.222.0 · 通知内容颗粒度 P0/P1）**

近 7 日生产审计（`docs/ops/2026-11-29-notification-granularity-audit.md`，PR #76）实测：
`archive_complete`/`standard_first_registered` 10 分钟内各 10 条、公告 complete/summary 成对双发、
`scan_empty` 每日 1 条、投递失败链式告警 3 条。已按"**发送源头按批收敛**"修复（复用既有聚合/汇总，
不新造机制）：

- **批级汇总**：批量下载链的逐条归档传 `notify=False`，一次运行只在收尾发 1 条
  `batch_download_complete`；`standard_first_registered` 由每标准一条改为每批一条（`standards` 列表）；
  `archive_complete` 一批一条，正文补本批总数/成功/失败/失败号 top3/耗时（≤6 行）。
  **单条归档/手动路径仍逐条发**（真正的单事件不牺牲）。
- **公告分工**：`announce_fetch_summary` 带逐站计数；`announcement_fetch_complete` 只在
  **有新增公告或有失败站点** 时发，正文列新增标题（≤10）与异常站点；无新增无失败**不发**。
- **空扫描降噪**：`notification.suppress_nochange` 默认 `True`（部分取代 D-38），`scan_empty` 与
  "0 新增且 0 失败"的公告检查默认不再逐条推；抑制时写 info 日志留痕，用户可在配置里关掉恢复。
- **告警闭环**：`notification_delivery_failed` 按「渠道 + 错误类型（network/auth/rate_limit/other）」
  1 小时窗口聚合、正文带失败计数；恢复后发 **1 条** `notification_delivery_recovered`
  （告警期失败数 + 中断时长；一次告警配一条）。投递失败告警自身仍不计入健康度（不回环）。
- 契约：`tests/test_notification_granularity.py`、`tests/announce/test_notifier.py`、
  `tests/test_delivery_health.py`；决策记录 D-60。

**已改（2026-11-29，v0.232.0 · 通知正文颗粒度补全，边界 #28）**

上一批（v0.222.0）把"条数"压下来了，但生产 v0.227 只读复核发现**正文仍是空的**：
近 7 天 `notification_log` 按事件统计 `body=''`：`announce_fetch_summary` 16/16、
`announcement_fetch_complete` 16/16、`scan_empty` 14/14、`notification_delivery_failed` 3/3、
`auto_backup` 2/2、`scan_complete` 2/2、`batch_download_complete` 2/4（`archive_complete` 0/20 是已显式
设置 body 的好例子）。根因：52 个构建器中只有 3 个填 `body`，其余细节只在 `blocks`，而通知日志/导出与
body-fallback 渠道读 `msg.body` ⇒ 用户只看到标题。

- **统一 helper 而非逐改构建器**：`renderer_base.text_body/truncate_body/ensure_body`；
  构建出口 `manager._build_message()` 统一补正文（含兜底构建器），落库出口
  `NotificationOps.log()` 在 body 空时渲染回退（≤2000 字符）。
- **概念分开落文档**：颗粒度＝正文信息量（对象/计数/结果/失败明细/时间窗口），
  防打扰＝同质重复条数（`notification.suppress_nochange`/批级汇总/投递失败窗口聚合）；
  静默只影响"是否发"，聚合后的那一条仍须细节完整。用户口径见 `docs/reference/notification-user-guide.md` §五。
- **聚合不吞摘要**：`aggregate_buffer._build_summary()` 多条路径改用条目 body 首行（原先渲染首行是标题，
  合并后 counts 全丢）；完整 blocks 仍全量合并，失败明细不丢。
- 契约：`tests/test_notification_body_granularity.py`（14 事件表驱动 + 静默/聚合不损颗粒度 + 落库回退）。

**已改（2026-11-30，v0.233.0 · 公告聚合文案按口径分行 + 日志摘要列，边界 #28 续）**

生产企微实证：公告检查 + 逐站汇总的日常桶聚合后是
`公告检查完成 / 日常汇总：2 条通知 / 成功 2 · 警告 0 · 失败 0 / • 来源：手动 / • 总计: 0`。
"2 条通知"＝聚合条数、"总计 0"＝公告新增数，两套口径混排且无标签，被读成"总量 0"。

- **摘要分行**：`format_daily_aggregated` 删除头行 `日常汇总：N 条通知`，第 1 行改为
  `通知投递：成功 X · 警告 Y · 失败 Z`；公告族条目折叠成**一行** `公告抓取：新增 N 条`；
  其余条目仍按"非 info 优先"逐条列首行。逐站/分类明细不丢（blocks 全量合并）。
- **构建器模板**：`announcement_check_complete` 来源并入标题、正文 `公告抓取：新增 N 条` + 分类行；
  `announce_fetch_summary` 的 `总计: N` 改为 `公告抓取：新增 N 条`。
- **Web 通知日志**：列表新增「内容摘要」列（body 首个非空行 ≤40 字符 + 省略号，悬浮看全文，
  空正文显示 `—`）；详情弹窗仍展示完整正文。
- 契约：`tests/test_notification_granularity.py`、`tests/test_notification_body_granularity.py`、
  `web/src/views/NotificationLogsView.test.ts`。

**已改（2026-12-02，v0.254.0 · 有效性/扫描通知颗粒度 + 名称缺口，边界 #32~#34）**

生产复核了两条用户质疑的 Web 通知，定位为三个真实缺陷（证据 `notification_log` id=5368/5370
与 scan_complete 804/757/29）：

- **有效性报告重复**：`_validity_pipeline._apply_validity_result` 每累计 10 条变更就发一次
  `validity_batch_report`，与轮次终态报告**同 event_type**，聚合器拼接两条 body
  （`aggregated_count=2`）→ 后一份重复前一份全部变更。已**删除中间进度通知**，一轮只发 1 条；
  进度由系统日志（每批 info）+ 任务中心承担（长检查的可观测替代，见 `27` 遗留风险）。
- **级别误报**：旧实现 `level = warning if (changed>0 or failed>0)`，把"未知→现行/即将实施"的
  正常状态变化标成 ⚠️ 警告。按 N-02 失败语义改为：`failed==0 → info`、部分失败 `warning`、
  全部失败 `error`；标题按失败数参数化，无失败使用中性标题；`changed` 不参与级别判定。
- **快照语义**：文案由"检查总数"改为"本轮检查/本轮变更"，避免把轮次数字误读为库内快照总量。
- **明细去重与名称**：`change_detail` 按标准号去重并保留顺序；名称回退链见 #34。
- **扫描原因**：`scan_complete` 的 `failed_files[].reason` 不再一律"文件格式无法识别"，
  按 `scan/filename_classifier.py` 分类（详见 `docs/architecture/modules/scan.md`）。
- 契约：`tests/test_validity_notification_granularity.py`、`tests/test_scan_failure_classifier.py`、
  `tests/test_migrate_v82_validity_std_name.py`。

---

### 10. DB 写竞争（已修复）

**修复（2026-11-07）**

- `FileIndexRepository.upsert()` 改为单条 `INSERT ... ON CONFLICT(file_path) DO UPDATE`，不再 SELECT+INSERT；
- `register_new_standard()` 改为单条 `INSERT OR IGNORE ... WHERE NOT EXISTS`，用 `rowcount` 判断是否首次登记；
- 并发扫描/归档/首次登记不会再撞唯一键；
- 回归：`tests/test_file_index_full.py` 75 passed；`test_validity_checker*.py` 87 passed。

**原证据**

- `register_new_standard()`：SELECT → INSERT；
- `FileIndexRepository.upsert()`：SELECT → INSERT/UPDATE；
- 并发归档会 `UNIQUE constraint failed`。

**影响**

- 日志大量 `SQL执行失败`；
- 个别文件已搬走但统计 `failed`。

**如果要修**

- `INSERT OR IGNORE` / `ON CONFLICT DO UPDATE`；
- 用 `rowcount` 判断是否首次；
- 保留错误日志。

---

### 11. monitor 懒加载 manager 无锁

**证据**

- `pilotstd/monitor/scheduler.py::_on_file`：
  `if self._mgr is None: self._mgr = StandardManager()`；
- 多个 Timer 线程同时进入；
- 可能出现多个 `StandardManager` 实例、多次 `file_index` 启动校验。

**影响**

- 资源浪费；
- 配置/DB 连接/校验线程重复；
- 日志里多次 `已加载 Fernet Key` / `file_index 启动校验`。

**如果要修**

- `start()` 时注入/构造唯一 manager；
- 加锁 + double-check；
- 或由 `docker/manager.py` 单例注入。

---

### 12. `validity_check_queue` 表不存在（已修，v75）

**原证据**

- `pilotstd/manager/validity_service.py` 是唯一引用：
  `INSERT OR IGNORE INTO validity_check_queue ...`；
- 代码库中没有建表迁移/DDL；
- 异常被逐条吞掉，接口返回 `ok=True, enqueued=0`（假成功）；
- 即使补表，也没有消费者。

**修复（v75）**

- 迁移 `_migrate_v75_validity_queue.py` 建表 + 索引；
- `ValidityService.process_pending()` 消费 pending：
  - `file_index` 路径 → 标准号；
  - 调 `ValidityChecker.check_standard()`；
  - 写回 success/failed/error；
- 调度器每 60 秒 drain，启动时补跑；
- 前端文案改为“已加入队列，后台检查中”。

**仍需验证**

- 部署 v0.172+ 后跑一次选中文件检查；
- 观察 `validity_check_queue` 的 pending/success/failed 数量。

---

### 13. `/api/auto` 未传 `root_path`

**证据**

- `docker/api/auto.py` 调 `mgr.auto_run()`；
- `auto_run(root_path, ...)` 要求 `root_path`；
- Web 实际走 `TaskView` 五段式，不走该端点。

**影响**

- 该端点按当前签名不可用；
- 不要把它当成 Web 一键的真实入口。

---

### 14. 下载只有 `openstd_download`：非 GB 无适配器，采标 GB 受版权限制

**证据**

- `pilotstd/download/adapters/` 只有 `openstd_download.py` 一个实现；
- `DownloadEngine._find_adapter()` 对 GB 类强制兜到 `openstd_download`，非 GB 走 `can_handle` 后通常返回“无下载适配器”；
- `openstd_download.can_handle()` 只认 `source_site == "openstd_download"`；
- 全库有 21 个**查询**适配器，但下载侧仍只有 1 个。

**影响**

- 21 个查询站点都可以“答出”某条标准，但只有 GB 类能真正下载；
- 非 GB（HG/SH/NB/ISO/ASME 等）即使查询到全文入口，也不会自动下载；
- **GB 类里的“采标”标准**（采用 ISO/IEC 等）会被 openstd 的“采”标记拦截，按版权限制跳过；
- “查询有结果”不等于“能下载”，排查时要分开看。

**预期 vs 缺口**

- **预期**：非 GB 没有下载适配器；采标 GB 受版权限制不提供全文，这是已知设计边界；
- **缺口**：如果业务希望这些标准也能自动获取，需要新增合法来源/授权适配器，不能靠重试或改 openstd 适配器解决。

**不要误判**

- 这不是“下载失败”，是“没有对应下载适配器”；
- 不要因为 `source_site` 是 `cssn`/`hbba` 就认为下载会失败——GB 类会按标准性质兜到 openstd。

**如果要扩展**

- 新增下载适配器，并在 `_find_adapter()` 里按标准性质/站点映射；
- 需要单站点实测 hcno/端点/验证码/版权闸，不能只按查询站点名猜。

---

### 15. Web TaskView 没有“停止”按钮（已修，Web B）

**修复（2026-11-07）**

- `/task` 增加停止按钮；
- 后端 `pipeline_runs` 状态：`running → stopping → stopped`；
- 前端在 scan/query/download/normalize/archive 每个阶段边界检查停止标记；
- 当前阶段跑完后停止，不硬杀线程；
- Win 端仍为 A：只停 UI 等待，不杀 worker。

**原证据**

- `web/src/views/TaskView.vue` 只有“开始”按钮（`:loading="running"`）；
- `onBeforeUnmount(() => { stopPolling() })` 只清前端轮询；
- 没有调用后端取消接口；
- 后端 `pipeline_runs` 仍继续跑；
- `resolveActiveRun()` 只在 `running/pending` 时恢复；`completed/failed` 会清掉 `task_active_run`，重进页面看不到结果；
- 轮询连续失败 3 次就 `stopPolling()`，不会自动重连。

**影响**

- 用户离开页面/刷新后，后端任务可能继续；
- `runPipeline()` 没有 `if (running) return` 的显式重入保护，重复触发是否被 Button loading 拦住取决于组件行为；
- 只能等任务结束，不能主动停；
- 任务在离开期间完成/失败，回来时结果可能已不可见；
- 网络抖动一次持续 6 秒，前端就停止同步。

**不要误判**

- 这不是“前端卡住”；前端只是不再轮询；
- Win 端有协作式中断（`check_stop` → `WorkerAborted`），Web 目前没有对应能力。

**如果要修**

- 需要后端提供取消端点 + `pipeline_runs` 状态机加 `cancelled`；
- 前端加停止按钮、取消后恢复状态；
- 要处理“已发出的归档/下载请求无法回滚”的边界。

---

### 16. 通知重试覆盖不均：钉钉企业卡片/飞书应用消息单次请求（已修）

**修复（2026-11-07）**

- 钉钉企业卡片拆出 `_post_card_once`，`_send_card` 接 `_with_retry`；
- 飞书应用消息拆出 `_post_app_message_once`，`_post_app_message` 接 `_with_retry`；
- 429/5xx/网络类异常退避重试；非重试错误不放大；
- 钉钉“创建成功但投递失败”重试可能重复建卡，属“不丢消息”的取舍，已注释说明。

**原证据**

- `channels/base.py::_with_retry` 是统一重试基座（3 次、2/4s、retry-after 优先）；
- 企微应用/文本、钉钉 Webhook、飞书 Webhook、Telegram 都接入了；
- 但：
  - `DingTalkChannel.send()` 企业形态直接 `_send_card()`，内部是 `requests.post`，没有 `_with_retry`；
  - `FeishuChannel.send()` 应用形态直接 `_send_app()` → `_post_app_message()`，也是单次请求。
- 这两条路径遇到 429/5xx/网络抖动不会重试。

**影响**

- “四家统一重试”只对 Webhook/文本路径成立；
- 企业应用/卡片形态的失败率会高于预期；
- 排查时不能只看“渠道基座有重试”就认为所有形态都覆盖。

**如果要修**

- 把 `_send_card` / `_post_app_message` 改成返回 `(ok, retryable)` 的 attempt 函数，再套 `_with_retry`；
- 补企业形态的 429/5xx 测试；
- 注意卡片创建是“创建 + 投递”两步，重试要避免重复建卡。

---

### 17. 通知未读数与列表口径不一致

**证据（2026-11-07 实测）**

| 接口 | 结果 |
|---|---|
| `/api/notification/logs`（当前用户） | total **578** |
| `/api/notification/logs?is_read=false`（当前用户） | total **7** |
| `/api/notification/unread-count` | **1441** |

代码原因：

- `get_logs()` 带 `user_id` 过滤；
- `get_unread_count()` 不带 `user_id`，直接 `COUNT(*) WHERE is_read=0`；
- `mark_logs_read(ids=[])` 更新 `notification_log` 全表，不按用户。

**已修（2026-11-07 代码；v0.171.0 起随镜像发布）**

- `get_unread_count(user_id)` / `mark_logs_read(..., user_id)` 已按用户过滤；
- API 的 `/api/notification/unread-count` 与 `/api/notification/read` 都传当前用户；
- 单条已读先校验归属，不能借 id 标记别人的日志；
- 回归：`tests/test_notification_unread_isolation.py` + `test_notification_manager.py` + `test_notification_logs_user_isolation.py` + `test_notification_api.py` → **57 passed**。

**影响**

- 未读 badge 可能大于列表总数；
- “全部已读”会清掉其他用户的未读；
- Web 页面显示与通知消息统计容易互相矛盾。

**如果要修**

- `get_unread_count(user_id)` 按用户过滤；
- `mark_logs_read` 按用户/按权限更新；
- 统一列表、未读数、全部已读的 WHERE 口径；
- 补多用户测试。

### 22. v49 迁移会清空 `user_preferences` 的真实偏好数据（历史缺陷，不修）

**证据（U34-D 查证，2026-11-08）**

- `docs/DECISIONS.md` 中 `v49` / `user_preferences` **零命中**——没有「有意重置」的决策记录；
- `git log -S "DROP TABLE IF EXISTS user_preferences"` 指向 `24d26075`（`refactor: 用户偏好系统全链路重构 (v49)`），commit message 只写「修正列名」；
- **v22 最早建表语句**（`a11a23c7:pilotstd/core/db.py:663`）就是
  `user_id / preference_key / preference_value / updated_at + UNIQUE`，与 v49「新结构」**完全相同**
  ——docstring 说的「旧列名 key/value」在仓库历史中**从未存在**。

**影响**

- `_migrate_v49_rebuild_user_preferences` 的 `DROP TABLE IF EXISTS user_preferences; CREATE TABLE user_preferences(...)`
  会清空真实用户偏好；
- 启动补偿 `docker/app.py::_migrate_user_settings_to_preferences` 只搬 `user_settings` 的 JSON，**救不回 KV 表**；
- 受影响的写入方：`docker/api/user.py`、`pilotstd/manager/user_service.py`、
  `pilotstd/core/config/service.py`、`docker/api/auth_register.py`。

**为什么不修**

- 受 **P-106** 约束：改 `_migrate_v49` 源码 = 改 checksum
  （`pilotstd/core/db/_migration_checksum.py::verify_migration_checksums` 用 `inspect.getsource` 计算）
  = **所有已跑过 v49 的库启动即抛 `DatabaseError`**；
- 实际影响面是「停在 v48 且手里有真实 KV 偏好的库」；v49 发布已近 3 个月，这种库基本不存在
  → 修复收益远小于「让所有现存库起不来」的代价。

**替代方案（均未采用）**

- **新增 v77 迁移**：救不回已被 v49 丢掉的数据，且需单独评估（新建迁移文件 + 发布窗口）；
- **受控重录 checksum**：给 P-106 开后门，不采用。

**触发条件**

若有人报告「升级后偏好丢失」：人工从升级前备份恢复；届时再评估是否新增 v77。

**关联**

- `docs/technical-debt.md` P-106（迁移源码不可变）
- 测试锚点：`tests/test_migrate_v49_user_preferences.py`（只锁结构契约，不锁数据保留）

---

### 23. Docker monitor 不扫启动存量（已修复并部署验证，2026-11-13 v0.182.0）

**判定（2026-11-13，只读代码 + 远程观察 → 用户授权方案 B）**

- **修复前代码事实 = A（设计如此：纯事件驱动）**：
  - `pilotstd/monitor/scheduler.py` `_run()` 只做 `observer.schedule/start` + sleep 轮询，**没有对 `watch_path` 的任何遍历**；
  - `pilotstd/monitor/handler.py` 只实现 `on_created` / `on_modified` / `on_moved`；
  - `docker/app.py` lifespan 只调 `monitor_service.start_scheduler()`；`docker/entrypoint.sh` 无扫描动作。
- **产品语义 = B（与用户期望不符）**：远程 `/inbox` 825 文档 / 62 目录，`processed_today=0`；部署前放入的文件无事件 → 永远滞留；`last_processed` 原名存实亡（硬编码空串）。
- 结论：不是 C（不存在"扫描了但没处理"的代码路径）。

**已实现（用户 2026-11-13 授权「默认开 + watermark」）**

1. `FileMonitorScheduler._run()` 在 `observer.start()` 后起 daemon 线程 `_catch_up_existing(stop_event)`：
   - 按 `recursive` 遍历 `watch_path`，复用 `StandardFileHandler._should_handle(path, cfg=...)` 过滤（一次取配置，不逐文件查库）；
   - 按**父目录**分组，祖先目录折叠后代（`auto_run(dir)` 会递归扫子目录），每批一次 `_on_file(该目录首个文件)`；目录间 1s 间隔，`stop()` 可立即打断；
   - **根目录散件单独成批且排在最后**：若 `watch_path` 根下直接有文件，不能把它和子目录折叠（否则 `auto_run(watch_path)` 会把全部文件塞进一个超大批次——2026-11-13 远程实测：根下 3 个散件 + 62 个子目录只生成 1 批）；
   - 被打断时**不推进 watermark**（下次重扫安全）。
2. 启动补扫开关写入默认配置（默认开启）；只在监控启用且自动归档为真时执行（历史键名已随实现迁移移除）。
3. watermark 存 `cache_config` 的 `monitor_state.catchup_watermark`（不新增表）：值 = 本次补扫**开始时间**（epoch 秒）；`0` ⇒ 首次全处理；补扫期间新增的文件下次仍会处理。
4. `last_processed` 实装：`monitor_state.last_processed` 落库，`_on_file` 每批更新，`get_status()` 返回真实路径。
5. 测试：`tests/integration/test_monitor_catchup_e2e.py` 6 例（启动前放文件→归档、祖先折叠、watermark、禁用、stop 打断、last_processed）；本地 825 文件压测 `scripts/stress_monitor_catchup.py`。

**本地 825 文件压测（真 parse/搬文件/写 file_index）**：62 批、825 搬移、解析失败 0、UNIQUE 0、locked 0、inbox 剩余文件 0、剩余空目录 0。  
**远程真实批量（2026-11-13，v0.182.0）**：826 文件/62 目录，首次启动补扫日志原值 `scan=809, query_found=796, download_success=0, organize_moved=204, organize_failed=0, fallback_mirrored=43`（**成功 204 / 失败 0 / 兜底 43 / 解析失败 2，去重 9**）；inbox 826→606（604 条 `chain_exhausted` 待确认）；空目录 62→25；UNIQUE/locked/多 manager 均 0。22:34 重启后 `启动补扫: 无待处理文件（watermark=…，跳过 605）` —— watermark 防重生效。因根目录 3 个散件被折叠，本轮只生成 **1 个超大批次**（已修 `2e031a49`：子目录在前、根散件最后单独一批）。"全部归档"未达成的主因是**批量查询把站点链打空（604/809 chain_exhausted，站点限流/无结果）**，不是 monitor 没处理。

**关联**：P3-16、`tests/integration/test_monitor_archive_e2e.py`、`docs/onboarding/02-file-journey.md` / `03-architecture.md` / `06-runtime-ops.md`。

---

## 三、新人处理原则

1. **先判断类型**：设计边界 / 当前缺口 / 历史数据缺陷；
2. **不要顺手修**：这些问题大多跨前端/API/DB/测试，需方案批准；
3. **先看证据**：日志、代码、测试、备份数据；
4. **修复前先写失败测试**；
5. **修完更新本文件**：把已修复项移除/标注。

---

## 四、自检

1. Web 下载件为什么留在 `/standards` 根？
2. Docker monitor 和 Win watcher 分别做什么？
3. `standard_validity` 为什么不是归档第一权威？
4. TSG Word 为什么进 `T 未知行业(T)`？
5. 手动下载任务重启后会怎样？
6. 规范化会不会移动文件？
7. 哪些问题不能“顺手修”，为什么？

参考答案见 [`10-assessment.md`](10-assessment.md)。

## 27. 隔离目录必须在 monitor watch 根之外（2026-11-16）

`/inbox/_quarantine` 在 `/inbox` 递归 watch 内，移入会被实时二次处理（11-15 实测 183/216 被重跑）。
统一用 `/app/data/_quarantine`（`./data:/app/data` 持久化卷）；`/data` 是容器临时层，重启会丢（11-16 已发生：33 个隔离文件丢失，见 27 #58）。

## 28. 设计令牌门禁只拦新增：B 类 115 条仍在基线内（2026-11-21）

- **A 类 = 0**：值可映射到已定义令牌的硬编码已全部替换（979 条，分 6 次提交）；G-055 对**新增** A 类当场红灯。
- **B 类 115 条仍是字面量** = 113 条带 `TODO: [Design Debt]` + 2 条内联白名单（`PendingView.vue:90`、`SystemResources.vue:49`；HTML 属性里插 `/* */` 会让样式失效）。它们不是"忘了改"，而是**仓内暂无对应令牌**（on-primary / overlay / 阴影组合 / 布局尺寸等）。
- **C 类 628 条按策略排除**：PrimeVue `RETAINED`、SVG 图表、`var()` fallback、布局尺寸 / 相对单位 / 计算值等。
- **`no-literal` 177 条**（`0/auto/none/transparent`）是策略性排除；若收紧口径，G-055 会一次性报大量 `[STALE]`（已登记 V-19）。
- **不要顺手改**：① 不要为那 2 条内联高度新增 class（属模板结构变更，需单独 PR）；② 不要改 `--warning` 去"修" DT-12（浅色底 2.15:1 的状态圆点）——那是令牌取值决策，要过四主题对比度契约；③ 改令牌取值会同时影响替换后的 979 处引用。

### 29. 通知渠道配置的空白字符容错（2026-11-22）

- 通知渠道（企微/飞书/Telegram）的配置项来自人工填表，可能带前导/尾随空格。
- 客户端构造函数统一 `strip()`（`clients.py`：wecom 的 `corpid/corpsecret/agentid`、feishu 的 `app_id/app_secret/chat_id`），
  避免空格拼进 OAuth/菜单 URL 触发 500。
- 数据库里保存的原始值不会因此改变：**运维修复仍应清理配置本身**（本次生产 `agentid` 即带前导空格）。

### 30. DS 阶段三完成后的边界（2026-11-22）

模块一/二/三全部交付后，以下边界仍需知晓，**不要误以为"DS 已全覆盖"**：

- **`bare` 不是绕过门禁的手段**：`AppButton` / `AppInput` / `AppTable` / `AppCard` 的 `bare`、
  `PageContainer` 的 `flush`/`padded` 都是「结构性逃生舱」—— 仍必须走 DS 组件，只是视觉归宿主。
  新增结构性控件时先问"是不是 DS 该管的语义"，而不是直接上 `bare`。
- **四条门禁都已升 `error`**：`no-raw-button` / `no-raw-input` / `no-raw-table` / `no-raw-card`。
  但**只管业务代码**：`src/components/ui/App*.vue`（封装点）、`src/main.ts`（PrimeVue 全局注册）、
  测试文件、`e2e/` 都豁免。新增封装组件时不要指望门禁帮你查漏。
- **Win 端禁用态对比度仍是棘轮**：light 2.08 / dark 2.96 / blue 1.93 达不到 3:1，
  已登记 `DISABLED_CONTRAST_EXEMPT` 并记实测值。**要改必须同时改四主题 + 重新生成
  `tokens_generated.py`**，不能只改 Web 侧（`design-tokens.test.ts` 与 `test_win_tokens_sync.py` 会红）。
- **遮罩层与斑马纹有意不建令牌**：`--overlay-backdrop` / `--table-stripe` 都**故意不存在**，
  理由写在 `AppDialog.vue` / `AppTable.vue` 的注释里（加颜色键会连带触发映射断言与 Win 令牌同步，
  且会破坏"hover 行与斑马行可区分"）。要加先读那两段注释，别直接建键。
- **`PageContainer` 默认不加左右内边距**：`AppLayout` 的 `.content-inner` 已负责视口级留白。
  在 `PageContainer` 里再写 `padding-inline` 会让内容区凭空少 136px —— 要加用 `padded` prop。
- **`HomeView` / 登录页 / 状态页刻意不套 `PageContainer`**：仪表盘 GridLayout 需要占满视口、
  登录页绕过 `AppLayout`、状态页无内容块。不要"为了统一"去套，会破坏布局。
- **测试里的 stub 必须跟随组件改名**：`stubs: { DataTable: ... }` 在模板改 `AppTable` 后
  不再命中，`findComponent` 恒为空、**断言静默失效**（不报错、看起来"绿"）。这类问题比真 bug 更危险。
- **`shallowMount` 会把 AppTable/AppCard/PageContainer 整棵子树 stub 掉**：任何替身都会绕开
  `<Column>#body` 插槽或标题渲染逻辑，使被测量变成"替身的行为"。需要测真实渲染时用 `mount` +
  真实 PrimeVue 插件（参考 `NotificationLogsView.test.ts`）。
- **G-055 基线是「只拦新增」的棘轮**：DS 封装组件的结构性字面量（`transparent`/`0`/`none`/断点 px）
  登记在 `ds-skeleton` 与 `layout-dimension` 组。新增封装组件若报红，**登记进基线**而不是改代码绕过；
  但登记前先确认它真的是"结构性值"而不是"本该用令牌的视觉值"。

### 31. 状态口径修复后的边界（2026-11-25，批次 11）

- **`?status=未生效` 与 `?status=upcoming` 结果相同**：`未生效` 是历史兼容别名，映射到 `即将实施`
  （公告口径 10/10 佐证同义）。**批次 12 存量清洗后仍返回同一集合**，不要把它当独立状态新增。
- **`unknown` 卡片仍是 30，不是 0**：即将实施 20 + 存量 `未生效` 10 仍计入「未知」；
  本次只修机制（显式分桶 + 枚举外告警 + 写入端不再再生），**归零要等批次 12 清洗 + 产品确认
  是否给「即将实施」独立展示桶**。
- **生产仍可能有 10 条 `status='未生效'` 存量**：读取侧已归一（`status_key=upcoming`），但 DB 未清洗
  （写生产库需维护窗口，红线）。清洗脚本属批次 12。
- **端点对非法 `status` 返回 400**：老客户端若传了历史拼写以外的值会从「静默全表」变成显式失败；
  空串/纯空白仍表示不筛选。前端只发 3 个英文键（`active`/`withdrawn`/`unknown`），不受影响。

### 32. 编号识别口径放宽后的边界（2026-11-25，批次10 / P1-7.1）

- **无年份（`year=0`）只对国外/国际标准合法**：`scan/parser/_result_builder.validate_result` 按
  `FOREIGN_CODE_SET ∪ ISO_IEC_SET ∪ ITU_CODES` 放行；国内代号（GB/行业/地标/团体）仍要求年份，
  不要以"放开无年份"为由给国内标准造 `year=0` 记录（库表/文件名/去重仍以有年份为常态）。
- **`num_suffix` 语义是约定复用**：ASME 册/篇字母（`II.D` 的 `D`）与三级编号第三级（`A112.18.1`
  的 `.1`，带前导点）都复用该字段；新增字段需走 schema 评估，不在本批范围。
- **表示层唯一实现**：`build_standard_number` / `ParsedStdInfo.get_full_number` 都委托
  `core/std_number_format.format_standard_number`。不要再在别处手拼标准号，否则会重新引入
  双前缀/双后缀/BPVC 丢卷册（批次10 已修）。
- **BPVC/ASME 变体写法**：ASME 罗马卷号在查询 target/变体里用点号 `ASME BPVC.VIII.1-2025`；
  `PTC` 用空格（`ASME PTC 4`），`CSD`/`NQA`/`QME` 用连字符（`ASME CSD-1`）；`API TR` 的字母修订
  用连字符（`API TR 938-C`）。这些是表示层按系列词补的官方分隔符（字段本身不含连字符）。
- **前端 `standardParser.ts` 仍是旧正则**：16 条样本 raw 仅 1/16。本批只修 `TaskView.vue` 的
  year 真值门（后端字段优先、year 缺省不丢件），**不要**把前端正则当成第二套口径；
  下载/扫描归档以 `docker/api` 返回的后端字段为准。

### 企微通知排版与 web_base_url（2026-11-26 实测）

- 企微应用消息**默认纯文本**（借鉴 MoviePilot）：`标题\n正文` + `点击查看：{url}`；微信插件端同样可读；
- 需要富文本/卡片时显式设 `PILOTSTD_WECHAT_APP_FORMAT=markdown|card`（微信插件端不支持，慎用）；
- 「站内访问地址」在 **设置 → 通知** 里配置（`notification.web_base_url`），留空则通知不带链接；
- 判断渠道是否真正可用必须**真机观察**（平台 `errcode=0` ≠ 用户可见）。

### 密钥治理边界（2026-11-29，v0.231.0）

> 代码单一数据源：`pilotstd/core/config/secrets.py`；加密与迁移：`config/crypto.py` +
> `config/migrate.py::migrate_plaintext_secrets`；契约测试：`tests/test_secrets_governance.py`。

**来源优先级（全局唯一口径）**：

| 优先级 | 来源 | 说明 |
|---|---|---|
| 1 | 环境变量 | `PILOTSTD_<CHANNEL>_<FIELD>`（通知渠道）、`PILOTSTD_QUERY_ANNOUNCEMENT_API_KEY`、`PILOTSTD_OCR_*`、`PILOTSTD_WECHAT_IP_*`；旧名 `OCR_*` / `WECHAT_IP_ENCRYPT_SECRET` 仍兼容。**只做读取覆盖，不写回 config.json** |
| 2 | `config.json`（Fernet 密文） | 主密钥 `{DATA_DIR}/.fernet_key`（POSIX 0600，不入库、不入仓） |
| 3 | 旧明文 `config.json` | 仅兼容读取；首启自动迁移加密（见下） |

- **哪些算密钥**：渠道 `webhook_url` / `corpsecret` / `token` / `encoding_aes_key` / `secret` /
  `app_secret` / `app_key` / `bot_token`，OCR 6 项，`query.announcement_api_key`，
  `wechat_ip.encrypt_secret` / `cookiecloud_*`；`corpid` / `agentid` / `app_id` / `chat_id` 等**标识类**
  不算密钥（不掩码、不因"看起来像凭据"而误伤）。
- **webhook_url 已改为掩码回显**（读接口返回 `scheme://host***`）：前端"含 `*` 即不回提交"的既有
  逻辑可直接工作。**代价**：网页端无法再用"清空输入框"删除 webhook（清空/掩码 = 不修改）；
  要停用请关闭渠道开关，或用新 URL 覆盖。这是密钥治理的明确取舍，不要改回明文回显。
- **设置写语义**：`PUT /api/settings` 密钥字段——`***`/`***abcd`/留空 = 不修改，`null` = 清除，
  其余明文 = 加密落盘；端点 admin-only 且审计只记**键名**（action=`SETTINGS_SECRET_WRITE`），
  绝不记值。通知渠道凭据走 `PUT /api/notification/config`（用户级 + 变更告警 + 审计，键名/渠道名）。
- **迁移与回滚**：启动检测到明文 → 原文件改名为 `config.json.pre-secrets.<ts>.bak` → 加密写回 →
  校验 → **备份本身也用同一把 Fernet 加密**。任一环节失败即把备份还原为目标文件（应用继续以
  旧明文运行，日志留 warning）；无明文时 no-op（不产生新备份），可重复启动。人工回滚：
  用同一份 `.fernet_key` 把备份复制回 `config.json` 即可被 `ConfigManager` 正常读取。
- **备份/轮换注意**：`.fernet_key` 必须**独立于 `data/` 目录备份**；**丢失即无法解密**已存密钥
  （重新生成会让旧密文全部失效，`_get_fernet` 检测到 DB 有密文时会显式报错而不是静默换钥）。
  轮换某个凭据 = 重新填一次；**没有"换主密钥"流程**——要换必须离线解密→重新加密全部配置，
  属维护窗口操作。仓库根目录误生成的 `.fernet_key` 已在 `.gitignore` 中拦截。
- **例外（有意为之）**：`GET /api/settings/token` 仍向 admin 返回静态 API 令牌明文（管理页复制
  令牌的功能依赖它，且该令牌只以哈希入库）；它不属"密钥配置回显"，不要顺手掩码成 `***`。
- **查询站点密钥范围**：查询链路里**唯一的用户级密钥**是 `query.announcement_api_key`（对端公告
  缓存，已纳入本治理）。适配器内置的公开 `search token`（如 `api_webstore` 的 Coveo token）来自
  目标站公开前端 bundle、非用户凭据且会随站点轮换自动重取，**不落 config.json、不属本范围**；
  不要把它"收进密钥治理"而改成需要用户配置。
- **日志/审计红线**：`tests/test_log_redaction.py` 静态扫描 `docker/api` + `core/config` +
  `core/notification` + `manager` 层；新增日志若带 `password/token/secret/api_key/webhook`
  变量即红（`t("静态键")` 文案豁免）。审计 detail 只允许键名/渠道名/来源 IP。

### 对账告警口径边界（2026-11-30，v0.234.0）

2026-11-30 周巡检告警 461 处，只读取证后 449 处是 checker 与 matcher 的**口径漂移**，不是数据不一致：

- **`announcement_record.matched=1` 的语义**：由 `announcement/matcher.py::_find_in_file_index` 写入，
  它按 `logical_code IN (变体) AND number=?` 匹配——**不比分部号**，且同年份不存在时回退到同编号
  任意年份（"发现新版"路径），`replaces_code` 命中（被代替号）也算 `matched=1`。因此 `matched=1`
  只承诺"同代号同编号的标准在索引里有"，**不承诺公告那一版/那个分部已入库**。
- **组 4b 判据已对齐 matcher**（`monitor/reconcile_checks.py`）：代号归一 + 编号命中即算有对应，
  另含 `superseded_by` 被代替号回退；`part`/`year` 不再参与。旧精确键口径会把「分部命名差异
  （GB 4053.3 vs 索引 GB 4053）」「新版尚未下载（GB/T 7607-2026 vs 索引 2010 版）」「被代替号命中」
  误报成索引丢失，且掩盖真实信号（2026-11-30 生产：450 → 1）。
- **`favorite_downloads.local_path` 是"写入时快照"**：下载链路把当时的 `file_index.file_path` 写进
  收藏表；之后扫描/归档按 `core/file_utils.normalize_std_filename`（NFKC 全角转半角、压缩空白）改名
  时**不会回填**收藏表，所以 `done` 行的 `local_path` 可能指向旧文件名（文件本体仍在库）。
  修法与边界见 `docs/ops/2026-11-30-data-integrity-remediation.md`。
- **去重迁移会留孤儿引用**：`db/_migrate_v72_announcement_dedupe.py` 删重复公告行时不检查/不改指
  `favorite_downloads.record_id` / `user_favorites.record_id`（生产 1 例：2074014 → 存活行 2074035）。
  外键声明仍在，但历史迁移连接未启用外键时会静默放过；后续去重/重解析需加引用保护。
- **离线修复脚本不自动删除**：`scripts/ops/data_reconcile_repair.py` 默认干跑，`--apply` 需 `--yes`；
  只做"改指到已存在对象"，不改 `status`、不删行；周巡检的 `--fix-safe` 仍是唯一自动修复入口。
- **远程维护的执行护栏在服务端，不在前端**（v0.236.0）：维护操作必须"先 dry-run 拿 `plan_token`，
  再 apply"，令牌绑定计划哈希 + 600s TTL + 一次性，apply 前重算计划比对哈希（数据变了即 409
  `plan_stale`）、单飞锁、自动备份。**但令牌与锁是进程内状态**——单容器部署成立；若将来
  uvicorn 多 worker 或多副本，dry-run 与 apply 可能落到不同进程（令牌 409 `plan_token_invalid`，
  锁不跨进程），届时需换 DB 表/文件锁。
- **`data_repair` 修复范围有限**：只处理"唯一候选"的 `favorite_done_path` 与
  `favorite_orphan_record`；无候选/多候选行进 `unresolved`（只报告），
  `announcement_matched_without_file` 只观察。修复不会放宽匹配规则来提高"修复数"。

### 通知正文（body）标题/级别前缀契约边界（2026-11-30，v0.240.0）

> 契约实现：`pilotstd/core/notification/renderer_base.py::ensure_body / plain_heading /
> strip_duplicate_lead`；回归：`tests/test_notification_body_contract.py`。
> 用户侧说明：`docs/reference/notification-user-guide.md` §2.1 / §5.3。

- **历史脏数据不回填**：近 30 天已入库的重复标题行（`batch_summary` 1238、`security_alert` 253、
  `daily` 39、`task_result` 24、`anomaly_alert` 14、`favorite_created` 2、`scan_empty` 2）
  **保持原样**——它们记录的是当时真实发送内容，回填会破坏审计真实性。契约只覆盖**新构建/新发送/
  新落库**；历史行被单条重试（`callback_service`）时按新契约剥离后再发。
- **只剥"整行相同"内容，不做子串匹配**：标题「扫描完成」与正文首行「扫描完成，共 3 个文件」不是
  重复，必须保留（否则会吞业务正文）。标题的等价形式覆盖 `#`/`##`/`###` heading、`**粗体**`、
  `*斜体*`（与 `MarkdownRenderer`/Telegram 标题渲染形态一致），不含 HTML/卡片 JSON（body 不存这些）。
- **级别前缀剥离按"消息当前级别"判定**：只删 `level_prefix(message.level)` 对应的行；`info` 消息
  前缀为空，因此历史脏数据里**级别与内容不一致**的残留（如 info 消息 body 里仍有 `⚠️ 警告`）不会被
  本契约剥掉（那属于"级别判定"缺陷，不是正文去重缺陷；0.237.0 已修产生点）。
- **双层防护，勿删任一层**：`ensure_body`（统一出口）之外，`channels/wechat.py::_format_app_text`
  仍保留自己的标题/级别行剥离——渠道可能收到**外部直接构造**的消息（测试/自定义发送方），
  渠道层兜底不能依赖调用方已过闸。
- **未来新增旁路发送路径必须过 `ensure_body`**：`_dispatcher.send_now` 覆盖主链与聚合/补发/重试，
  但**直连 `channel.send()`** 的路径（如安全告警 `security_notifier`）不会自动经过它；
  目前两处直连（安全告警、回调重试）已各自显式调用，新增同类路径需照做。
- **上限仍为 ≤6 行 / ≤2000 字符**：剥离后若仍超限按既有 `truncate_body` 截断（另附「另有 N 行明细」），
  完整明细在 blocks 与通知日志详情里，不在 body。

### 通知错误文本脱敏边界（2026-12-01，v0.242.0 · N-05）

**为什么做**：生产 `notification_log.error_msg` 出现渠道凭据明文——`requests`/
`urllib` 的网络异常字符串包含完整请求 URL（Telegram `bot<id>:<token>`、企微 webhook
`?key=`、钉钉 `?access_token=`、飞书 `/hook/<uuid>`），此前被原样落库并在渠道日志里
带 traceback 打出。

**脱敏口径（只掩凭据本体，不牺牲可排障性）**：`redact_secrets()` 掩码
① `/bot<id>:<token>` → `/bot***`；② URL 查询串 `key/access_token/corpsecret/secret/
token/sign/signature/password/ticket/nonce/webhook/auth=` 的值；③ `Authorization` 头与
裸 `Bearer <token>`；④ `corpsecret=/access_token=/bot_token=/webhook_url=` 等 KV 形式；
⑤ URL 内嵌 basic auth；⑥ 飞书 `/hook/<uuid>`。**协议/主机/路径/HTTP 状态码/错误描述
全部保留**（例：`HTTP 404 ... url: https://api.telegram.org/bot***/sendMessage`）。

**覆盖出口**（同批接线，均为**落库/透出前**一次性处理）：
- `NotificationOps.log()`：`error_msg` 与通知正文（正文兜底 `ensure_body` 也可能带异常原文）；
- `NotificationOps.update_log_fields()`：占位行结果回填；
- `_dispatcher.send_now()`：渠道 `last_error` + except 兜底异常两条路径；
- `callback_service._retry()`：用户点“重投”后的失败回写；
- `_suppression_queue.release()`：静音补发失败写 `notification_queue.error_msg`；
- 四家渠道基类 `NotificationChannel.last_error` 改为 **property setter 统一脱敏**
  （任何渠道/未来渠道/测试替身的赋值路径都覆盖）；渠道日志不再用 `exc_info=True`
  输出原始 traceback（traceback 里的异常文本同样含 URL）；
- 构建器把 `error` 载荷写进 blocks/正文的路径（`auto_backup`/`worker_error`/
  `task_execution_failed`/`archive_failed` 等）逐处过 `redact_secrets`；
- `_format_utils.do_test_send()`：测试连接的异常文本会原样回前端，同样脱敏。

**不要误判 / 不覆盖项**：
- `notification_log.failed_items[].error_message` **仍存原始报文**（排障需要，且同权限 DB 内）；
  对外透出由 `GET .../failed-items` 的 `redact_message()` 收敛——**“落库存真、展示脱敏”**只适用
  这一列，`error_msg`/正文/日志是**落库前即脱敏**。
- `trust_ip_update` 的 `title`/`body` 是**外部预格式化内容直出**，不做整段脱敏（脱敏会改变用户
  意图的展示文本）；如未来该载荷来自异常文本，需在生产侧先脱敏。
- `desktop` 渠道没有 `error_msg` 落库路径（本地托盘气泡无投递日志），其**通知正文**受同一
  正文出口约束；不存在“桌面失败原因泄漏到 DB”的路径。
- 其他模块（`manager/`、`download/`）若自行 `logger.exception` 渠道异常，不在本次通知出口
  覆盖内；`tests/test_log_redaction.py` 的静态扫描仍是第二道防线。
- **已泄漏的历史 token 必须轮换**：脱敏只止血新数据，历史行/已导出文件/告警正文里的旧值
  仍在；轮换时机与影响面属安全处置决策（本批不自动改生产凭据）。
- 验收：`tests/test_notification_error_redaction.py`（四渠道异常 + 落库/日志出口 + 函数级矩阵）；
  生产新失败行抽查 SQL：`SELECT COUNT(*) FROM notification_log WHERE error_msg LIKE '%bot%:%'`
  应为 0（迁移前旧行不计）。

## 29. CI 失败诊断：注解只到断言首行，完整栈在 junit artifact（2026-12-01）

**边界**：`test-backend` 的失败摘要只把失败用例的**断言首行 + file/line** 写成 check-run 注解
（`::error file=...,line=...::<nodeid>: <message>`，限 20 条防刷屏）；完整 traceback、参数化矩阵、
首跑/重跑对照在 artifact `pytest-junit-failures`（`/tmp/junit-full.xml` + `/tmp/junit-retry.xml`，
保留 7 天）。Actions job 日志下载端点需 `actions:read`，本仓 CI token 拿不到（返回 404），
**不要指望日志 API**。

**为什么**：历史失败 run 的注解只有测试名、无断言内容 → main push 连续失败时无法定位；
重试步骤此前不产 junit，重跑结果不可回读。

**使用口径**：① 先看 check-run 注解拿 `file:line` 与断言首行；② 需要完整栈就下载 artifact；
③ 注解里的 nodeid 可直接 `pytest <nodeid>` 复现；④ 重跑通过 = flake（warning 级注解、job 不判红），
重跑仍失败 = 真失败（error 级注解、job 判红）。

**已知盲区**：collection 错误/覆盖率阈值失败时没有 junit → 摘要显式报「junit 报告缺失」；
同时真实出网类测试在 CI 离线 guard 下仍可能有 DNS/重试等待（离线 guard 只拦 `socket.connect`），
写网络相关测试应 mock `pilotstd.query.network.safe_*` 或注入替身，不要依赖「offline guard 会让它很快失败」。

## 历史通知数据可统计口径边界（2026-12-01，v0.245.0，C-01）

**边界**：`notification_log` 的历史行（v0.232~v0.243 各分界版本之前写入）**不可回填、不可追改**，
且部分字段永远不可用于统计断言：

| 字段 | 分界版本 | 历史行状态 | 用法 |
|---|---|---|---|
| `level` | v0.242.0（v79） | 迁移保守回填：唯一级别事件取真值、多级别事件一律 `info` | 历史只可统计"事件唯一级别"；多级别事件不可断言 |
| `body` | v0.232.0（非空）/ v0.240.0（不含标题/前缀） | 437 条空 body、79.8% 含标题 | 历史 body 不可展出/统计 |
| `event_type` | v0.237.0 | 聚合行是类别名 `batch_summary` | 历史按 `notify_event` 类别统计；新数据聚合行按首条事件归类，行数≠事件数 |
| `failed_items[].error_type` | v0.243.0 | 恒 `unknown`/空 | 历史只能看"有没有失败" |
| `error_msg` | v0.242.0 | 可能含 bot token / webhook 明文 | 历史禁止导出/外发 |

**为什么**：真实级别/真实事件在写入时未落库、事后无字段可还原，回填只能造假；历史
`body`/`error_msg` 已污染，回填会破坏历史原貌证据链（细节见 C-01 结论与 30 天证据附录 §11）。

**怎么用**：只读筛选 `GET /api/notification/logs?level=info|warning|error`（按落库列精确匹配，
只读不加写路径；历史行=回填值）；统计只取"版本分界之后"的行，SQL 模板与字段级矩阵见
`docs/ops/2026-12-01-production-notification-30d-evidence.md` §11。**不要**提供/调用历史回填端点
（本批有意不实现）。

## 自动备份通知历史级别边界（2026-12-01，v0.246.0）

**边界**：`notification_log` 中 `auto_backup` 的**历史行**可能出现「正文带 `❌ 错误` 级别前缀、
但 `level=warning`」的组合——v79 迁移把 `notify_event=anomaly_alert` 的历史行按类别保守回填成
`warning`（多级别事件无法还原当时分支），而发送时的正文渲染用的是当时真实的 `error` 前缀。
`auto_backup` 本身是 `info/warning/error` 三态事件，恰好落在这个"类别回填"盲区。

**怎么用**：0.246.0 起新行由构建器显式三态落库（失败/校验未通过 ⇒ `error`；成功但有告警 ⇒
`warning`；成功 ⇒ `info`），**新数据可断言级别与正文一致**；历史行只作基线参考，不作为
"备份失败率"统计依据。不要新增回填迁移改写历史（结论见
`docs/ops/2026-12-01-production-notification-30d-evidence.md` 第 11 节）。

## 桌面端设置页韧性（2026-12-01）

- **边界**：设置页是 8 个独立 Tab 的聚合，任一 Tab 依赖（OCR 模型目录、通知聚合器、配置值类型）
  失败都可能发生；**单 Tab 失败不得让整个「偏好设置」打不开**。
- **契约**：`SettingsHandler.build_all_pages` 对每个 Tab 单独 try/except，失败用占位页并在日志
  写下 tab 名 + traceback；`_on_settings` 对对话框构造/exec 再做一层兜底并弹可读错误。
- **定位入口**：exe 目录 `logs/app.log`（搜索「构建设置页失败」/「打开偏好设置失败」），
  弹窗文案含错误原因；不要只凭「打不开」猜根因。

## Win 端主题传播边界（2026-12-01，v0.249.0，Win B0 / BUG-2）

- **现状**：`Base*` 控件（按钮/输入/下拉/表格/弹窗）构造时读取 `pilotstd/ui/theme_state.py`
  的进程级当前主题（配置中文名 ↔ `tokens_generated` 令牌主题键唯一映射）；显式传
  `theme=` 仍可覆盖。主题切换时 `_apply_theme()` 调 `refresh_open_widgets()` 给**已打开**的
  `Base*` 重套样式，新控件构造即跟随。
- **第二份色值来源已关闭（v0.263.0，2026-12-04）**：`pilotstd/ui/themes.py` 的 `COLOR_SCHEMES`
  现由 `scripts/gen_win_tokens.py` 从 Web 四主题令牌生成（`tokens_generated.QSS_COLOR_SCHEMES`，
  4 主题 × 20 键），控件内联样式统一经 `pilotstd/ui/theme_tokens.py` 取语义令牌；
  `pilotstd/ui/**` 与 `main.py` 不得再写 hex/rgba（G-058 门禁，A 必须为 0）。
  **非 `Base*` 控件**（菜单/工具栏/原生 Qt 控件）仍只随全局 QSS 变化、`Base*` 由
  `refresh_open_widgets()` 跟随（该边界不变）。
- **回滚开关（保留一版，受控路径）**：`PILOTSTD_LEGACY_QSS=1` 时用
  `pilotstd/ui/legacy_qss_colors.json`（v0.262.0 手写配色快照）替代生成配色；手工验收/回滚步骤见
  `docs/ops/win-visual-regression-rollback.md`。**2026-12-07 起快照纳入生成器校验**
  （`scripts/gen_win_tokens.py --check`）：4 主题 × 20 键完备、`_meta.version=0.262.0`、
  开关名在案、色值形态合法、`schemes` 规范化 sha256 等于脚本内固定指纹、且**不得等于生成配色**；
  改快照必须显式改指纹（受控变更）⇒ 回滚可回退，但不是第二份色值真相。
- **布局尺寸（2026-12-07，#8）**：`COMMON_QSS` 的 padding/radius/spacing 改为 `QSS_DIMS`
  占位符（值取自生成 `TOKENS`=Web design-tokens 同源）；仅 0/0.5/5px 与 9pt/10pt 字号
  无等价 Web 令牌，保留为结构模板常量（`tests/gui/test_themes.py` 允许清单 +
  `--selfcheck` 的 `theme:qss-dims` 检查）。机械收敛前后四主题渲染 QSS 逐字节相同（零视觉变化）。
- **不要**在控件里手写色值或主题白名单：主题键从 `theme_state.THEME_KEYS` 取、色值从
  `tokens_generated` 取（G-055）；新增主题需同时改 Web `themes.ts`、生成脚本与三处基线。
- **守护**：`tests/gui/test_theme_follow.py`（构造跟随/切换后新控件跟随/旧控件重套/无字面色值）。

## Win 路由决策日志路径边界（2026-12-07，#6）

- **旧行为（已修复）**：`pilotstd/query/routing/router_v2_metrics.py` 的 `_LOG_PATH` 是模块级常量
  `Path(__file__).../logs/router_v2_decisions.jsonl` ⇒ 便携 exe 下写**程序目录**（exe 同级）；
  U 盘/Program Files 只读时直接写失败，且埋点落在会被覆盖/无法审计的位置。
- **现行为**：`log_path()` 在**每次写盘时**从宿主路径端口派生
  `host_paths.current().log_dir / router_v2_decisions.jsonl`；桌面入口
  `main._bootstrap_paths_and_env()` 注入便携解析结果（exe 同级可写 → 否则 `%APPDATA%/PilotStd` →
  `%TEMP%/PilotStd`），开发/服务端未注入时仍是仓库根 `logs/`（源码树开发模式不变）。
- **为什么不能 import 期缓存**：`configure_portable_paths()` 可能晚于本模块首次 import；写盘时解析才对。
- **写入语义不变**：异步 daemon 队列 + 失败只 debug（不阻断查询；D-8 已评审保留）；
  新增 `flush_pending()` 供退出/测试前排空。
- **不要**再给任何模块级日志路径写 `Path(__file__)`：全仓 `logs/` 写入点已收敛到本项（ledger F.6 复查结论）。

## Win 端逐条回执与下载统计边界（2026-12-01，v0.249.0，Win B0 / BUG-1、BUG-5）

- **回执是机器契约**：归档/下载的 `on_result(idx, status)` 回执文本统一定义在
  `pilotstd/manager/facade/_receipts.py`；UI 按文本分类统计，**翻译即失效**，故不接 i18n。
  修改取值属于契约变更，必须同批改生产方、消费方与测试。
- **归档回执**：`archive_standards()` 按 organizer 的 `result["items"]` 回放；一次归档每个输入
  条目恰好一个回执（入口去重的重复项回执「跳过」），`已归档+失败+跳过 == 输入总数`。
- **下载跳过**：`skipped_exists`（文件已存在）与 `skipped_adopted`（采标版权受限）是两种业务
  终态，均**不计失败**；通知负载只有一个 `skipped`（两者之和），UI 汇总分列两种跳过。
- **任务中心口径**：`TaskInfo` 只有 total/completed/failed 三个计数，"跳过"= total-completed-failed
  （含过新/未排队等未下载项）；不要把跳过写进 failed 来"凑总数"。
- **守护**：`tests/unit/manager/facade/test_archive_receipt_contract.py`（真实 OrganizerService）、
  `tests/gui/test_archive_receipt_ui.py`、`tests/gui/test_download_summary_three_states.py`、
  `tests/unit/manager/facade/test_download_handler.py`。

## Win 端查询四分类/输入容错/扫描索引边界（2026-12-02，v0.250.0，Win B1）

- **四分类只消费、不重判**：Win 查询 UI 的工作状态/汇总计数只读共享
  `QueryResult.resolved_kind()` 与 `BatchQueryStats.from_results()`；UI 侧禁止按
  `error_message`/`standard_name` 自行 if/else 分类（会形成第二套事实源）。共享契约见
  `docs/architecture/modules/query.md`「查询结果四分类」。
- **站点失败不再折叠**：`site_failed` 行在工作状态列显示「站点失败」，汇总弹窗单列原因；
  不再像旧实现那样因 `effect_status` 为空被路由进「待确认」。原因文案是共享
  `error_message` 原文（仅折叠空白），UI 不翻译、不改写。
- **名称搜索引导仅提示**：未识别行展示共享 `guidance` 文案 + 「聚合搜索窗口后续版本提供」
  占位说明；Win 尚无聚合搜索窗口（B2），本批**不新开窗口**、不实现名称查询。
- **输入容错边界**：解析器容错只覆盖「编号被名称/噪声包住」；纯名称/纯数字仍返回 `None`。
  扫描单文件与待确认 CSV 两条 Win 入口同批生效；名称-only 的查询入口仍属 B2。
- **扫描索引边界（BUG-7）**：单文件扫描不再写 `file_index`（旧实现扫描即写「现行」=
  伪造有效性）；扫描只登记工作区，索引单一写点归 organizer。若后续需要「扫描即离线可查」，
  只能写「未知」状态，不得写「现行」。
- **守护**：`tests/gui/test_query_result_semantics.py`、`tests/gui/test_query_four_kinds_ui.py`、
  `tests/gui/test_scan_input_tolerance_and_state.py`、`tests/unit/scan/parser/test_tolerant_input.py`。


## Win 便携版路径/审计/凭据底座边界（2026-12-02，v0.251.0，B0.5 架构底座）

- **Win 是单文件便携版**：没有安装目录、不要求 UAC/管理员、不写注册表/服务。路径解析顺序
  `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd` 逐级**静默写探测**
  （`pilotstd/platform/portable_paths.py`），全部失败才 `QMessageBox.critical` + 退出码 1；
  **禁止**再写"Program Files/安装目录/必须管理员"假设。
- **路径策略不在 Core**：`core/config/paths.py`、`core/logger.py` 只读
  `core/config/host_paths.py` 的 `PathSet`；frozen/APPDATA 分支仅在 `platform/portable_paths.py`。
  服务端不注入解析器，默认语义 = 改造前非冻结分支（容器 `/app/data` 卷行为不变）。
- **锁在 data 目录**：单实例 `QLockFile` 放解析后的 `data_dir`（exe 目录可能只读）；
  第二实例经 `QLocalSocket` 激活已有窗口后退出；崩溃残留锁 30s（QLockFile）+ 60s mtime 兜底。
- **审计身份两端不同源**：Web 仍写 `user_id`（ContextVar）；Win `user_id=NULL`，
  `detail.actor/actor_source/actor_privilege` 由 `platform/desktop_operator.py` 注入。
  危险操作动作名与 Web 对齐：`ARCHIVE_MOVE`/`CLEAN_EMPTY_DIRS`/`BACKUP_CREATE(_FAILED)`；
  `UPDATE_REPLACE` 仅桌面自更新（Web 无对应端点）。
- **`.fernet_key` 在 Win 用 DPAPI**：`core/config/dpapi.py`（win32crypt 优先、ctypes 直调
  `crypt32.dll` 兜底）；读取顺序 DPAPI 密文 → 旧明文（成功一次自动升级、保留 `.bak`）；
  解密失败显式报错，**禁止静默重建**（会永久损坏旧凭据）。Linux/CI 保持明文 + 0600。
  **实现约束**：二进制密文读取**禁止 strip**（末字节可能是空白字符，截断即"数据无效"）；
  写入必须临时文件 + `os.replace` 原子替换（并发读者只看到完整旧/新文件）。
- **Qt 不在 Core**：`core/notification_aggregator.py` 不再 import PyQt6；Qt 定时/托盘桥在
  `platform/desktop_bridge.py`，通过 `set_post_to_main_thread()` 注入。
- **边界门禁**：`scripts/check_arch_layers.py`（AST import 方向）；V2
  （`query/defense_probe_report.py → docker.manager`）已由 B0.6 修复，**豁免已删除、基线为空**
  （此后新越界直接 FAIL，失效即 FAIL）。
- **仍存边界（本批未做，已登记）**：Core 内仍有其他宿主路径假设（如 `download/engine.py` 用
  `sys.executable`、`announcement/ocr/_local.py` 读 `/app/data`）未纳入本批范围，后续 B 战役按
  V3 同法收敛；`UPDATE_REPLACE` 的"UAC 提权可选路径"未实现，exe 目录不可写时只提示换目录。
- **守护**：`tests/test_portable_paths.py`、`tests/test_host_paths_port.py`、
  `tests/test_audit_actor.py`、`tests/test_dpapi_key.py`、
  `tests/test_notification_aggregator_bridge.py`、`tests/test_main_boot_paths.py`、
  `tests/gui/test_single_instance.py`、`tests/gui/test_settings_data_dir_diag.py`、
  `tests/test_arch_layers_gate.py`。

## Win 端网络三态 / 离线只读边界（2026-12-02，v0.252.0，Win B0.6）

- **便携版无后端**：网络状态只回答「外网站点可达性/本地网络状态」，**不做 Web 后端健康检查**；
  Win 单文件便携版没有安装目录/后端概念（见架构矩阵 §四）。
- **三态语义**：系统探测失败 → `offline`（立即）；仅站点失败 → `degraded`（不判整机断网）；
  恢复先 `degraded(recovering)`，连续探测成功 2 次才回 `online`（抗抖动）。探测不确定/失败时
  **不阻断业务**（默认在线），CLI/测试环境使用恒在线探测源，不发起真实网络。
- **离线为只读降级**：`offline` 时查询走缓存/文件索引（stale 回退结果标注「缓存，可能过期」+
  `cached_at`），下载/公告/OCR 模型下载**排队不发起**；**离线不得发起任何网络写入**。
- **离线排队是本地文件**：`get_data_dir()/offline_download_queue.json`（便携版 exe 同级 → APPDATA →
  TEMP 解析结果；B0.5 `StoragePathsPort` 落地后替换获取函数即可），上限 500 条 / TTL 24h；
  不做服务端队列、不依赖 Web。
- **站点失败衰减**：失败站点 600s 无新失败自动衰减（避免一次偶发失败永久挂黄条）；
  用户可点横幅「重试」手动清空失败集合。
- **stale 缓存边界**：回退只读旧值、不写缓存、不改变 `cache.py` 命中语义；`force_refresh`
  仍跳过请求前命中（失败后才回退），UI 必须展示 `cached_at`/「可能过期」；无旧值时不伪造。
- **retry drain 只在 Win 进程内**：QTimer 60s、仅在线消费、与 Docker 同源失败队列口径
  （`failure_queue`/`reason_code` 不另起一套）；离线/降级不消费。
- **V2 架构越界已修**：`query/defense_probe_report.py` 不再 import `docker.manager`，改为
  `manager_provider` 注入（默认 None → 离线安全跳过）。
- **守护**：`tests/unit/platform/`、`tests/unit/ui/test_retry_drain.py`、
  `tests/unit/query/test_stale_cache_engine.py`、`tests/unit/query/test_defense_probe_no_docker.py`、
  `tests/gui/test_network_banner.py`。

## Win 端聚合搜索边界（2026-12-02，v0.253.0，Win B2）

- **聚合只读**：聚合窗口只调用共享 `AggregationService.search()`，不写 DB/文件、不改站点状态；
  检索/合并/排序/空结果归因的唯一事实源仍是 `pilotstd/query/aggregation.py`，
  Desktop 只做装配（`platform/aggregate_factory.py`）与展示（`ui/pages/aggregate_search.py`），
  **禁止在 UI 侧重写分类/排序/去重**。
- **宿主边界**：`pilotstd/platform/aggregate_factory.py` 只 import Core，**不得 import docker/**
  （两端外壳零 import）；服务端 `_build_service` 与本工厂各自构造、字段口径一致。
- **便携 config 路径**：`site_capabilities.yaml` 解析顺序 `exe 同级 config → _MEIPASS/config →
  源码树 config`，全部缺失时返回 None ⇒ 聚合降级为无路由（回退站点注册顺序），仍可检索；
  **不假设安装目录/Program Files**。打包侧 `desktop/PilotStd.spec` 只把该 YAML 放进 `config/`。
- **配置关闭语义**：`query.aggregate.enabled=false` 时 Win 入口置灰（对齐 Web 409），
  窗口内也短路为 disabled 面板，**不发任何网络请求**；开启判断读统一配置键。
- **取消语义（已知边界）**：取消是协作式的——不打断已进入 Core 的单站请求（总预算默认 12s
  内自然结束），窗口保证「结果丢弃 + 不崩 + 线程不 terminate」。若未来需要"立即掐断网络"，
  须在 Core 增加取消端口，不在 UI 层另造。
- **多实例边界**：当前不限制同时打开多个聚合窗口（各自 QThread 与独立服务实例），
  单用户桌面场景可接受；若后续要单例，须在窗口层加互斥而不是改 Core。
- **能力展示降级**：`capability_service` 不可用/批量解析失败时结果表「可下载能力」列显示 `-`
  （不谎报"不支持"），聚合主流程不受影响。
- **本地正文命中/打开本地 PDF（2026-12-28，v1.27）**：Win 聚合窗口新增第三页签“本地正文命中”
  （`ui/pages/aggregate_local_pdf.py`），复用 `search_local_pdf_text`+`search_settings`；
  本地检索独立 QThread，与外部聚合互不阻塞；覆盖提示常驻；打开按 `lineage_id` 经
  ACTIVE/允许根/PDF/存在校验后交系统默认查看器（不显示路径、不接受 UI 传路径）。
  **不保证查看器自动跳页/应用内查看器**；不新增快捷键（用户 2026-12-28 确认）；
  无 schema/接口/配置键/契约变化。真实入口与残余见 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`。
- **守护**：`tests/gui/test_aggregate_factory.py`、`test_aggregate_worker.py`、
  `test_aggregate_search_dialog.py`、`test_aggregate_search_semantics.py`、
  `test_aggregate_entry_closure.py`、`test_aggregate_local_pdf.py`。


## Win 端待确认消费/扫描原因/名称兜底边界（2026-12-02，v0.256.0，Win B3）

- **计算字段是消费、不是同源**：Win 待确认列表面板（`pilotstd/ui/pending_list_panel.py`）只读
  `manager.get_pending_items()` 行；`in_local_index` / `source_known` / `reason_key` 由共享
  0.255 lane 追加到 pending 数据。这些字段暂缺时按「未知」降级（不显示「本地已有」/「文件缺失」，
  来源按原值或「未知来源」展示），**Win 不自行计算是否在本地索引、也不重造失败原因分类器**。
- **不自动核销**：待确认列表只做展示/过滤/刷新；「本地已有」行不得因展示动作被批量
  `resolve_pending`，核销仍只发生在二次查询命中后的既有逻辑（`confirmed`）。
- **扫描失败原因依赖 0.254**：未识别树的「原因」列读取共享扫描结果里的原因字段（可读文案优先，
  机器键其次）；0.254 未合入时条目仍是纯路径字符串，该列显示 `-`，Win 侧不以文件名/扩展名
  自行推断原因（避免第二套分类规则）。
- **名称兜底是展示层**：名称优先级为共享结果名（`standard_name`）→ 解析名（`std_name`）→
  扫描原串（`source_name`）→「（名称未获取）」；名称来源以 manager/共享结果为准，Win 不反查名称。
- **有效性通知 level 不降级**：Win 托盘桥按 `level` 分流（`warning`/`error` → `show_warning`，
  其余 `show_event`），有效性批量报告的 info/warning 语义由共享构建器决定，Win 只展示。
- **守护**：`tests/gui/test_pending_list_panel.py`、`tests/gui/test_cleanup_reason_column.py`、
  `tests/gui/test_query_flow_engine.py`（名称兜底）、`tests/gui/test_notify_show_event.py` /
  `test_tray_event_bridge.py`（level 分流）。

## 有效性名称查询 fail-soft 的日志级别（2026-12-03）

- `validity_checker_support._fetch_name` 单来源名称查询失败属**非致命富化降级**（继续回退下一来源，
  不阻断有效性判定），必须 `DEBUG` 且**不得**升 INFO/WARNING 刷屏；已登记 G-050 debug 档基线并附理由。

## 有效性名称静默回填边界（2026-12-03，v0.257.0）

- **只补名、不改状态**：`pilotstd/core/validity_name_backfill.py` 只写 `standard_validity.std_name`，
  不改 `status` / `next_check_at` / `check_count`，不做「被替代标准入下载队列」等副作用；
  回填成功/失败都**不影响**有效性判定与下一轮检查窗口。
- **静默、不发通知**：回填器不 import 通知模块；Docker 调度任务用 `observe_task_run` 只写任务历史，
  异常在任务内吞掉（不外抛给 `_scheduler_error_listener`），因此不会产生 `task_execution_failed` 通知。
  成功/失败都只落系统日志，**唯一可见产物是名称列被补齐**。
- **抓不到保留占位**：不可解析编号 / L2 查询无名称 / 查询异常均只计数降级，展示端继续显示
  「（名称未获取）」；**不写空串覆盖、不伪造名称**。用户已拍板该残留无需人工兜底。
- **失败保留占位 + 幂等**：`write_std_name` 只填 `COALESCE(std_name,'')=''` 的行，人工修正名称
  不会被自动结果覆盖；写成功后该行自然从下一轮选取集合出队。
- **配置**：`validity.name_backfill_enabled`（默认 True）/ `validity.name_backfill_limit`（默认 50 行/轮）/
  `validity.name_backfill_interval_hours`（默认 6h）；行间节流复用 `validity.batch_interval`，
  总预算 900s。关闭 = 调度器不注册该任务。
- **与 Win 端的关系**：Win 无后台调度，本回填只在 Docker 调度器内周期执行；Win 只在读取/展示时
  消费已补好的 `std_name`（仍按「名称未获取」降级），不在客户端另起名称抓取。

## Win 便携形态边界：onefile + zip（2026-12-03，v0.260.0；取代 v0.258.0 的 onedir）

## 有效性名称回填轮转边界（2026-12-03，v0.261.0，迁移 v83）

**生产实证**：v0.259.0 连续三轮（00:47 / 02:21 / 05:29 UTC）`processed_count=50,
succeeded_count=0, failed_count=0, skipped_count=50`、`summary="处理 50 条，全部成功"`、
约 7 分钟/轮——同一批 50 条查不到名称的旧行每轮重复处理，其余 364 条空名行永远轮不到。

- **轮转列**：`standard_validity.name_backfill_attempted_at TEXT`（v83，可空、无默认、不回填）；
  `NULL` = 从未尝试。迁移只加列，不改数据、不回填。
- **两阶段选行**：① 首轮只取从未尝试的空名行（一个循环内每行只试一次，避免重复查询）；
  ② 全部行都尝试过一轮后，才按 `attempted_at` 最久优先重试（`NULLS FIRST` 兜底）。
  **不允许**在还有未尝试行时提前重试旧行（否则又会出现「少数行反复占用批次」）。
- **推进语义**：found / missing / failed / 不可解析 / 空标准号都算一次尝试，本轮结束用
  **一次 `executemany`（同一事务）**写 `attempted_at=now`，且只更新本批 selected 的 id；
  `dry_run` 不写 `std_name` 也不推进；总预算超时中断时，**未处理的行不推进**（下一轮仍优先）。
- **收敛预期**：生产 364 条空名行按 50 条/6h ≈ 8 轮 ≈ **2 天**走完首轮循环，之后进入重试轮；
  补名比例取决于 L2 命中率，属待观察项。
- **任务历史口径**：`succeeded=found`、`failed=failed`、`skipped=missing`（严格守恒
  `processed == succeeded+failed+skipped`；`partial` 由框架按 `failed>0` 判定）；
  摘要 `处理 N 条：补名 X / 无名称 Y / 失败 Z / 剩余 R`。不要再用「全部成功」判断补名效果，
  应看 `succeeded_count` 与摘要里的「补名」数。
- **回滚**：只回退代码即可恢复旧选行；**不要删列**（SQLite 旧版本不支持 `DROP COLUMN`，
  删列需重建表且有数据风险），保留列 + 回退代码是唯一安全回滚方式。

## Win 便携形态边界：onedir + zip（2026-12-03，v0.258.0）

- **打包形态**：发布物是 `PilotStd-v<version>-win64.zip`，**zip 根目录只有一个
  `PilotStd.exe`**（PyInstaller onefile）。解压后双击 exe 即可；启动时自解压到
  `%TEMP%\_MEIxxxx`（onefile 固有代价：冷启动慢、AV 误报面比 onedir 大）。v0.258.0 的
  onedir 形态只保留为 **CI 调试 artifact**（`PILOTSTD_ONEDIR=1` 构建），绝不进 Release。
- **数据目录不在 zip 内**：`config/`、`data/`、`logs/` 由 `platform/portable_paths.py` 在首次
  运行时解析到 **exe 同级**并创建；exe 目录不可写时逐级回退 `%APPDATA%/PilotStd` →
  `%TEMP%/PilotStd`（来源标记 portable/appdata/temp，设置页「数据目录诊断」可见）。
  **升级 = 只替换 `PilotStd.exe`、保留 exe 同级数据目录**；整目录删除重解压等于重置。
- **包内自带数据 ≠ 用户数据**：onefile 的自带只读资源在运行时 `%TEMP%\_MEIxxxx`（Qt 翻译、
  `pilotstd/i18n`、`site_capabilities.yaml`、`topic_index_data.json` 等）；用户数据仍只在
  exe 同级数据目录。两者不可混写。
- **构建器注册表契约（v0.260.0）**：`event_spec_data.builder_ref` 是字符串，PyInstaller 静态
  分析看不到；`pilotstd/core/notification/_builders_registry.py` 静态 import 全部 14 个
  `_builders_*` 模块并提供 `resolve_builder()`。新增构建器必须同时登记
  `pilotstd/platform/win_required_modules.py`，否则 spec 构建期断言 / `verify_win_bundle.py` PYZ 校验
  会红。**不要再依赖 `collect_submodules` 兜底**（v0.259.0 崩溃根因：CI 未安装项目导致
  collect 隔离子进程 import 失败、静默返回 []；详见 `docs/ci-lessons.md`）。
- **产物级自证**：`scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14` 直接解析
  产物内嵌 PYZ；`PilotStd.exe --selfcheck --report selfcheck.json` 在 Qt 初始化前做打包级冒烟
  （14 构建器 / 4 个运行时数据文件 / `settings_manager`、`ctypes.wintypes` import）。CI 两道都跑。
- **初始化失败可见边界**：单个通知构建器解析失败只会禁用该事件（`_disabled_event_builders`
  + 日志），核心/工具栏/扫描仍可用；其余初始化异常由 `_init_manager` 兜底为
  日志 + `QMessageBox.critical`（核心未初始化/原因/监控未启动）+ 状态栏常驻原因，
  菜单「帮助 → 打开诊断信息」可打开 logs 目录并显示 `crash_log.txt` 路径（不依赖 manager）。
  **绝不静默**：GUI 初始化失败不允许表现为「工具栏全灰但无提示」。
- **回滚/变更纪律**：发布形态变更必须 spec + CI + 契约测试 + 本文档同批改（spec 与上传文件名
  必须一致）；详见 `docs/ops/2026-12-03-win-onedir-packaging.md`。

## 待确认安全子集核销边界（2026-12-03，v0.259.0，op `pending_resolve_local`）

- **只核销安全子集，不整批核销**：`same_year_part_same`（生产 469，排除原因后 384）+
  `local_newer`（11，排除原因后 7）= 391 条；`same_year_diff_part`（235）留人工，
  `local_older_pending_newer`（4 条）**绝对禁止核销**——核销等于"新版永不下载"。
- **判据只有一套**：标准号键复用 `reconcile_checks._announce_match_key`，索引键/年份/分部复用
  `reconcile_checks._index_year_parts`（`_index_match_keys` 的同一底座）；不得在 op 内另写
  归一化或 `LIKE` 前缀匹配。
- **不删行、不改 reason**：只把 `status` 从 `pending` 推进到新机器值 `resolved_local_index`
  并写 `resolved_at`；`file_missing` / `archive_conflict` 行永不覆盖。因此可逆：
  `UPDATE pending_lookup SET status='pending', resolved_at='' WHERE status='resolved_local_index'`
  （维护窗口单事务 + 审计；不要用 DELETE 回滚）。
- **dry-run 后数据变化 = 拒绝**：框架 `plan_hash` 校验 + 事务内二次重算（防 TOCTOU），
  任一不一致 → 409 `plan_stale` 整体回滚（全有或全无，不留"核销一半"的中间态）。
- **消费侧口径不变**：`GET /api/pending` 与 Win/Web 卡片只查 `status='pending'`，核销行自然
  不再展示；**新状态是否在维护页/审计页展示属后续 UI 需求**，本 op 不改前端、不改 API 路由。
- **仍是启发式**：`local_newer` 只说明"本地有更新版本"，不证明待确认那一版已入库；生产 apply
  前应抽样复核。安全子集之外的分类不得为提高处理量而放宽。
- **守护**：`tests/test_pending_resolve_ops.py`（分类/排除/哈希/apply/stale/审计）+
  `tests/test_api_maintenance_ops.py`（通用端点自动暴露）+ `tests/test_maintenance_ops.py`
  （注册表快照）；运行手册 `docs/ops/2026-12-03-pending-resolve-local-runbook.md`。



## 名称回填 found=0 边界（2026-12-04，v0.262.0）

**生产实证**：v0.261.0 已部署（schema 83），`name_backfill_attempted_at` 正常推进、每轮换批，
但 `validity_name_backfill` 连续多轮 `found=0 / missing=50`，364 条空名不降。抽样验证这些行
（`GB/T 5293-1999`、`GB/T 3104-1982`、`GB/T 50392-2016`、`GB/T 7724-2008`、`TSG Z 001-2020` 等）
通过正常查询 API 都能拿到名称（matched）⇒ 不是网络/站点问题。

- **根因边界**：调用 `query_engine.query_standards()` 时 logical_code **必须**用
  `parse_std_number` 的 `raw_code`（`GB/T`、`DB35/T`），**禁止**用去斜杠的 `code`（`GBT`）——
  适配器按站点写法拼检索词，`GBT 5293-1999` 与 `GB/T 5293-1999` 不匹配；且必须传 **7 元组**
  `(raw_code, number, year, "", part, num_prefix, num_suffix)`，否则 `TSG Z 001-2020` 丢 `Z`。
- **唯一实现**：`pilotstd/core/validity_checker_support.build_l2_query_item(parsed)`；新增调用点
  必须复用它，不要再手写元组（本次同一缺陷存在于回填与 `_check_l2` 两处）。
- **修复范围**：`_query_standard_name` + `ValidityChecker._check_l2`；无 schema 变更（保持 83）。
- **运维验证方式（二选一）**：
  1. **下一轮（≤6h）**：任务历史 `succeeded_count>0`（=found）、摘要「补名」数上升、剩余空名下降；
  2. **立即触发**：`POST /api/validity/name-backfill/run`（admin + CSRF）→ `{"started": true}`，
     后台跑一轮（任务历史 `trigger=manual`）；进行中返回 `started=false / already_running`（不并发）。
     另可 `docker exec` 直调 `backfill_missing_names(..., dry_run=True)` 先看命中率。
- **回滚**：回退代码即可；无数据修复、无迁移。任务历史仍按 v0.261.0 口径（`succeeded=found`）。
- **v0.265.0 追加**：L2 名称回填改走 `query_l2_candidates()`（原始写法 → canonical → 家族，
  查到即止，≤3 次）；`build_l2_query_item` 的 logical_code 已是 canonical（`ANSI/API`→`API`），
  `GB/T`/`DB35/T` 等无别名代号行为不变。见下节「标准代号归一/别名边界」。

## 并发回填边界（周期任务单飞锁，2026-12-06）

**生产实证**：名称回填 `validity_name_backfill` 的 cron 与手动触发会**重叠执行**——12-04 三轮
任务历史（149776 12:04:37–12:09:41、149783 12:07:23–12:12:14、149794 12:09:57–12:15:09）
时间交叠；12-06 09:31 cron（157041）与 09:32 manual（157045）也交叠：两轮分别 found=3 / found=2、
remaining 都=9，而实际空名只从 12→9。

- **`filled` 与 `remaining` 不是同一轮的两个可加减量（口径边界）**：`found` 是「本轮查到并写入
  名称」的行数（重叠轮次可能**重复写同一批空名行**），`remaining` 是**本轮结束时**库里仍空名的
  快照。因此 `12 - found(cron) - found(manual) ≠ remaining`（实测 12→9，两轮 found 合计 5，
  差额 3 正是被两轮重复处理的部分）。判断收敛只能看 `remaining` 的下降趋势/相邻轮差值，
  **不要拿 found 与 remaining 做减法对账**；任务历史里出现交叠轮次时，`found` 合计会系统性偏大。
- **修复**：新增 `pilotstd/core/task_single_flight.py` 进程级单飞锁（粒度=task_name，非阻塞），
  接入统一任务入口 `capture_task_error` / `observe_task_run` / `try_observe_task_run`；名称回填的
  cron 与 manual 抢**同一把锁**，后到轮落 `status=skipped / reason_code=locked` 历史后**不执行任务体**
  （详见 `docs/architecture/modules/core.md`「周期任务单飞锁」）。
- **manual 被拒语义**：请求线程 `acquire` 失败（cron 或上一轮 manual 在跑）时返回
  `{"started": false, "reason": "already_running"}`，**不执行、不排队、不新增执行历史行**——
  该轮从未启动，抢先轮自己的历史行已能解释空名变化，双记录只会让统计更难对账。
- **互斥范围**：只保证**单进程内**互斥（当前部署为单容器单进程调度器，与维护 op 的 op 级锁同一
  边界）；多副本/多 worker 部署需换 DB 或文件级锁，本模块不提供跨进程语义。
- **锁不是「永不并发」的证明**：进程重启、被 kill 后内核回收锁；两个副本仍可能并发。
  验收「没有重复写」要看任务历史里是否仍有交叠轮次，而不是只看 `remaining` 下降。
- **门槛**：`tests/unit/core/test_task_single_flight.py`、`tests/test_task_single_flight_runs.py`。

## 历史 PDF 回填 Web 控制边界（2027-01-01，GOV-06）

**入口**：Web 管理员在 `/monitor/tasks?tab=maintenance`（运行与维护 → 维护操作）的
`ArchivePdfBackfillCard` 查看覆盖率/运行状态/断点与报告摘要、只读检查候选、二次确认后后台启动
（默认续跑）或请求停止；`archive-pdf-backfill` CLI 保留且参数/退出码/默认 state 命名不变；
Win 无界面（GOV-05 另项）。

- **单飞范围**：`BackfillController` 是进程内 threading 互斥，只保证当前单个 uvicorn 进程内不双跑
  （`docker/entrypoint.sh` 当前无 `--workers`）；多 worker/多副本，或 Web 与 CLI 同时运行，均不互斥；
  运行期间不要另起 CLI 回填同一 DB。进程重启/被 kill 后锁由内核回收；残留 running 状态文件读为
  `interrupted`，不误报运行中，需管理员再次开始续跑。
- **停止/续跑**：stop 只置停止事件，当前文件完成后收口（文件边界）；state `<db>.backfill-state.json`
  与 CLI 默认同名，可续跑/交接；Web 另写 `<db>.backfill-report.json`（脱敏报告）与
  `<db>.backfill-web-status.json`（运行状态）。后台线程使用独立 `Database(db_path)`，不阻塞 HTTP。
- **只读与审计**：dry-run 使用只读连接，不写 DB/state/report/status、不写审计；status 只读不写审计；
  start/stop 及拒绝/失败尝试写审计（`ARCHIVE_PDF_BACKFILL_START`/`..._START_REJECTED`/`..._STOP`/
  `..._STOP_FAILED`，detail 含 `from_ip` 与安全 reason/布尔）。
- **来源安全**：DB/库根/配置只由服务端 `mgr.db.path`/`mgr.cfg` 解析；API 不接受客户端路径/脚本/限速
  参数；start 必须 `confirm=true` 且 `extra=forbid`；响应只含计数/状态/时间/安全错误码，不含路径/
  items/PDF 正文/片段/凭据；完整异常仅写服务器日志。
- **错误/重启**：启动/停止/后台失败有安全 error_code（后台失败落 status 的 `failed`/`backfill_failed`）；
  重启后以状态文件与 state/report 展示，不自动恢复运行。
- **验证边界**：后端契约/控制器测试与前端卡片/API/视图测试覆盖；真实 start 集成测试在本地以替换
  `extract_document` 规避未安装的原生 `pypdfium2`（CI 后端作业安装 `docker/requirements-docker.txt`）；
  真实生产回填、真实后端浏览器路径、多 worker/CLI 并发、Web 长时间运行/真正中断恢复未验证；
  生产/真实用户库回填仍未执行。

## 标准代号归一/别名边界（2026-12-04，v0.265.0）

**唯一归一层**：`pilotstd/core/std_code_alias.py`（纯数据+纯函数）；`parse_std_number` 结果新增
`canonical_code`/`code_variants`/`alias_issue`（旧键不变）。查询/回填/扫描三链路共用。

- **能归一**：双体系 `ANSI/API`/`ANSI API`/`API STD`/`API SPEC` → `API`；EN 采纳族
  `BS EN`/`DIN EN` 互为检索变体、`BS EN ISO`/`DIN EN ISO` → `EN ISO`（+`ISO` 变体）；
  `NBSHT`↔`NB/SH/T`、`JBZQ`↔`JB/ZQ`、`TCCSAS`↔`T/CCSAS`。
- **原始值保留**：`code_variants()` 原始写法永远第一；`standard_validity.standard_number`
  **仍是 DB 键**，归一不改写；解析器把原始代号留在 `raw_logical_code`，源文件名留在
  `raw_filename`/`source_name`。
- **不猜的边界**：`WORD ` 等非法前缀只标 `alias_issue="dirty_prefix"`，**不猜标准号**
  （交数据清洗）；`T/` 与无斜杠互转只对已知团体代号启用；未知代号只做大小写/空白归一。
- **分部回退受限**：仅「基号无 part 且首次 not_found」时，从 DB 已知分部
  （`file_index`/`standard_validity`）取 `.1` 或首获分部，最多 2 次；**不得对任意基号盲拼**；
  `part_lookup=None` 时整段不启用。
- **请求放大边界**：单条查询别名 ≤2 + 分部 ≤2；网络故障（monitor 计数增长）不重试；
  日志 `[ALIAS_RETRY]`/`[PART_FALLBACK]` 留痕。
- **仍救不了的**（需专门站点/能力书，不是代号问题）：`HG/T 20570`/`20646` 系列等站点未收录、
  `WORD`/前导空格脏键、无同名标准可命中的团标（如 `T/CED 41002-2012`）。分类与预期可恢复数见
  `docs/ops/2026-12-05-std-code-normalization-remaining75.md`。

## Win 端系统级显示边界（2026-12-04，v0.263.0，A4）

- **DPI awareness 由 manifest 声明**：`desktop/PilotStd.manifest` 带
  `dpiAware=true/pm` + `dpiAwareness=PerMonitorV2` + `longPathAware=true` + `asInvoker`；
  spec 用 `EXE(manifest=...)` 显式引用（PyInstaller 自定义 manifest 会**整体替换**默认 manifest，
  故 trustInfo/compatibility/windowsSettings 三段自持），manifest 同时进包根，`--selfcheck`
  的 `manifest:dpi` 读回校验。**缺失或未声明 PerMonitorV2 时构建期 `SystemExit`，不允许出包**。
- **深色标题栏**：`themes._set_titlebar_dark_mode` 调 DWM `DWMWA_USE_IMMERSIVE_DARK_MODE`，
  暗色主题集合由 Web `type` 字段生成（`QSS_DARK_THEME_NAMES`）；DWM 不可用（非 Windows /
  远程桌面会话限制）时降级为系统默认标题栏并记 debug，不阻断启动。
- **高对比度是已知边界**：全局 QSS 强制主题色会覆盖 Windows「高对比度」配色方案，
  系统高对比度下自定义主题不保证对比度（本批不做系统色接管）。125%/150% 缩放、
  混合 DPI 多显示器、Windows 深色模式、高对比度四类场景的**手工验收清单**见
  `docs/ops/win-visual-regression-rollback.md`；CI 只能验证 manifest 文本与产物内含，不能替代目视。
- **视觉回归回滚**：`PILOTSTD_LEGACY_QSS=1` 启用 v0.262.0 手写配色快照（保留一版），
  不改代码即可对比"生成配色 vs 旧配色"；计划 0.264.0 删除。

## Win 便携路径 / 网络探测 / `.env` 来源边界（2026-12-04，v0.264.0，B 战役收口）

> 审计：`docs/plans/2026-12-04-win-hardcoded-data-analysis.md`；运行手册：
> `docs/ops/2026-12-04-win-portable-config-runbook.md`。

- **下载目录只认 data 目录**：启动预创建 `<data_dir>/downloads`（`StoragePathsPort` 解析结果），
  **禁止**再写 `os.path.dirname(sys.executable)/downloads`（onefile 下是用户放 exe 的目录，
  U 盘/只读会 `PermissionError`，且与数据目录回退语义分叉）。创建失败只 WARNING、启动继续；
  冻结态若未注入解析器（默认语义会落到 `_MEIPASS`）明确 WARNING 并放弃预创建。
  隐藏风险：v0.263.0 及更早版本可能把下载件留在 `exe 同级/downloads`，升级后需人工迁移
  （本批不自动搬）。
- **网络探测参数可配、默认不变**：`network.probe_targets`（默认 `223.5.5.5:443`/`1.1.1.1:443`）、
  `network.probe_timeout_seconds`（1.5）、`network.probe_interval_seconds`（5.0，低于 1s 夹紧）。
  **非法/空配置回退默认并 WARNING**；企业网封 443 时改探测目标是唯一正确解法（堵端口
  ⇒ 误判 `offline`，不是“软件坏了”）。服务端不读取这三键。
- **改探测参数需重启**：网络服务在 `MainWindow._setup_network()` 首次创建时快照配置，
  运行期不热更新（避免探测参数抖动）；横幅「重试」只清站点失败集合 + 立即探测一次。
- **`.env` 来源 = 解析后的 config 目录**：便携态 `exe 同级/config/.env`；优先级
  **系统环境变量 > `.env`**；文件缺失静默、读取失败 WARNING 不阻断。onefile 的
  `_MEIPASS`/exe 同级旧位置**不再读取**（历史实现 `load_dotenv(dirname(__file__)/.env)`
  在 onefile 下恒指向 `_MEIPASS`，exe 同级 `.env` 永不生效）。开发态保留仓库根 `.env` 回退。
- **UI 节奏常量不再散落**：`pilotstd/ui/timing.py` 集中首探延迟/retry drain 周期等
  （`FIRST_NETWORK_PROBE_DELAY_MS=1500`、`RETRY_DRAIN_INTERVAL_MS=60000`）；探测本身
  （目标/超时/周期）是用户配置项，UI 启动让路属内部调度，不暴露成配置。
- **自更新仍写 exe 目录（明确不改）**：`ui/workers/update_download.py` 替换 exe 本身，
  写入位置受更新机制约束；目录不可写已有「换可写目录」提示，Authenticode 签名验证为后续 P3。
  `SUPERUSER` 默认 `superadmin`（server 模式）语义本批未改。
- **同类复核（`pilotstd/ui/**` 内 `sys.executable|__file__|_MEIPASS`）**：数据路径仅
  `_run_main.py` 1 处（已修）；资源路径 `_theme_ops.py` 2 处（assets，允许 `_MEIPASS`）；
  更新器 `update_download.py` 1 处（属更新机制，文档标注）；其余命中为 `frozenset`/
  `is_frozen()` 判定，不涉及路径推导。
- **守护**：`tests/gui/test_run_main.py::TestEnsureDownloadsDir`、
  `tests/unit/platform/test_network_probe_config.py`、`tests/unit/platform/test_network_state.py`、
  `tests/gui/test_network_banner.py`、`tests/test_main_boot_paths.py::TestEnvLoading`。

## 站点能力书边界（2026-12-04，v0.266.0，能力书 v3）

- **`unknown` 不是错误，缺省才是错误**：`config/site_capabilities.yaml` 升 schema 3.0 后，
  v3 必填字段必须存在；代码/文档无法确认的能力值一律写 `unknown`（如 `anti_crawl`、
  `supports_download`、`measurement_status`），**不允许省略字段**——`unknown`（未确认）与
  缺省（忘了写）必须在数据上可区分。G-059 门禁按此口径校验。
- **测量口径**：`status.measurement_status` 三态 `measured/declared/unknown`——
  `measured` 必须有 `measured_at` + `sample_size>0`（G-059 强校验），`historical_hit_rate`
  当前 24 站全为 0.0 且 `measurement_status=unknown`（从未实测，不是「命中率 0%」）；
  实测方法与回填流程见 `docs/plans/2026-12-04-adapter-capability-measurement.md`。
- **能力 ≠ 可达**：`capabilities.name_search`（适配器接受名称/关键词输入，18/24 为 true）与
  `capabilities.query_modes.name`（名称查询经 v2 路由端到端可达，仅 `njbz365` 为 true）是
  两个口径。17 个适配器"能力存在但名称查询不可达"是 v2 路由的已知缺口，能力书如实记录，
  当前**不改路由行为**；聚合关键词查询另受 `query.aggregate.keyword_sites` 白名单约束。
- **下载边界**：`supports_download` 描述适配器是否声明可下载（`is_downloadable`），
  但下载链真实出口只有 `openstd_download`（GB 家族；按标准号判定，与来源站无关）；
  `unknown` = 适配器未显式声明（`QueryResult` 默认 True 但未验证）。
- **单一事实源**：能力书是 YAML，`docs/reference/adapter-capabilities.md` 由它生成（禁止手改）。
  Web（路由/聚合）与 Win（聚合窗口打包）读同一份文件；旧读取方只读 v2 旧字段，
  v3 新字段对旧读取方无影响。
- **实测边界**：本批只在 lane 内做代码/文档取证，**未联网实测**；`rate_limit` 来自
  `site_config` 画像（不是实测 QPS），`timeout_seconds` 是代码中的请求超时（不是实测 P90）。

## 能力书回写与热加载边界（2026-12-06，v0.271.0，P0）

- **能力书在挂载卷，不在镜像里**：`docker-compose.yml` 把 `./config:/app/config` 挂进容器，
  镜像内 `config/` 只是构建快照。**手工 `docker exec` 改容器内 YAML 会随容器重建丢失**，
  且属红线「不改容器」范畴 ⇒ 能力书变更只走受控维护 op（dry-run → 人工批准 → apply）。
  旧手工路径在 P0 **标停用**：手工 `cp`（无备份/审计/回滚）与
  `scripts/backfill_capabilities.py`（只改 2 个 status 字段、PyYAML dump 丢注释）不再作为
  能力书更新方式；Win 便携包的能力书仍随发版携带。
- **实测输入目录**：**卷优先、镜像回退**（v0.272.0）——数据卷
  `<data>/capability_measurements/<run_id>.json`（Docker `/app/data/`；**不放 `config/`**）优先；
  卷缺该文件时读镜像内置 `pilotstd/data/capability_measurements/<run_id>.json`
  （Docker `/app/pilotstd/data/`）。两处同名 hash 不同 → 422 `measurement_conflict`（不猜）。
  仓库提交**转换后的程序契约 JSON**（由 `scripts/ops/convert_capability_measurements.py`
  从 DSH raw 生成，raw 不入库）；开机由 bootstrap 只补不覆盖地播种到数据卷。
  结构与两轮聚合规则见 `docs/ops/capability-measurements.md`。
- **热加载是进程内行为**：查询引擎 `RoutingService` 单例按 `(path, mtime_ns, size)` 失效重建，
  op apply 后**无需重启容器**即生效；但多副本/多 worker 部署时各进程有各自缓存（写回对其它
  进程在下次 stat 时生效）。聚合服务端与 Win 聚合工厂每次新建 `RoutingService`，天然读最新
  文件；Win 端不跑维护 op，能力书随发版更新。
- **失败边界**：op 内先文件备份（`site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`）→ ruamel
  round-trip 写 `.tmp` → `os.replace` → 强制热加载；写盘/热加载失败自动恢复 `.bak` 并返回
  5xx。人工回滚 = 用响应 `backup_path` 覆盖 YAML（无需重启）。审计动作
  `CAPABILITY_BOOK_APPLY` / `_FAILED`。
- **注册与依赖边界**：文件型 op 只在 Docker `lifespan` 注册（不启动 lifespan 的测试/工具链
  仍看到原 3 个 op），注册失败只 `logger.error` 不阻断启动；`ruamel.yaml` 是 **Docker-only**
  依赖（`docker/requirements-docker.txt` 锁 `>=0.18,<0.19`），Win 继续 PyYAML 只读、不打包。

## 能力书版本 / 启动覆盖 / 测量双源边界（2026-12-07，v0.272.0）

- **`book_version` 是文件版本契约**：`config/site_capabilities.yaml` 顶层 `book_version: "YYYYMMDD.N"`
  （N≥1，同日递增、跨日重置）；G-059 校验必填/格式/真实日期；G-060 生成文档同步显示。
  **schema 仍 3.x**（字段名变化不改 schema 主版本）。
- **启动覆盖策略（`docker/bootstrap_capabilities.py`）**：entrypoint 在 config 目录准备后、
  DB 初始化前以 root 调用。镜像版本 > 卷 → 备份卷（`site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`）
  → 覆盖 → 日志 `old -> new`；镜像 <= 卷 → 不动；同版本但内容 sha256 不同 / 任一侧版本非法
  → **ERROR 日志，继续用卷**（不拒绝启动）；旧卷无版本按 0/旧处理（合法镜像会备份+覆盖）；
  **唯一拒绝启动**的条件 = 「卷里没有能力书 + 镜像里也不合法」。播种/IO 失败只记 ERROR 继续启动。
- **回写不会回退**：`capability_book_apply` apply 成功时把顶层版本写为
  `max(当前, 镜像)+1`（同日 N 递增/跨日 .1；取不到镜像退回当前+1），因此回写后的卷版本
  始终 > 镜像版本，重启 bootstrap 不会用旧镜像覆盖。apply 失败自动用 `.bak` 回滚（含版本号）。
- **`/api/health` 只读字段**：`capability_book: {version, source(volume|image|none), valid}`
  ——读卷优先、卷无则镜像；版本非法如实标注 `valid=false`；读取失败不阻塞健康检查。
- **实测 JSON 随镜像 + 双源读取**：镜像 `pilotstd/data/capability_measurements/*.json`
  （`COPY pilotstd/` 覆盖；仓库提交转换产物，DSH raw 不入库）；开机**只补不覆盖**播种到数据卷
  （同名同 hash 跳过；不同 hash 记 ERROR 保留卷）；op 读取**卷优先、镜像回退**，同名 hash 不同
  → `measurement_conflict`。上传走 `POST /api/maintenance/uploads/{run_id}`（admin+CSRF+审计，
  同名同 hash 幂等、不同 hash 409，不覆盖既有证据）。
- **时间戳不允许用 mtime**：程序契约 JSON 必带 `started_at`/`finished_at`（可带 `inferred`/
  `timestamp_source`）；raw 无时间字段时用 artifact 文件名启动时间 + 各行 `elapsed_ms`
  求和推导并标 `inferred=true`；本批两轮时间戳均为 inferred（来源见
  `docs/ops/capability-measurements.md`）。
- **测量字段名不再暗示先后**：`status.measurement_a`/`measurement_b` = 按 `finished_at` 排序的
  较早/较晚两轮（每块带 `run_id`/`started_at`/`finished_at`/`inferred` + 计数）；旧字段
  `measurement_round1/2` 已迁移并废弃（G-059 拒绝旧名）。
- **Win 边界（2026-12-07 更新）**：`desktop/PilotStd.spec` 与打包结构**未改**（能力书 datas 原已存在）。
  Win 启动比对已落地（`pilotstd/platform/capability_book_bootstrap.py`，规则与 Docker
  `bootstrap_capabilities.py` 逐条一致）：exe 同级**用户书** = 卷，`_MEIPASS/config/` 包内书 = 镜像；
  用户缺失+包内合法→播种；包内版本更新→备份 `.bak.<YYYYMMDDHHMMSS>` + 原子覆盖；包内<=用户→保留；
  同版本异 hash / 任一侧版本非法→ERROR 保留用户；旧用户书无版本按 0/旧处理；**唯一拒绝启动** =
  用户缺失+包内非法；只读 U 盘播种/备份 IO 失败只 ERROR 继续启动。
  比对成功后 `main.py` 把查询路由能力书路径 override 到用户书（Docker「卷优先」语义；桌面聚合搜索
  本就 exe 同级优先）；`--selfcheck` 新增 `capability_book:version` 校验包内 `book_version`。
  **双实现边界**：Docker 脚本禁 import pilotstd、Win 禁 import docker，故存在两份实现；
  `tests/test_win_capability_book_bootstrap.py` 的跨实现矩阵测试锁同规则（改一侧必须同步另一侧）。
  Win 不参与实测 JSON 播种（测量证据仅服务端）。

## 手动触发任务历史边界（2026-12-05，v0.267.0）

> **2026-12-06 复核（重要）**：生产最终 `task_execution_history` 中 manual 行**存在**
> （151827/151841/151852 等）；当时“没有 manual 行”是读取时机过早/未看到后续行，
> **根因未证实**。下述缓存/兜底链修复按**防御性保留**，不得当作已证实根因引用。

**生产实证（证据等级中高）**：v0.266.0 部署后 4 次 `POST /api/validity/name-backfill/run` 均
`started=true`，空名 29→16→13→12，但 `task_execution_history` 的 `validity_name_backfill`
没有 manual 行（`ORDERY BY id DESC` 最大 id 未变），同期 cron 行正常；NAS 06:55 后不可达导致
06:42 之后日志缺失，无法进一步定位到具体 SQL 异常。

- **根因链**：`task_status._record()` 对 `write_execution_record()` 异常只 `logger.exception`
  静默吞掉（无重试/补偿/失败可见）；`task_history._get_db()` 每次写库新建 `Database`
  （pragma + 迁移 checksum + 新连接），后台线程/网络卷上比调度器复用的长连接脆弱。
- **不可再犯**：手动/一次性任务成功后必须能在 `task_execution_history` 按 `trigger='manual'`
  查到；写库彻底失败必须有 ERROR 日志 + 可从 `<data_dir>/task_history_spool.jsonl` 追溯/补写，
  **不得静默丢行**。
- **修复契约**：`write_execution_record()` 返回是否落库；失败依次「独立连接直写 → spool」；
  `_record()` 失败记 ERROR 且内存缓存 `history_write_ok=false`；`flush_execution_record_spool()`
  自动补写；手动入口在调度器导入/调用失败时同步补 `trigger=manual` error 行。
- **验证**：真实后台线程测试（`tests/test_manual_backfill_history.py`）断言 manual 行存在、
  counts/summary 与 cron 同口径；注入写库失败断言 spool + ERROR + 补写回库。
- **回滚**：回退 `task_status.py` / `task_history.py` / `task_history_fallback.py` 即可；
  spool 文件可人工删除（只含待补写的执行历史行，不是业务数据）。

## 分部族名回填边界（2026-12-05，v0.267.0，迁移 v84）

- **语义红线（用户拍板）**：**禁止**把分部标准（如 `GB/T 713.1-2023`）的「第1部分…」名称直接
  写到基号行（`GB/T 713-2023`）——错误语义会传播到聚合/通知/导出。只允许写**族名**
  （剥离尾部 `第N部分…` 后缀）+ `std_name_source='sub_part_inferred'` 标记。
- **有界候选**：只有「基号无 part + 语义白名单代号族（GB/GB/T/GB/Z/HG/T/SH/T/JB/T/SY/T/
  NB/SH/T/YB/T/AQ/T）+ 编号/年份为正」才试**唯一** `.1`（`PART_FAMILY_PART=1`）；不试
  `.2/.3/...`，不盲拼任意基号；非白名单代号（如 ISO/Q 企业标准）连请求都不发。
- **失败不静默**：候选未命中 ⇒ `reason_code=index_missing_part`；命中但名称无「第N部分…」
  后缀 ⇒ `sub_part_name_unresolvable`（不写）；两者进回填 stats（`reason_codes`）与任务摘要。
- **不覆盖人工**：`write_std_name(..., source=...)` 仍只填 `std_name` 为空的行；人工/已有名称
  原样保留（`std_name_source` 也不改）。
- **回滚**：`UPDATE standard_validity SET std_name='',std_name_source='' WHERE std_name_source='sub_part_inferred';`
  （v84 列可空；只回滚本机制写入的族名，不动其它来源）。
- **仍可能补不到的**：站点未收录年/分部（如 `GB/T 713-2025` 的 `.1` 未收录、`HG/T 20646/21559`
  系列站点未收录）——这是站点覆盖问题，不是代号/语义问题。

## 标准有效性脏数据清洗边界（2026-12-05，v0.267.0）

- **只删无意义脏行**：`standard_validity_dirty_cleanup` 的 action 只有 `delete_row`——
  `" 19001-2020"`（前后空白/缺代号）、`WORD 3503-2017`、`WORD 3543-2017`（非法前缀）这类
  记录**不是标准号**，不猜、不改其他行、不动 `file_index`/公告/下载/标准表。
- **必须先 dry-run**：op 不自动执行；plan 返回 `id/原值/模式/动作` 与 `scanned/clean/by_pattern`
  （正常标准号不命中是“不误伤”的证据），apply 必须带 `plan_token` + `confirm=true`，
  自动备份 + 域审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE 同事务。
- **幂等/回滚**：删除后再次 dry-run 计划为空；回滚用 apply 响应的 `backup_file` 恢复备份。
- **运行手册**：`docs/ops/2026-12-05-name-backfill-ops-runbook.md`。

## Win UI i18n 边界（2026-12-05，v0.268.0，P1-C）

- **只转「UI 可见文案」**：设置页占位符/复选框/表单标签、菜单与工具栏 `setToolTip`、对话框标题与按钮、
  状态栏/任务中心/汇总分栏、导出清单与诊断报告、工作线程错误提示、欢迎页 HTML 全部走
  `pilotstd/i18n/{zh_CN,zh_TW,en}.json` 三语键；f-string 改 `_("key").format(...)`。
- **日志类不转**：`logger.*` / `log.*` 等日志实参、进度日志标签仍保留中文，按既有
  「日志不 i18n」边界逐行加 `# i18n-allow: 理由`（G-047 只拦新增；G-061 显式排除日志调用实参）。
- **数据键不动**：`pilotstd/ui/table_constants.py` 的 `WORK_COLUMNS` 10 个中文列名仍是
  行字典/导出/会话持久化的**数据键**（`row_data[WORK_COLUMNS[c]]`），显示侧已统一走
  `WORK_COLUMN_KEYS` + `_()`；**数据键英文化迁移另立项**（会牵动导出/会话兼容，不在本批）。
- **配置值 ≠ 显示名**：`appearance.theme` 仍是中文数据值（经典白/暗夜黑/护眼绿/科技蓝），
  `appearance.icon_theme` 仍是英文内部键；设置页显示名经
  `settings_io_flow_engine.THEME_OPTIONS` / `ICON_OPTIONS` 的 i18n 键翻译，保存回写数据值。
  视觉令牌/QSS/字体属另一 lane，本批不改。
- **CLI / `main.py` 不在本批范围**：`pilotstd/cli/**` 与 `main.py` 的 argparse/控制台输出按既有
  CLI 用户通道保留中文（tests/cli 断言 stdout），仅 `pilotstd/ui/**` 纳入 G-061。
- **门禁 G-061**（`scripts/check_win_ui_i18n_literals.py`）：AST 扫描 `pilotstd/ui/**`，
  排除 docstring/属性 docstring、日志调用实参、`# i18n-allow` 行、`_()/tr()` 包裹；
  整文件豁免仅 4 个非 UI 模块（`_self_check.py` 开发自检、`table_constants.py` 数据键、
  `themes.py` QSS、`download_flow_engine.py` 阶段 2 纯逻辑，理由在
  `scripts/win_ui_i18n_baseline.json`）。**新增 UI 文案必须三语同步**，否则门禁 exit 1。

## 设置默认值单源边界（2026-12-05，v0.269.0，Win P1-D）

- **单源口径**：设置页默认值只认核心 `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`；
  UI 侧 30 键子集定义在 `pilotstd/ui/core/handlers/settings_defaults.py`，
  `SettingsConfigIOEngine.DEFAULT_*` 由它派生（键集/公开属性不变）。UI 文件不得再手写默认值
  字面量；核心缺键/类型异常在导入期显式失败。
- **`storage.root_dir` 展示文案 vs 核心默认（未改文案）**：核心默认 `~/标准`；设置页占位符
  `settings.storage.root_placeholder`（三语键）仍写"默认为当前用户文档目录"，
  `docs/guides/用户帮助文档.md` 也仍写"用户文档目录"。本批只把**默认值**收回核心
  （加载/清空保存的兜底均取 `~/标准`，不再用 `QStandardPaths` 文档目录），
  **占位符与帮助文案未改**——i18n 已收口，改产品文案需另批，故"提示"与"实际默认"暂不一致。
- **`storage.downloads_dir` 可空语义**：核心默认 `None` = 未设置；设置页文本框用空串展示，
  保存时空串回写 `None`（不写 `""`）。下游消费方必须按"`None` 或空串 = 未设置"处理
  （Docker `GET /api/settings` 对未设置值仍返回 `null`，这是改造前就存在的口径）。
- **`_fill_missing` 的 None 特例只服务设置页 4 组**：`defaults[key] is None` 视为"不约束类型"
  并保留数据原值（否则用户显式路径会被替换成 `None`）；非 None 默认值仍走严格
  `type(val) is type(default_val)`。`validity.first_execution` 等其它核心 None 默认键
  不在设置页 30 键内，不走本路径。
- **第三套默认值未收口**：`pilotstd/core/config/settings_schema.py` 的 `SCHEMA[].default`
  是 Web 动态表单的字段默认（`storage.root_dir=""`、`storage.downloads_dir=""`、
  `scan.skip_folders=[]`），与核心出厂默认并不一致；本批不涉及 Web/核心 schema（不改核心默认值，
  不在范围），若后续统一应由 schema 侧派生或另立 lane。
- **示例提示 ≠ 默认值**：`network.proxy` 占位符 `http://127.0.0.1:8080` 只是格式示例，
  核心默认是 `""`（直连）；业务 URL/端口配置化属 P1-E lane，本批不碰。
- **守护**：`tests/gui/test_settings_defaults_single_source.py`（单源/漂移/派生失败/零 Qt/
  依赖方向/设置页未改保存不回写核心默认）；`tests/gui/test_settings_io_flow_engine.py`
  既有用例期望值同步核心默认。


## 门禁依赖边界（2026-12-05，v0.270.0 G-062）

- **硬规则**：门禁脚本（`scripts/check_*.py`，含 `scripts/ops/check_*.py`）**不得在运行期
  import 被测业务代码**（`pilotstd.*` / `docker.*`），也不得用 `importlib.import_module` /
  `__import__` / `runpy.run_*` / `exec` / `eval` 间接加载。门禁一律 AST/文本解析；
  允许标准库/工具库（`ast`/`json`/`re`/`pathlib`/`sqlite3` 只读 schema 或内存 DDL 回放/`yaml`）。
  机械判定：`scripts/check_gate_ast_only.py`（G-062，`check_all.sh --fast` + CI `repo-compliance`）；
  违规 exit 1、扫描根缺失/门禁脚本语法错误 exit 2；**例外清单为空**。
- **为什么**：同类病已发生两次——G-059 能力书门禁 import 适配器缺 `httpx`（PR #155 假红）、
  i18n 完整性测试 import UI 缺 `PyQt6`（PR #159 假红）。病根是「门禁把被测代码的依赖环境
  变成自己的前置条件」，在 CI 精简作业里表现为与本检查无关的假红。
- **本批改造的 5 个门禁**（改造前后检查语义/exit code 不变）：
  `check_docs_drift.py`（配置键/事件/状态 AST 读，`notification.rules.*` 由 `EVENT_SPECS` 复算）、
  `check_g_012_sql_schema.py` + `check_schema_consistency.py`（`scripts/_schema_static.py`
  静态复算迁移链 → 内存 sqlite3 回放；45 表/451 列与真库逐列一致，临时库与 `Database` import 全部移除）、
  `check_g_025_adapters.py`（`ADAPTER_TYPE_MAP` + `DISPLAY_NAME` 静态读，不再需要 `PYTHONPATH`）、
  `check_channel_schema_parity.py`（`CHANNEL_SPECS` / `manager._CHANNEL_CLASSES` 派生结构 /
  渠道类 `get_config_schema()` 返回形态静态互证，`pilotstd.i18n.t` 依赖消除）。
- **边界（有意不做的）**：`scripts/gen_*.py` / `scripts/ops/*`（非门禁）不在 G-062 强制范围；
  一旦其接入门禁入口，按门禁口径要求。门禁引用的 `scripts/_*.py` 工具模块同样只依赖标准库与本目录工具。
- **守护**：`tests/test_check_gate_ast_only.py`（18 例）+ `tests/test_gate_ast_refactors.py`
  （14 例：真库 oracle 等价 + 硬阻断 `pilotstd`/`docker` import 的子进程仍 exit 0）。
- 规则全文与例外审批：`docs/governance/gates.md`「门禁依赖边界（G-062 硬规则）」。

## config/ 挂载卷边界（2026-12-06；2026-12-07 v0.272.0 更新）

**v0.272.0 起能力书不再「只缺失才播种」**：entrypoint 调
`docker/bootstrap_capabilities.py` 按 `book_version` 比较镜像/卷——镜像更新则**备份后覆盖**
卷（同版本 hash 不同/版本非法只记 ERROR 继续用卷）；其它 `./config` 文件仍**发版不更新**
（`config.json`、`docker_creds.json` 等只在卷里有）。Win 能力书仍随 exe，两者不能互相替代。

- `./config:/app/config` 是挂载卷（`docker-compose.yml`），镜像内 `config/` 被宿主目录遮蔽；
- 能力书：卷缺失 + 镜像合法 → 播种；镜像 `book_version` 更新 → 备份
  `<yaml>.bak.<YYYYMMDDHHMMSS>` 后覆盖；镜像 <= 卷 → 不动；同版本 hash 不同 / 版本非法 →
  ERROR 继续用卷；**只有「卷缺失 + 镜像也不合法」才拒绝启动**（详见上一节 v0.272.0 边界）；
- 镜像 defaults 仍由 `docker/Dockerfile` 的 `COPY config/site_capabilities.yaml
  /app/config-defaults/site_capabilities.yaml` 提供（对比基线）；
- 运行时读挂载路径：`aggregate_factory.py:39`、`router_v2.py:503` → `/app/config/site_capabilities.yaml`；
- Win 读 `_MEIPASS`，exe 同级优先（`aggregate_factory._frozen_capabilities_candidates()`），
  需换 exe 或用户手动放同级文件；Win 不参与启动比对/测量播种（本批只 Docker）；
- 影响 `config/` 下其它文件：`config.json`（运行时配置，仅卷里有）、`docker_creds.json`
  （凭证，仓库仅占位）——发版均不更新。

**能力书回填生效流程**：两轮实测判据（时间戳口径见 `docs/ops/capability-measurements.md`）
→ 聚合规则（按 `finished_at` 写 `measurement_a/b` + aggregate，标 unstable）→ 生成 YAML →
本地 G-059/G-060 校验 → 提交 PR → **备份 NAS 卷文件（记录 sha256 前后值）→ 覆盖 → 重启容器**
（或直接走 upload + `capability_book_apply` 受控 op）→ 验证 `measurement_status/measured_at` +
`/api/health` 的 `capability_book.version/source` + 抽样 2 条查询选站行为未变。回滚恢复 `.bak`
+ 重启即可，不需要回镜像；发版但卷未更新时生产不会生效（最常见误判）。

## 反代子路径部署边界（2026-12-07，#10）

**问题**：应用只能根路径部署。`web/src/api/http.ts` 把 `baseURL` 写死 `/api`，
`web/src/router.ts` 用 `createWebHistory()` 无 base；后端 `FastAPI(...)` 未设 `root_path`、
不读 `X-Forwarded-Prefix`。挂在 `https://host/pilotstd/` 时：浏览器请求 `/api/*` 与 `/assets/*`
落到站点根（反代 location 之外）⇒ 404；FastAPI 生成的 OpenAPI/重定向也是根路径形态。

**修复（两层坐标系严格分开）**：

| 层 | 机制 | 说明 |
|---|---|---|
| 浏览器/URL | 构建期 `VITE_BASE_PATH`（默认 `/`） → Vite `base` | `VITE_BASE_PATH=/pilotstd/ pnpm build`；`index.html` 资源、`import.meta.env.BASE_URL` 全部带前缀 |
| 浏览器/API | `resolveApiBaseUrl(import.meta.env.BASE_URL)` | `/` → `/api`；`/pilotstd/` → `/pilotstd/api` |
| 浏览器/路由 | `createWebHistory(import.meta.env.BASE_URL)` | `/pilotstd/` 下 `/pilotstd/task` 剥基址后匹配 `/task` |
| 后端 URL | `X-Forwarded-Prefix` 请求头（或部署级 `PILOTSTD_ROOT_PATH`） → `scope["root_path"]` | 只影响 `url_for`/OpenAPI `servers`/重定向；**不重写 `scope["path"]`**（路由仍是 `/api/*`） |
| 后端文件路径 | `storage.inbox_dir`（`/inbox` 等容器绝对路径） | **永远不拼 URL 前缀**；`/api/auto` 的 `auto_run(root_path)` 用容器路径 |

**反代必须这样做**（前缀由反代剥掉再转发；应用侧路由表不含前缀）：

```nginx
location /pilotstd/ {
    proxy_pass http://192.168.1.18:9028/;          # 末尾斜杠 = 剥掉 /pilotstd/
    proxy_set_header X-Forwarded-Prefix /pilotstd; # 应用据此生成对外链接
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

- 若反代无法注入该头，容器环境变量 `PILOTSTD_ROOT_PATH=/pilotstd` 等价（同样只影响 URL）；
- 反代**不要**保留前缀直接转发 `/pilotstd/api/...`（应用只认 `/api/*`，会 404）；
- `X-Forwarded-Prefix` 属不可信输入：`docker/middleware.py::normalize_prefix` 只接受
  `/段(/段)*` ASCII 形态，拒绝协议/查询串/片段/空段/`..`，多级代理取第一个。

**验证**：`tests/test_reverse_proxy_subpath.py`（24 例：前缀白名单/中间件只改 URL/
`/api/auto` 收到 `/inbox`/真实 app root_path 接线）；Web `http.test.ts` 的基址推导。
命令：`python -m pytest tests/test_reverse_proxy_subpath.py -q`；子路径构建后检查
`web/dist/index.html` 的资源前缀（`VITE_BASE_PATH=/pilotstd/ pnpm build`）。

---

## 非 GB 下载出口边界（2026-12-07，#11）

**现状**：下载侧原来只有 `openstd_download`（GB 全文）。本批新增第 2 出口
`cqis_download`（重庆标准信息平台，**DB50/DB50/T 地方标准全文 PDF**，官方免费、无需登录），
其余非 GB（AQ/HG/SH/ASME…）仍"无下载适配器"——不要据此以为所有行标都能下。

**链路（2026-12-07 真实联网实测，代码见适配器模块 docstring）**：

1. `POST http://db.cqis.cn/LocalStandard/GetDB50ShareList`，
   form `queryJson={"FinishCode":"<标准号>",...}` + `page=1&rows=20`；
2. 响应 `rows[]` 逐行匹配 `Project_FinishCODE`（归一化后精确相等，不能取首行）；
3. `GET {BASE}{AttachmentUrl}` → 全文 PDF；`DB50/T 950-2026` 实测 **218,475 B / `%PDF-1.7`**。

**路由与能力判定（schema 不变）**：

- `_find_adapter` 第 2 步走 `capability_service.resolve`：`CODE_TO_DOWNLOAD_SITE`
  把 `DB50`/`DB50/T` 映射到 `cqis_download`（**按标准代号，与来源站无关**：
  无论查询落在 cqis/dbba/std_gov 或手工无 source_site 都能下）；
- 能力表（迁移 v77）seed 冻结为「openstd/GB」，本批**不升级 schema、不改迁移**；
  表未命中时由代码兜底返回 `full_text`，表将来补齐新出口行后自动让位（表命中优先）；
- GB 仍强制 openstd；采标 GB 仍按 `ADOPTED_SKIP_MESSAGE` 跳过；其它非 GB 仍
  `no_adapter_for_std_type`。
- 失败分类复用 `pilotstd/download/failures.py`：未收录/无附件→`not_found`（终态），
  请求失败→`network`（可重试），其余→`other`；重试队列/审计/API 契约全部复用现有实现。

**验证**：

- 离线：`python -m pytest tests/download/adapters/test_cqis_download.py
  tests/test_download_engine_capability.py tests/test_cqis.py -q`；
- 真实联网（可复现，非 CI）：用 `CqisDownloadAdapter()` 对 `DB50/T 950-2026` 调
  `download()`，断言返回字节 >100KB 且以 `%PDF` 开头；
- GB/openstd 零回归：`tests/download/adapters/test_openstd_download.py` 全绿。

---

## GB/T 713.7-2023 文件去向（2026-12-07，#4，只读）

**结论：在盘**。证据链（全部只读，未写生产库/未改文件）：

| 证据 | 内容 |
|---|---|
| 磁盘（NAS 库共享盘） | `Y:\standards\GBT 713.7-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf`，**1,547,184 B**，SHA256 `F1D6B7BC…FFB8A`；同目录 713.1~713.6/713.8 齐全 |
| 映射校验 | `file_index` 已知行 `/standards/GB 国家标准/过期作废/GB 713-2014 …pdf` 在 `Y:\standards\GB 国家标准\过期作废\` **逐字存在**；`Y:\standards\.recycle\expired_orphans\20261201_*` 与归档对账产物同名 ⇒ `Y:\standards` 即容器 `/standards` |
| `file_index`（既有只读 SQL，2026-12-06） | **无 `GB/T 713.7-2023` 行**；仅有 `GB 713-2014`（id=3599，过期作废目录） |
| `download_queue`（既有只读 SQL，2026-12-06） | 该标准号 **0 行**（本机从未下载过它） |
| `announcement_record`（既有只读 SQL，2026-12-06） | 3 行：id=1887951 `matched=1`（2023-08-06，`stale`）、id=2232731/2232778 `matched=0`（2026-07-31，重复/解析异常） |

**判读**：文件真实存在于标准库共享盘，但**不在 `file_index`**——它落在库根目录
（`/standards/` 根，不在 `GB 国家标准/` 归档子目录），属"文件在盘但未索引"，
不是"文件丢失"。检索/状态页按 DB 查不到它属预期。

**后续（需写窗口，本批不做）**：把该文件移入规范归档目录并重扫索引（受控操作）；
在此之前它无法通过标准状态/检索入口命中。**不要**手工插 `file_index` 行——以重扫为唯一口径。

**2027-01-02 复核状态（未新增生产读取）**：本节的“在盘/在库根”是 2026-12-07 的只读快照；
2026-12-14 `root_relocation` 的 900 条分类清单不含 713.7（也不含 713.1–713.6/713.8），且归位后库根为 0；
`scan_and_index` 的补行要求四要素（含 sha256）全命中，`standards id=1169` 的 `sha256=e342…` 与盘上 `f1d6…` 不一致不会自动修。
因此**当前状态需在窗口只读复核**（盘上路径/hash、`standards id=1169`、`file_index`），并待用户拍板以哪份为准、走归档入口还是新增库根导入 op、是否处理同族。登记为开放项 **DEP-05**，不重做 12-07 的盘点结论。

**2027-01-02 已实现受控 op（生产未执行）**：用户口径确定为“先只读复核；以盘上为准并处理
713.1–713.6/713.8；方式选新增受控库根导入 op”。落点为 `root_standard_import`
（高风险、apply 前自动备份、dry-run 只读盘点、`replace_stale` 附 `basis` 证据、歧义进
`needs_review`），设计与恢复边界见[维护操作模块文档](../architecture/modules/maintenance.md)
的「库根标准 PDF 导入 `root_standard_import`」节。**本批只做本地实现/测试/提交，未部署、
未对生产执行 dry-run/apply**；窗口仍需以该 op 的 dry-run 复核盘上/库状态后再确认，DEP-05
不因本实现关闭。

## 测量/能力书/备份保留边界（2026-12-07）

- **测量 artifact 原生时间戳**：`measure_adapter_capabilities.py --live` 产物顶层自带
  `started_at`/`finished_at`（ISO 8601 +08:00，失败也尽量写）；转换优先原生
  （`inferred=false`），仅历史 artifact 走「文件名 + elapsed_ms」推导。**禁止**用文件 mtime。
- **全链路 runner 边界**：`scripts/ops/run_capability_measurement_round.py` 默认**只 dry-run、
  绝不 apply**；`--apply` 不带 `--confirm` → exit 2（人工确认档）；`--apply --confirm` 才复用
  op 的一次性 `plan_token`。写回后的唯一证据是 `GET /api/health（capability_book.version）` 变化
  （apply 响应模型不含版本前后值），不一致即链路失败。admin 凭证只读环境变量、不回显。
- **陈旧告警边界**：`capability_book.measured_at/age_days/stale` 为**只读**标注，30 天阈值；
  参照取「`book_version` 日期」与「`status.measured_at` 最新日期」中**较旧者**；两者都缺 →
  `stale=null`（不可判定）。`stale=true` 时 `/api/health` 返回 **207/degraded** 作为告警信号
  （Docker healthcheck 仍 <400）；不写库。通知事件**本批不新增**（`D-45` + G-045
  四件套约束；health 高频调用不得发事件），外部监控轮询 health 字段即可。
- **备份保留边界**：DB 定时/手动备份与能力书 `.bak` 统一**最近 5 份**（第 6 个出现时删 mtime
  最旧）。迁移快照 `pre_migration_*`、未知文件、`.tmp` **一律不删**；少于 6 份/目录缺失 →
  零删除零报错。能力书裁剪两处同规则：容器启动 `bootstrap_capabilities.py` 覆盖前，
  以及 op apply 每次备份后由 `capability_book_writer.prune_backups` **立即**裁剪。
- **契约与测试**：`docs/ops/capability-measurements.md`（一条命令/三档/陈旧/保留）、
  `tests/test_run_capability_measurement_round.py`、`tests/test_measure_adapter_capabilities_artifact.py`、
  `tests/test_convert_capability_measurements.py`、`tests/test_api_health_cache_endpoints.py`、
  `tests/test_backup_retention.py`、`tests/test_bootstrap_capabilities.py`。

## 归档管道 v2：schema 85 软回滚边界（2026-12-09）

- v85 只**新增**表 `doc_index` 与 `file_index.file_status/missing_at` 列，不改既有列语义；
- **软回滚**：旧代码不 SELECT/INSERT 新表新列，回滚镜像到 0.273.0 不会因列缺失/多表报错；
  受控回滚可用 downgrade_v85()（DROP doc_index + 撤两列；SQLite 需 3.35+），非必需；
- 迁移前 Database 自动备份；不要用“回滚镜像”代替 down migration 做数据删除证明。

## 半套机制 B1：公告/查询边界（2026-12-09，schema 86）

- **公告失败只认 `fetch_failures`**：手动/定时/Win 流式三条路径都在失败出口写同一张表，
  `reason_code` 为 `network|auth|timeout|data_missing|permission|unknown`；系统**不再写**
  `data/announce_failures.json`（该文件无读侧，已删除写入）。~~Win 弹窗只给失败条数与原因标签，逐条明细以 Web 公告页/DB 为准——系统不做 Win 端失败明细列表。~~ **2026-12-20 WG-04 改判（v0.277.0）**：Win 公告管理面提供本机 `fetch_failures` 分页/筛选失败明细（含抓取与附件解析原因码），可人工标记已解决（仅 resolved=1，非重试、不删行）；无公告号字段故只按全局/来源/任务类型展示，不做公告级归因。
- **抓取超时只收敛、不强杀**：`fetch_task` 运行中超过 `announcement.fetch_timeout_minutes`
  （默认 60）由读侧置 `failed + reason_code=timeout`；Win 抓取线程守卫超时后只停止等待，
  后台 daemon 线程会在网络返回后自行退出——**系统不强制终止阻塞中的网络调用**。
- **手动抓取不推进 checkpoint**：按 `since_date` 补抓仍“不读不写 checkpoint”，避免把补抓
  起点写成增量水位；Win 流式抓取成功时才写 checkpoint（与定时同口径）。
- **查询批次不做断点续跑**：`batch_state` 只记录 `running → completed|failed` 审计行
  （`reason_code` 标识异常/重启中断），提供 `GET /api/query/batches/{batch_id}` 只读出口；
  **系统不承诺**中途续跑、阶段重入或按批次恢复下载。

## 半套机制 B2：归档/通知边界（2026-12-09，schema 87）

- **重启只收敛阶段内瞬态**：`pipeline_items` 的 `querying/downloading/normalizing/archiving`
  在启动时置 `failed + reason_code=interrupted`；`found/downloaded/normalized/pending`
  保留，供前端阶段级续跑——**系统不做**逐条断点续传/自动重放。
- **核心归档只在无 context 时补审计**：Web/Win 入口已有 `ARCHIVE_MOVE` 审计，核心
  `archive_standards()` 仅在 CLI/auto/watch/收藏链（无 context）时补一行
  `resource=core://archive`；**系统不保证**每个归档出口的审计字段完全一致（入口层更细）。
- **通知投递态只由发送出口写**：`delivery_status` 初始 `pending`，发送后回写
  `sent/failed`，关闭投递写 `skipped`；`reason_code` 只对失败行赋值
  （`network/auth/timeout/data_missing/permission/unknown`）。历史行保持 `pending/空码`
  （不可反推），读取端不得把历史 `pending` 当成“从未投递”的实时结论。
- **本地托盘失败不阻断渠道**：Win `desktop` 本地投递失败落一行 `channel=desktop` 的失败日志
  （含原因码），渠道投递继续；**系统不做**托盘失败自动重试。
- **Win 归档超时只停等待**：`archive.timeout_minutes`（默认 120）到期后 UI 结束本次任务，
  后台 daemon 线程在磁盘 IO 返回后自行退出；**系统不强制终止**慢盘/网络卷 IO。

## 半套机制 B3：收藏/调度边界（2026-12-09，schema 88）

- **收藏失败统一收敛**：正常失败与 `download_to_inbox` 异常共用 `_record_download_failure`：
  写 `favorite_downloads.reason_code` → 原子递增 → 达 7 次转 `abandoned` 并通知；
  异常路径不再永远停在 `failed`。**系统不做**自动无限重试（7 次是终态）。
- **取消收藏留审计**：`DELETE /api/favorites/{record_id}` 按状态写 `FAVORITE_REMOVE`
  （`mode=delete/cancel/delete_done`）；FK CASCADE 会同时删 `favorite_downloads` 队列行，
  **系统不做**取消后的下载补偿。
- **调度跳过也留历史**：APScheduler `max_instances=1` 的重叠跳过与 `misfire` 错过，
  都落 `skipped + reason_code=overlap|missed`；**系统不重放**被跳过的这一轮，也不改
  `max_instances` 默认值。
- **Win 任务队列原因码**：`task_queue.reason_code` 记录 `timeout|network|...|unimplemented`；
  “清除已完成”写 `TASK_QUEUE_CLEAR` 审计。**系统不保留**已清理任务行（真删）。
- **任务历史清理可追溯**：30 天/每任务 2000 条的硬删写 `TASK_HISTORY_CLEANUP`
  （删除计数、保留策略）；**系统不提供**已删历史的恢复/回滚。

## 半套机制 B4：配置/权限边界（2026-12-09）

- **配置有结构版本**：`meta.config_version`（当前 1）与 `meta.last_migrated_at` 在首次加载/落后时
  写入；键迁移（`ui.* → appearance.*`）仍幂等。系统**不做**配置降级迁移，也不保证旧版本程序
  能读新配置（回滚镜像前先备份 `config.json`）。
- **显式保存才审计**：`ConfigManager.save(audit=True)` 写 `SETTINGS_WRITE`（Win 设置页走这条）；
  热路径/内部记账默认 `audit=False`。Web `PUT /api/settings` 由 API 层审计，不重复。
- **API key 只读**：中间件对非 GET/HEAD/OPTIONS 一律 403（少量白名单 POST 除外）；
  `api_keys.scopes` 是历史列、**不参与授权**（`verify_api_key` 不读），系统不做按 scope 的最小权限。
- **审计失败可观测**：`write_audit` 失败不阻断业务，但累计 `get_audit_failure_count()` 并写 ERROR
  日志；会话清理删除过期 token 时写 `SESSION_CLEANUP` 审计。系统**不重试**失败审计、**不恢复**
  已清理会话。

## 半套机制 B5：下载/发布边界（2026-12-09，schema 89）

- **清理保留下载失败**：任务中心“清除已完成”删除 completed/failed/cancelled，
  但**保留 `task_type=download AND status=failed`**（失败列表/手动重试读同一张表）；
  审计 `TASK_QUEUE_CLEAR` 带 `preserved_download_failures`。系统**不保留**已完成/已取消行。
- **下载尝试台账只追加**：`download_attempts` 记录每次 failed/retrying/success/skipped，
  `task_queue` 仍是当前状态权威；历史尝试不回填（旧数据已丢，不伪造）。
- **发布有审计、无自动回滚**：`POST /api/system/update` 写 `RELEASE_UPDATE`
  （up_to_date/applied/failed + digest/restarted/error）；Win 自更新失败写 `UPDATE_FAILED`。
  回滚按 [`docs/ops/release-rollback.md`](../ops/release-rollback.md) 人工执行。
- **DB 迁移只向前**：没有 downgrade 脚本，禁止手改 `_schema_version`；回滚靠发布前备份恢复，
  恢复窗口内写入会丢失。系统**不做**自动数据回滚/双写补偿。
- **站点失败原因码来自文案分类**：`site_failed` 的 `reason_code` 由错误文案关键词归类，
  不是源站协议码；判不出归 `unknown`，页面显示“未知原因”而不是猜测根因。
- **NAS 元数据边界（2026-12-10）**：@eaDir、.@__thumb、#recycle 等 NAS 元数据目录不计入库内文件、不登记、不参与对账/回填；归档管道扫描统一排除。

## 账本可信度：登记被引用时必须核实（2026-12-10，schema 90）

- **三分判活**：任何“读登记做判断”的地方，必须先核实路径：
  1) 路径存在 + active → 重复，跳过；
  2) 路径存在 + missing → **复活**为 active，仍算重复；
  3) 路径不存在 → 死账，标 missing，**不算重复**。
  第 2 类必须复活，否则“新文件入库 + 旧账 missing”会制造两份。
- **统一入口**：判重只用 `find_live_by_hash` / `find_live_duplicate` / `filter_live_rows`；
  `find_by_hash` 保留给移动修复（旧路径本来不存在），不得再用于判重。
- **死账处理**：死账标 `file_status/status='missing'` 并留 `missing_at`；新文件正常入库到新路径。
  系统**不做**自动删除死账、不把死账路径当“已有文件”。
- **库根归位（D，schema 90）**：dry-run 五类互斥
  `relocatable + skipped_by_rule + undecidable + conflict + dup_at_target = 库根直接文件数`；
  apply 后库根 = 原数 − relocatable。目标目录必须来自 `get_folder_name()` 且已存在，不新建；
  同名不同内容 conflict、同 sha256 dup_at_target、无法解析/无登记 undecidable，均不移动。
  生产预检（2026-12-11，1,366）：**463 / 13 / 887 / conflict 3 / dup 0**；
  按规则 4 这 3 条 conflict 不覆盖、留原处，apply 移 **463**，库根 **903**。
  3 条冲突单独立项“正本替换”（ISSUE_LEDGER P2-19），**不属于归位 apply**。
  887 中 **40 条是图号误判 `parse_misclass`**（如 `45000CV-DP01-0002` 被解析成 DP0/DW0 假标准号），
  留原地、单列清单；0.274.13 已修解析器。
- **库根 903 是已知状态，不是故障**：13 条排除词 + 887 条 undecidable（847 解析失败 +
  40 图号）+ 3 条 conflict；不得为了“根=0”硬塞目录。
- **0.274.21（P2-17）用户新裁定**：库根 900 条按「工程资料 813 / 工程资料/图纸 41 / 标准图集 3 /
  征求意见稿 11 / 吊车性能 3 / 参考资料 28 / 0 字节 retire 1」确定性归位；代码已就绪、
  生产待部署后走 `root_dirs_init` → `root_relocation` dry-run/apply（**未执行前仍按旧 903 状态看**）。
- **归位事务边界**：`root_relocation_intents` 先写 pending → 移动 → 同事务改
  `file_index`+`standards.local_path` 或 `doc_index` → done；失败/崩按意图回退。
  系统**不做**跨文件系统自动迁移、不覆盖目标、不移动 undecidable 的 887 个
  （847 解析失败 + 40 图号误判）。
- **对账元数据**：对账/回填/文件列表统一按 `path_rules` 排除 @eaDir、.@__thumb、#recycle、
  @Recycle、_quarantine、_external；`disk_orphan_unregistered` 只统计真实业务文件。
- **判重口径**：重复按内容 sha256 判，不按标准号；同号不同名兄弟（P2-21，32 个）不得当重复合并。
- **替换动作**：replace 必须同步 `file_index` 与 `standards`（旧行退役/新行指向目标）；缺一即跨表不一致（P2-22）。

## 归位回滚（0.274.11）

- 入口：`POST /api/maintenance/root-relocation/rollback/dry-run`（单条 `intent_id` 或整批 `plan_hash`）
  → `POST .../rollback/apply`（`plan_token` + `confirm=true`）。
- 单条/整批/幂等：第二次回滚同一条返回 `already_rolled_back`，不重复移动/改账。
- 回滚动作：文件 target→source、校验 sha256、同事务复原 `file_index.file_path`+
  `standards.local_path`（或 `doc_index.path`），写 `ROOT_RELOCATION_ROLLBACK` 审计。
- 整批按 intent id 倒序；中途失败即停，已回滚条目保持 `rolled_back`，可再次执行。
- 系统**不做**跨卷回滚/覆盖：source 已存在且内容不同时拒绝并报错。


## 法规合规扩展 P1-A 边界（2026-12-21）

- flk 详情接口的 `content.children` 只有章/条标题目录，不含条文正文；新近条例实测 `content=null` 但官方 DOCX 仍可下载。正文只以官方 DOCX/PDF 解析为准，不能用目录节点或 `content=null` 判失败；未经多类样本验证前不宣称解析全覆盖。
- 法规源不注册为标准查询适配器：不加入 `ALL_ADAPTERS`/能力书/标准路由；标准查询链的站点数、排序、匹配与下载出口均未变。法规采集只写新增 `legal_*` 表。
- 迁移版本不得写死：本次分支临时为 v95，整合前须按最新 main 的 `CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 重新分配；旧迁移不可改。`legal_sync_run`/`legal_ingest_job` 及断点/增量调度留 P1-B，本批未建。
- 法规页/条款解析、1 QPS 持续吞吐与退避、其他类别文书及制度扫描件 OCR 复用均为未验证项（**2026-12-23 T2 另案已接通制度扫描件 OCR**；见下节），不写成已验证。

## 法规合规扩展 P1-B 边界（2026-12-21）

- `legal_sync_run`/`legal_ingest_job` 仅为法规同步台账；不启用默认调度（`legal.incremental.enabled`/`legal.reconcile.enabled` 默认 false），不设 full_sync_on_init；Docker 调度只读配置是否注册，不在部署时自动跑全量。
- 增量水位只认 `completed` 的 incremental run；`completed_with_failures`/paused/failed 不推进。`gbrq` 为空的历史条目由 reconcile 只补缺失 bbbs 兜底，不保证已知文档状态全部刷新。
- 同进程 single-flight 锁不提供跨进程互斥（单实例单调度器假设）；多副本需 DB lease 另案。`--retry-failed` 只重置 failed→pending、attempts 不清零、last_error 清空并记 notes。
- 真实 gbrq 样本仅 1 篇（生产安全事故隐患排查治理条例，4 次请求）；1 QPS 长跑、其他类别/决定类 DOCX 覆盖、部委来源、强制国标依据、LLM 仍未验证。

## Win 本地 OCR 打包边界（2026-12-23 修复）

- **已发布 v0.281.0 缺陷**：Win exe 缺 `rapidocr-onnxruntime`/`pypdfium2`，设置页可装模型但 `_create_local` 返回 None（仅 warning），本地 OCR 永远不可用（仅云端）；已用 Release 资产 SHA256 核对 + 真实 exe 设置/日志/公告域扫描 PDF 证实，修复分支 `fix/win-local-ocr`（基于 main）。
- **修复**：Win requirements 补 `rapidocr-onnxruntime==1.2.3`、`pypdfium2==5.14.0`（Docker 同版本）；spec 对 RapidOCR/ONNX Runtime/PDFium `collect_all`（datas/binaries/hiddenimports），缺依赖构建期失败；真实新 exe 重测公告域扫描 PDF 输出 OCR 文本；体积增量与证据见 `docs/audits/evidence/2026-12-23-win-local-ocr/`。仅修 Win 打包；Docker/Web 未变；仍不启用制度 OCR（T2 另案质量门决定）。
- Win 设置页“模型已安装”不等于运行库可用；排障看 `logs/app.log` 的 `local OCR dependencies not installed`。真实公告来源/扫码质量/长文档/多页耗时边界以 T1 证据为准，不声称全量 OCR 质量。
## 法规合规 v6.4 P1 修正边界（2026-12-22，部分完成）

- 已实现的是抓取层事实/新鲜度合同与使用层闸门纯函数；**未实现**全量后追平批次编排、队列 worker、自动抽样/告警、总预算/熔断自动转人工、多源同降排降级；不得写“P1 验收全过”。
- `usable_until` 是唯一新鲜度出口；`legal_witness_conclusion` 每文档每见证一行保证单行原子读；`state_generation` 任何 drift_mode/task_state/周期变化在同 UPDATE bump，旧代结论 stale；X3 首建 gen0 首批 gen0。
- 未新增/未执行 P2：部委来源 0 个、标准依据提供器未接；全量/1 QPS 长跑/其他类别 DOCX/lsyg xgwj/LLM 未验证照旧挂账。
- 本批未 push/未合 main/未发版；生产仍是既有版本。任务包要求 P1 验收全过才进 P2，故 P2 未启动。
## 法规合规 v6.4 P1 修正补齐边界（2026-12-22 最终）

- 已补齐 P1：双见证/generation/闸门服务、reconcile 漂移、统一 detail worker、周抽样生命周期、full 后 fill→sxx 两阶段追平、原子日预算、连续限流熔断与告警、多源轮转分配纯函数、property/feed 全枚举测试；证据见 `docs/audits/evidence/2026-12-22-legal-v64-p1/README.md`。
- 仍不得写已验证：全量 3.2 万未跑、1 QPS 长跑未验、其他类别/决定类 DOCX、lsyg/xgwj 全语义随旧账；P2 部委来源 0 个、Task 0 未取证、标准依据提供器未接；多源同降只有分配纯函数与单来源实测，多源真实降级顺延未验；worker/抽样/告警未接生产调度、真实长周期抽样与事件驱动重审未验；LLM/P4 未做。
- 本批只提交 feat 分支（不合并 main、不部署、不写生产、不开调度）；P1 已发布版本仍 v0.281.0（main 4d55d4ef）。
## 法规合规 P2-A SAMR + 标准依据提供器边界（2026-12-23）

- 已实现并单测：SAMR 四官方栏目列表/详情/正文（Task 0 真实取证）；`SourceHttp` 1 QPS/共享日预算/每响应 snapshot；`SourceSyncService` full/incremental/reconcile/batch、pause/resume/max_jobs、source_state/witness/generation；官方规章有效性目录唯一匹配（L2）与冲突/无匹配保持待确认；CLI `legal sources`/`--source` 动态/`--mode batch --manifest`/`legal validity-enrich`；Docker 调度入口（默认关）；标准依据单见证 provider（`standard_basis.py`）与 generation bump/disabled。
- 未验证/挂账：SAMR 全量 616 未跑、1 QPS 长跑未验、真实有效目录全量/匹配率未验；部委来源无 sxx，未启用 drift 三态采样（只写 list/detail 见证与 source_state）；`local_path` 批次未实现；规范性文件无状态目录保持待确认；标准公告旧链路未自动调用 `bump_standard_basis_generation`（需在刷新入口显式接线）；标准线仍无强制国标/P4/LLM。
- 默认关闭：`legal.ministry.enabled=false`、`legal.ministry.incremental.enabled=false`、`legal.ministry.reconcile.enabled=false`；未开启生产调度；P1 flk 配置/行为不变。
- 本批只在 `feat/legal-compliance-p1` 开发，不合并 main、不部署、不写生产；P1 已发布版本仍 v0.281.0（main 4d55d4ef，schema 96）。
## 法规合规 P2-A 收口补口边界（2026-12-23）

- 本轮已补：A5 local_path（HTML/DOCX 单测+CLI manifest 测；PDF 解析实现但未做真实 PDF 样本）；标准公告刷新同事务 bump（成功/回滚测试）；SAMR 有效性目录定期重跑与 generation 失效链（单测覆盖 changed bump/幂等/门放行，默认调度关闭）；P2-B 强制/被引用范围口径与 provider 门（单测）。
- 仍挂账：本地 PDF 官方样件实测、真实公告刷新运行期长跑、目录全量真实定期任务、引用/采用证据自动抽取（P2-B 目前由调用方提供并留档）、P4 事件驱动重审；SAMR 全量 616 与 1 QPS 长跑、部委无 sxx 漂移采样；未开生产调度、未合并 main、未部署。
## 法规合规 P3 LLM 接口层边界（2026-12-23）

- 已实现：`pilotstd/llm/` 契约/Provider/JSON 硬校验/双预算/缓存/日志/设置页/密钥；v99 三表；默认关闭时出站 0；MockProvider 零网络；OpenAI 兼容 base_url 仅配置切换；测试只到 MockTransport，**未真实调用任何云端 LLM**；P3 不建 P4 表、不做 `compliance_review_item.state=invalid_output` 映射实现/报告状态机（仅提供 outcome 状态+错误码）。
- 边界：token 估算为保守字符上界、非精确 tokenizer；单次外部 Provider 不守 max_tokens 时可超预占（后续调用受预算门约束）；单进程/SQLite 事务保证预占不超卖，多进程需另案；缓存无 TTL（键含版本/哈希/模型配置，配置变即失效）；`obligation_missing`/`procedure_gap` 保留枚举但 P4 未验证前标灰不启用；`llm_cache.payload_json` 是本地模型输出缓存（可能含制度引文），不是日志，`llm_call_log` 严格不含 payload/原文/变量/密钥。
- 未验证/挂账：真实云端/本地 Ollama 兼容服务 smoke 未做；真实 LLM 输出质量/标注金集（P4）；生产设置页真实浏览器手工验收/长期双预算；P4 接入与报告完整性；不合并 main、不部署、不写生产、不开调度。
## 法规合规 P4 合规审查 MVP 边界（2026-12-23）

- 已实现：P4 后端闭环（上传/解析→依据检索+四闸→冻结快照→P3 LlmService→findings pending→人工复核→报告完整性→事件/年度）；9 表 v100；TestClient 真实路由 e2e；P4 测试只用 MockProvider/MockTransport/临时库/seed 法规/标准/在线 provider 夹具，**未真实调用云端/Ollama，未联网验证真实标准 adoption，未调用真实 OCR**。
- 标准依据：仅当有官方全文+URL+scope/adoption 证据且过 `check_standard_basis` 才冻结；默认无标准 provider/在线 provider 注入（不自动联网）；真实 adoption 来源未验证（Task 0 已记录）。
- 在线现查：仅显式注入 `OnlineBasisProvider` 且本地无可用依据时触发；成功只写 P4 snapshot(live)，不回写抓取层；不占抓取层 daily_cap；真实在线适配器未启用/未验证。
- 义务反查标灰：`legal_obligation`/`compliance_obligation_check` 空表、MVP 不抽取/不检查；`obligation_missing`/`procedure_gap` 即使 P3 枚举允许，P4 二次核对也拒绝落库/不计覆盖；报告标 `grey_not_verified`。
- 未验证/挂账：真实用户制度金集（当前 missing，质量 unverified，不宣称 80%/20%）、OCR 复用（**2026-12-23 T2 已按质量门另案接通**，真实多样扫描仍挂账；见下节）、真实标准 adoption 来源、真实云端质量、多进程/超大批量/长跑、真实浏览器/P5 UI、部署/生产迁移演练；P4 完成不等于 P5/合规审查上线。
- 仍不合并 main、不部署、不写生产、不注册调度；P4 API 不接 P5 UI/Win。
## 法规合规 P5 入口与收尾边界（2026-12-23）

- Web `/compliance` 为完整 admin 入口；CLI `compliance ...` 为无头真实入口；**Win 本批不做合规 UI**（避免第二套入口/PyQt6 打包负担；Web+CLI 覆盖真实路径；后续离线桌面需求单独立项）。
- 仅 3 个 admin 只读 GET 适配；无新迁移/设置键/调度/写端点语义；P4 写/校验/预算/快照/报告结构不变；仅修 P4 默认 API/CLI 构造兼容 ConfigManager 的缺陷（非语义变更，P4 回归全绿）。
- 真实浏览器 e2e 用临时 PathSet/DB/seed 法规/MockProvider；真实 app 启动会运行既有应用调度/监控线程（临时 DB；不含任何 compliance 调度；不写生产/不联网采集）；MockProvider 由 e2e 夹具注入（生产仍默认 disabled）；真实云端/OCR/adoption/金集/长跑未验证。
- 报告固定：completed=流程完整≠合规；reviewed_ok≠通过；无金集质量未验证；义务灰显不计覆盖；invalid_output/incomplete/basis_outdated/partial 可见且不可误读。
- 未合并 main、未部署、未写生产、未 Release、不接 P5 以外的 Win UI；Release 只以 Release 页可见为准。

## 法规合规 T2 · 制度扫描件 OCR 接通（2026-12-23，feat/legal-p5-entry）

- **已接通（质量门通过）**：无文本层 PDF 在显式 OCR 配置下复用公告域 `create_ocr_provider`/回退（Web API/CLI 传本机 `ocr.*`；库默认不注入保持 P4 `unverifiable`）；制度默认 300dpi/最长边 4000，清理页眉页脚/重复短行，在 `附表/附件/附录` 边界截断；仅当至少一个第X条/点分编号结构才 `parsed`；否则 `unverifiable` + `ocr_unavailable/ocr_failed/ocr_timeout/ocr_empty/ocr_quality_insufficient`，0 条款、不可开审。证据 `docs/audits/evidence/2026-12-23-legal-p5-ocr/`（合成 2 页扫描：结构 6/6、逐字引文 6/6、干扰 0、中位 11.74s，门槛 ≤30s）。
- **引文硬校验未放松**：沿用 `normalize_quote_text` 仅折叠空白；不删标点、不做字符级/模糊替换；OCR 猜测/模糊纠错不回写。
- **Win 条件**：T1 修复发布前打包 exe 缺本地 OCR 依赖 → 仅云端 OCR（配置了凭据）可用，否则 `ocr_unavailable`；T1 修复并发布后本地恢复。本批不宣称 Win 已可用。Web/Docker 本地 OCR 可用。
- **未验证**：真实手机拍/倾斜/低分辨率/重压缩、公章遮挡正文且无附表标记、跨页表格、手写/多栏/竖排、>2 页长文、云端 OCR 付费额度/真实调用、真实用户金集；无金集仍质量 unverified；P4 Task0 历史“OCR 未验证”由本 T2 另案覆盖，仅限上述质量门范围。
- **不改**：P1–P4 已验证语义（仅按 T2 授权启用扫描件 OCR 路径）；无新迁移/设置键/调度/API 路由；LLM/Mock/预算/报告/义务灰显/年度边界不变；未合并 main、未 Release、不写生产。

## 2026-12-29 Win 聚合搜索本地正文命中残余收口边界（v1.29）

- **状态口径**：残余 23 项（P1×4、P2×10、P3×9）全部闭环（清单 v1.2）；证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`，closure report `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`；**未 push/合并/部署、未写真实库/配置/生产**；临时隔离环境与临时 30 样本历史库的验证不等于生产。
- **决策口径（D-01..D-05，`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`）**：P2-02 不自带/不内嵌 PDF 查看器，交系统默认查看器；P3-02 两主标签“外部查询结果/本地查询结果”，站点信息为外部结果内二级信息，外部/本地不合并、不统一排序/去重、不做关键词高亮；P3-03 不新增聚合搜索快捷键（入口仅工具栏按钮/工具菜单，Enter 仅搜索）；P2-01 不做自动跳页保证（Win 打开文件 + tooltip 三语说明；Web `#page=N` best-effort）；P3-01 外部站点结果仅应用展示口径，可达性/正确性归外部聚合专项。
- **发布口径**：聚合搜索当前无快捷键；本地正文检索覆盖已处理及已回填文件，未回填历史文件不出现；打开由系统默认查看器，不保证跳页；本地与外部结果独立；历史库可用 `archive-pdf-backfill` CLI 只读回填（生产未执行）。
- **查看器可视化限制（2026-12-29；2026-12-30 已补测 SumatraPDF/Edge 实际窗口，见下节）**：CUA 对 SumatraPDF 与 Microsoft Edge 的访问授权均 `APP_ACCESS_TIMED_OUT`（未获授权、不可重试）；替代证据为 SumatraPDF 进程命令行确认目标文件 + PDFium（pypdfium2）渲染合成目标页 PNG + Web 真实 Chromium PDF 查看器渲染真实目标页（工具栏/页码截图）；**未截取 SumatraPDF 窗口、未做应用内查看器、未验证跨查看器页码定位/跳页**；跨查看器矩阵（SumatraPDF 仅 handoff 已验证、Chromium 渲染已验证、Edge/Acrobat 未验证）与限制见 `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-02-p3-06-viewer.md` §3；Win 打开不自动跳页，Web `#page=N` 只是浏览器 best-effort。
- **性能/超时边界**：50x 全量 37 条 p95 769.380ms 达标，但短词组（12 条）p95 1,083.737ms 略超 1s 目标（<1.5s 上限；q13/q14 单字高命中主导）；timeout 仅在 SQLite 进度回调阶段强制，Python 评分阶段只检查 `cancel_event`；10x/50x 为复制合成语料、37 查询人工构造；未做内存峰值/多线程/锁库/取消与 timeout 竞态专项；FTS 未采用（条件立项）。
- **Web 刷新/重试代价**：当前后端无独立本地检索端点，Web 刷新/重试会重跑整轮 `GET /api/query/aggregate`（外部+本地+状态+覆盖率），外部摘要/失败站点/归因可能变化；Win 刷新/重试只重跑本地检索线程，不发起外部网络。
- **历史回填范围**：仅全新临时 30 样本历史库（真实 CLI+RapidOCR）验证 30/30（28 COMPLETED + 2 PARTIAL、619 行/514,226 字符、失败页 S25 p5/S28 p2/p4、墙钟 1575.428s、复跑 0 候选/already_indexed=30、源/库 SHA 不变、integrity ok）；**生产/真实用户库全量回填未执行**；不重试既有失败页；PARTIAL 且有文本行视为已覆盖；无自动删除回滚（按运行前备份恢复）；生产执行步骤/备份/回滚见 [archive-pdf-backfill-production-runbook.md](../ops/archive-pdf-backfill-production-runbook.md)；单文件事务中强杀可留 `PROCESSING`（依赖既有 B 恢复）；未新增跨进程锁，与 B worker 并发依赖 job_key/状态幂等；`identity_conflict`/`lineage_inactive` 只计数不自动修。harness 曾仅更新真实 `data/config.json` mtime 并生成 `.bak`，内容一致、已恢复 mtime/删 `.bak`；真实 `pilotstd.db` 未打开。
- **打包/DB 边界**：最终 exe 由 `04308ba1` 重建（临时隔离环境）；`migration_checksums.json` 让新 DB 的源码/冻结 checksum 统一为清单 norm，旧 raw/旧冻结 `co_code` 可自愈；**旧跨 Python 版本冻结 exe 创建的 DB 仍可能不被新 exe 识别**（`co_code` 依赖字节码版本），需同版本 exe 打开一次自愈或重建；旧 `bc9d8a42` 构建已 superseded；CI 为 Python 3.12、本地构建 3.14.2；exe 无签名、无 Windows 版本资源；未做真实目标部署/升级/安装器；exe 路径/SHA/DB 矩阵以更新后的 `p1-01-packaging/README.md` 与 closure report §4.6 为准。
- **环境噪声/无障碍**：CUA 读取 Qt UIA 树触发 `Windows fatal exception: 0x8001010d`（各环境 1 条；应用继续运行、退出码 0；P1-04 对照归因 UIA/Qt COM 交互噪声，未改 Qt/COM）；**屏幕阅读器未测试**（仅 accessibleName/UIA 可用）；真实 Win 超时未在 CUA 触发（由 pytest-qt 状态矩阵覆盖）；Web 真实 error/retry 已覆盖（`states-error`）；旧后端兼容由 Vitest 覆盖。
- **打包 exe GUI 入口限制（2026-12-29 实测；2026-12-30 已补测成功，见下节“2026-12-30 补测”）**：`cua.getApp(PilotStd.exe)` 返回 `APP_ACCESS_TIMED_OUT`（审批超时、未获授权、不重试）；**未在打包 exe 窗口内做点击级 CUA**。已实证：exe 构建/`verify_win_bundle`/`--selfcheck`/`--cli`/DB 矩阵 (a)–(e)/真实启动（窗口标题 + “启动自检通过”“PilotStd 启动完成”“worker 已启动”）；最终代码（`a256acd4` 干净导出）源运行 GUI CUA 完成 5/6/0、打开、退出。**P3-04 的 exe GUI 正常退出未验证**（源运行 5 状态 + en/zh_TW atexit=0、退出 0；exe CLI 退出无 atexit 异常；exe 启动进程因无法 CUA 操作而强制结束）。若上线前要求打包 exe 内逐项 CUA，需授权后补测。
- **Web 真实浏览器观察（`web-e2e/`，653/653 断言）**：真实 timeout 通过合成慢查询变体触发（~3.15GB DB；日志 `local pdf search timed out after 10.0s`）；SQLite LIKE 单行不可中断，观测到 10s 预算可超调（~42–47s；正常库毫秒级）；Win/Web 同源限制。`unavailable`/未知态回退/旧后端兼容仅单测/Vitest（未伪造旧响应）。管理员“设置→界面语言”下拉未即时生效为既有缺陷（**2026-12-30 已修复**，见下节）；语言持久化（PUT `/api/user/preferences` `ui.language` + localStorage + reload）后聚合页三语/主题正常；`<html lang>` 静态。Web 站点信息为外部结果内联二级标签+摘要/可展开（Win 为二级页签），均满足 D-02；缺文件“已命中后消失”竞态以过期链接验证（搜索时缺失按设计 0 命中）；覆盖率是 DB 口径（移除后仍 30/30）。
- **未验证/未做**：真实生产/目标部署、真实用户库历史全量回填、真实桌面查看器内部窗口视觉（仅进程/引擎替代）、屏幕阅读器、真实外部站点可达性/正确性、长跑/高并发/内存、Windows 签名/安装器；应用内查看器/自动跳页保证按 D-01/D-04 不做；未新增快捷键；打包 exe GUI 点击级 CUA 未执行（见上）。


## 2026-12-30 补测、屏幕阅读器与后续启动事项（v1.29 收口补充）

- **用户确认**：2026-12-30 用户回复确认 23/23 闭环与三项补充说明处置口径（CUA 审批超时为环境/人为因素；50x 短词组 p95 在 1.5s 上限内；补测安排）；确认“现在启动”四项、要求两项调研后确定；详见决策记录 v1.2 与清单 v1.2 §七。
- **打包 exe GUI 点击级 CUA（已补测成功）**：`cua.getApp(PilotStd.exe)` 审批通过；真实入口：启动→聚合搜索→两主标签→`管道材料` 本地 5/`公称直径` 6/空词 0→打开本地 PDF（SumatraPDF 页 1/5→4/5 实际渲染）→正常关闭，exit 0、atexit 0、fatal 0；外部本轮 0/6 站点成功仅应用口径。证据 `win-final/17-*..21b-*`、`win-cua-report.md` §B.1。2026-12-29 的 CUA 超时限制已消除。
- **SumatraPDF / Edge 实际窗口（已补测成功）**：SumatraPDF 窗口标题 `HGT 20646.4-1999 … - SumatraPDF`，页 1/5、4/5 截图（`win-final/18b/18`）；Edge 新窗口打开同一 PDF，页 1/5、4/5 截图（`win-final/21b/21`）；Web Chromium 真实渲染与 PDFium 回读保留；`p1-02-p3-06-viewer.md`。仍待补测 Firefox/Acrobat 等其它查看器/版本；无应用内查看器（D-01）；自动跳页不保证（D-04）。
- **屏幕阅读器真实测试（Windows Narrator，已执行）**：真实朗读主窗口/工具栏“聚合搜索”按钮+描述、聚合搜索对话框/输入框、外部/内部页签、外部/本地主标签、本地结果表（行 1/共 5、列 1/共 6、列头）、刷新/打开按钮+打开描述（“不保证自动跳到命中页码”）；语音回顾截图/转录 `2026-12-30-screen-reader/`。限制：静态文本（共 5 条/覆盖率摘要）焦点模式下未朗读；未测 NVDA/JAWS；未测 en/zh_TW；未逐格朗读全部表格/未读命中片段列；查询通过 CUA setValue 设置。**Narrator 窗口高权限，CUA 仅可截图**。
- **Web 语言切换修复（2026-12-30）**：`SettingsView.vue` 绑定子组件 `update:selectedLocale`/`localeChange`、`TAB_LABEL_MAP` 改 computed；`stores/app.ts` 以 `store.locale` 为单一入口同步 `i18n.global.locale` 与 `<html lang>`、经既有 `useUserPreferences` 持久化；`i18n.ts` 增加 `SUPPORTED_LOCALES`/`normalizeLocale`（非法值回退 zh-CN）。真实浏览器 133/133（管理员/非管理员/三语/无刷新/`<html lang>`/持久化），证据 `2026-12-30-web-locale-live/`；修复前“既有缺陷”限制解除。
- **生产真实库全量回填启动方式（调研结论；Web 控制为后续 GOV-06）**：截至调研时点仅显式 CLI `archive-pdf-backfill`；2027-01-01 GOV-06 新增管理员 Web 控制（`/monitor/tasks?tab=maintenance` 的 `ArchivePdfBackfillCard`：二次确认后台启动（默认续跑）/请求停止/只读监控，进程内单飞；见「历史 PDF 回填 Web 控制边界」）；Win 启动、调度、B 队列/worker 仍无自动回填入口（`b_worker` 只消费 PENDING/重试 job；历史未索引文件无 job）；**主动启动（人工/计划空闲窗口），不部署后自动执行**；若需自动另立任务；见 `docs/plans/2026-12-30-archive-pdf-followup-research.md` §A。生产/真实用户库回填仍未执行。
- **单字高频查询 FTS 启动阈值（调研结论）**：当前无本地 PDF 查询频率/时延运行期埋点（`win_query_history` 非本地 PDF 检索、无时延；`b_search` 只记异常/超时）；阈值：**规模前导 ACTIVE 已索引文本行 ≥25,000 或字符 ≥20,000,000（≈50x 的 80%）；或真实单字查询 p95 >1.0s 持续 2 个连续 7 天窗口 / 任一 >1.5s；或单字 ≥10%/≥50 次/日且命中页大（无频率埋点，需先记录）**；达到阈值启动 FTS/索引优化**评估**（非自动切换；须含短词/候选/排序/生命周期/体积/真实日志）；当前 30 样本 619 行未触发；50x 合成 30,950 行已触发；见 research §B。
- **P3-02 未来合并约束**：若未来因需要必须合并展示，须带来源标签区分，不得无标识混排；本轮仍分开展示、不融合排序。
- **P2-06 验收口径（用户 2026-12-30）**：主机空闲时段、断点续跑、自然记录、不另设抽样与阈值；实现符合（批次/限速/state/报告/失败页；空闲窗口操作者选）；生产回填未执行。
- **仍未完成/边界（v1.30 时点；部分已由下节 2026-12-30 第二轮调整）**：Firefox/Acrobat 等查看器；Narrator 限制（静态计数/覆盖率未朗读、NVDA/JAWS/多语言未测）；生产真实库回填未执行；FTS 仅阈值/评估触发未实施；Web 真实 timeout 在合成超慢单行 LIKE 下 10s 预算可超调；UIA `0x8001010d` 仍记录（P1-04）；外部站点仅应用口径（D-05）。**查看器与无障碍口径以下节为准；UIA/timeout 定性/处置见下节。**


## 2026-12-30 第二轮：FTS 埋点、无障碍/查看器口径与遗留项（v1.31）

- **用户指示（2026-12-30 第二轮）**：同意补 FTS 运行期埋点；无障碍保持现状（Narrator 核心验证为准，不再追加）；查看器改为“主流查看器可正常打开即通过”，不再逐项测试 Acrobat/Firefox；UIA `0x8001010d` 与 Web 极端 timeout 完成定性与方案；以上处理、更新、归档后再统一考虑合并，此前保持工作树、暂不合并/发布/影响主分支。落盘：决策记录 v1.3（D-06..D-10）、清单 v1.3 §八、收口报告 v1.3 §10、方案 v1.31 §5.14、分析文档 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`。
- **FTS 运行期埋点（已实施，`c193b9ad`）**：`b_search.py` 在来源为 Win/Web 时写独立 JSONL（默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`；env/`--metrics-file` 覆盖）；13 字段：schema/ts/source/query_chars/term_count/term_lengths/is_single_char/is_short_word/duration_ms/matched_pages/returned_hits/limit/outcome。**不记录查询原文、词面、片段、标准号、路径或用户标识**；写盘仅告警不阻断，耗时不计入 duration_ms；与 `win_query_history`（DB 表）与 `b_search`（运行日志）分离；无 schema/迁移/配置键/API 响应字段。`archive-pdf-search-metrics` 只读汇总并判定；阈值：规模 25,000 行/20,000,000 字符；单字时延 p95>1,000ms 连续两个 7 天窗口（样本各≥20）或任意>1,500ms；频率占比≥10%（总检索≥20）或≥50 次/日，且成功单字命中页 p95≥1,000 页（样本≥20）、总检索/命中页样本各≥20；时延含全部 outcome、命中页仅 ok；**1,000 页为新增操作化门槛**，调整须记录；达到阈值只建议 `start_fts_evaluation`，不自动切换 FTS。`--window-days` 非 7 天为探索性。
- **埋点边界/未验证**：真实 7 天运行数据/真实生产规模尚未积累；FTS 未实施；打包 exe 尚未含新埋点/CLI（合并前要求则从最终提交重建复验）；append-only 无自动轮转/清理；同步 fsync 位于检索返回前的请求路径；timeout 仅作 outcome/耗时记录，无独立告警；投递/写入不做远程上报。
- **无障碍（D-07，保持现状）**：用户明确当前覆盖满足个人项目定位，以 Windows Narrator 核心界面验证为准；不再追加 NVDA/JAWS、en/zh_TW、静态计数/覆盖率朗读等投入。Narrator 真实朗读证据 `docs/audits/evidence/2026-12-30-screen-reader/`、pytest-qt a11y 3/3 保留；原有限制改为**已接受边界**，不再列待办；真实用户/屏幕阅读器明确功能受阻再另立专项。
- **查看器（D-08）**：验收口径为**产出 PDF 能被主流查看器正常打开即通过**；既有 Chromium、SumatraPDF、Edge 实际打开/渲染与 PDFium 回读满足；Firefox/Acrobat 等不再逐一测试、不再列残余/待办；后续明确兼容问题再处理。不做应用内查看器（D-01）、不保证自动跳页（D-04）；不声称逐一验证所有查看器/版本。
- **UIA `0x8001010d`（D-09，定性+处置）**：性质=外部 UIA 客户端读取 Qt 可访问性树时的**间歇性工具/环境交互输出**（`RPC_E_CANTCALLOUT_ININPUTSYNCCALL`；Qt/COM 源码根因未定位；非已知业务路径缺陷）。触发=UIA 读树后观察到（2026-12-29：空闲/仅枚举 0、读树后 1，两轮，退出码 0）；2026-12-30 打包 exe CUA/Narrator 后 app.log/CUA stderr 计数 0（间歇/时序相关，不能称已修复）。影响=日志干扰排障/验收；某些 UIA 客户端/时序可能触发；Windows Qt 适用、Web 不适用；已观察无崩溃/退出码/数据/功能影响，Narrator 核心验证通过；未做其他客户端矩阵（D-07 不追加）。处置=接受并文档化；保留 faulthandler 与真实日志、不屏蔽、不改 Qt/COM；排障/验收区分该日志与真实崩溃；真实功能影响/无外部 UIA 工具出现/频率升高/用户报告时另立专项（Qt/PyQt6 升级、COM/UIA 预热、可访问性桥接评估）。**不阻塞合并**。
- **Web timeout 超 10s（D-10，定性+处置）**：性质=**协作式 SQL 阶段 10s 预算在极端超大单行 LIKE 下不可硬保证**（progress handler 在 VM 检查点之间不可中断；Python 评分阶段只检查 `cancel_event`）；非结果/权限/数据缺陷，非本轮埋点引入；Win/Web 共用同源限制（合成仅 Web 实测）。证据=5×600MB 非命中行、约 3.15GB：进程内 18.68s、浏览器端到端 41.9–47.2s；正常 30-PDF 约 1.7–6.4ms（limit=20）；HTTP 200 timeout 状态、重试/三语/外部独立性 65/65 通过；无错误命中/外部丢失；归档未拆分端到端与进程内差值原因，两者均超 10s。处置=接受为已知边界；不调 10s、不改 timeout 语义、不自动重试风暴；新增 outcome/耗时埋点供真实观察；真实 timeout/长延迟/代理超时/用户反馈时另立硬化工作包（SQLite 外部 interrupt 看门狗评估、Python 阶段截止、超长行保护、必要时调用方硬截止；FTS 仅性能优化不保证硬超时）。**未实现硬截止**，不宣称 10s 为硬上限。
- **合并**：以上已处理、更新并归档；**仍暂缓合并**，由用户评审决定；本轮未 push/合并/发布/部署/写生产；`D:\PilotStd` 主工作区本轮未写入（此前同步的 7 份计划文档仍在主工作区）。合并前如要求打包 exe 含新埋点/CLI，需从最终提交重建并复验。
- **证据**：`docs/audits/evidence/2026-12-30-fts-telemetry/`、`docs/audits/evidence/2026-12-30-legacy-items/`；分析 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`。


### 合并后登记项（2026-12-30 用户合并批准时明确）

- **1,000 页门槛复评**：该项为操作化定义、非原研究自然常数；生产真实库首次全量回填完成后按真实命中页分布复评，任何调整显式写入记录，不静默更改。
- **p95 含全部 outcome**：真实数据首次接近时延阈值时，先区分正常检索变慢与 `timeout`/`error`/`cancel` 等长耗时样本抬升 p95；后者先排查根因，不直接启动 FTS 评估。
- **JSONL append-only 长期增长**：无自动轮转/清理，增长属预期边界（个人项目暂不投入），**不作为“程序异常”排查**；同步 fsync 在请求路径、不进 `duration_ms`，极端慢盘可能增加尾延迟。
- **真实 7 天窗口数据尚未积累**：阈值体系为“可用但未验证”，不得引用为“生产已评估为不需要 FTS”；需真实数据积累后再判定。
- 以上不阻塞合并；发布/部署/生产真实库回填仍暂缓（exe 重建复验为发布前置）。


### 2026-12-30 合并后状态与例外（v1.4）

- **发布门禁**：`version (release gate)` 在发布准备前失败属预期拦截（当前 VERSION=0.283.0、最后 tag v0.283.0，未准备 0.284.0 bump）；不会创建 tag，`docker`/`exe` 跳过；不得为修绿单独补版本号。发布/部署/生产回填仍暂缓。
- **证据 `.txt` 定向例外**：`.github/scripts/repo_compliance_exceptions.txt` 显式登记 165 个既有证据目录历史 `.txt`（批准人 leanmore、2026-12-30、scope/reason）；仅精确路径、不扩面；新增过程文件须用 `.log` 等合规扩展名，新 `.txt` 仍被拒绝。
- **本地门禁**：`check_all.sh --guards` 已补入 G-064 与 `check-repo-compliance.sh`；合并前本地完整门禁应覆盖此前只在 CI 跑的项。后续变更一律走 PR，不再直推 main。
- **工作区**：`D:\PilotStd` 仍为 `docs/inventory-v2`（保留 40 项未提交 docs 工作，未切换/未复制）；main 以 `origin/main` 为准；干净 main worktree 为 **`D:\PilotStd-main`**（与本轮交付一并创建）。合并带入的 165 个历史证据 `.txt` 由定向例外处理，不批量改名。
