# 任务包 · 归档 PDF 本地正文检索入口 + 归档后异步队列

- 日期：2026-12-27
- 状态：**第一实现切片已实现 + 完整归档→入队→worker 端到端验证通过（未生产部署）**；B 通道默认路径继续推进；A 仍 PoC/条件准入
- 依据：方案 v1.21、契约 v0.5；实现提交 `5707eb97` 审核通过；本轮补完整端到端验证
- 边界：不改归档 PDF、不新增 schema 迁移、不写真实库/DB/配置、不 push/合并；检索入口第一版只做 Web 全局聚合搜索 `/aggregate`

## 1. 目标

1. 让 B 文本索引被现有检索入口实际使用：在 Web 全局聚合搜索中增加“本地正文命中”，页级片段可点开本地当前 PDF；
2. 归档成功后异步建立 B 索引：归档主流程只做轻量入队（哈希 + PENDING 作业），OCR/索引由后台 worker 执行，不阻塞归档/通知/审计。

## 2. 检索入口（第一版只做 Web `/aggregate`）

- 选型：复用现有 Web 全局聚合搜索页 `/aggregate` 与 `GET /api/query/aggregate`；不新建独立页面。Win 聚合搜索/本地归档检索框留待后续（第一版只做一个）。
- 响应新增 `local_pdf_hits[]`（可选、旧前端兼容），字段：
  `lineage_id / standard_number / standard_name / status / page_no / snippet / file_name`；不含绝对路径/PDF 字节/整页正文。
- 检索口径（`pilotstd/archive_pdf/b_search.py`）：
  - 只查当前身份：`archive_pdf_text_index.current_sha256 == archive_pdf_lineage.current_sha256` 且 `file_status='ACTIVE'`；
  - 查询按空白拆词（最多 8 个），全部分词 `LIKE` 命中（`%`/`_` 转义）；第一版不做 FTS/中文分词；
  - 只返回本机存在文件；同页多 `index_version` 取最新 `indexed_at`；
  - 元数据 `LEFT JOIN file_index`（标准号/名称/状态）；缺元数据回退 `file_name`；
  - 片段约 120 字符（可配置 40–300），纯文本；命中排序按词频+标准号/名称加权，再按标准号/页码稳定排序；默认最多 20 条。
- 打开本地 PDF：`GET /api/query/local-pdf/{lineage_id}`（`docker/api/archive_pdf.py`）按 lineage 取当前路径，复核允许库根（`get_allowed_roots` + `normalize_path` 归一后做包含判断）且必须为存在 PDF，内联返回（`FileResponse`，`inline`、`no-store`）；路径不来自客户端、不区分越界/缺失原因。认证沿用全局中间件。
- Web UI：新增 `AggregateLocalPdfHits.vue`，在外部合并/分组结果之后、空状态之前显示；覆盖范围提示常驻（“本地正文检索覆盖已处理文件；历史文件未索引”）；外部与本地都无命中才显示空状态；`reason` 仍只表示外部归因；`snippet` 只插值渲染，不用 `v-html`；打开链接 encode `lineage_id` 并带 `#page=N`。
- 配置（`FACTORY_DEFAULTS` / `b_settings.py`）：`archive_pdf.search.enabled`（默认 true）、`archive_pdf.search.limit`（20）、`archive_pdf.search.snippet_chars`（120）。

## 3. 归档后异步队列

- **队列复用现有 `archive_pdf_job` 的 PENDING 行**（不新增表/迁移）：入队只做字节哈希 + 血缘/PENDING 作业登记，无 attempt；worker 调用现有 `index_pdf`，由 `start_run` 的 `BEGIN IMMEDIATE` 完成 PENDING→PROCESSING 认领，重复扫描/多 worker 安全。
- 入队钩子：`pilotstd/manager/facade/_archive_pdf_hook.py`，在 `register_moved_standards`（`archive_standards` 的 moved>0 路径、含 notify=False 批量链）末尾调用；只收集 `outcome in {moved, word_mirrored}` 且目标为 `.pdf` 的 `to`；入队异常只告警、不影响归档/通知/审计。
- 幂等：同血缘+流水线+配置的 job 已存在（PENDING/已完成/失败）不重复入队；入队时源文件与已有血缘身份不一致 → 报错跳过该文件，不创建重复 job；`archive_pdf.queue.enabled=false` 时不入队。
- 消费（`b_queue.drain_pending_jobs`）：取最老 PENDING（按 created_at/job_id），按 job 的 `config_snapshot` 还原配置（校验快照哈希）并调用 `index_pdf`；因此入队时的阈值口径不会被当前配置覆盖。源缺失 → PENDING job 收口 `SKIPPED/NA/NOT_NEEDED`、`skip_reason=source_unavailable`；血缘冲突 → `skip_reason=lineage_conflict`；未预期异常保留 PENDING 下轮重试。
- worker（`b_worker.start_queue_worker`）：进程内单例守护线程，轮询 PENDING；Web（Docker lifespan 启动/关闭停止）与 Win（主窗口 manager 就绪后）启动；CLI/无 worker 进程只入队，待下次 Web/Win 启动消费。
- 配置：`archive_pdf.queue.enabled`（true）、`archive_pdf.queue.worker_enabled`（true）、`archive_pdf.queue.poll_interval_seconds`（5.0）、`archive_pdf.queue.batch_size`（10）；B 阈值 14 键同前（默认值与 A_POC/真实试跑口径一致），全部集中在 `FACTORY_DEFAULTS`，`b_settings.py` 只做读取/校验/组装，`BChannelConfig` 本身仍无默认值。
- 本切片不做：自动重试 FAILED(RETRYABLE)/PARTIAL 作业（PENDING 一次性消费；`index_pdf` 仍可被显式再次调用重试）；PROCESSING 崩溃/lease 过期接管；历史队列回填/管理页面。

## 4. 验收

- 检索：当前身份/存在文件/全分词/转义/去重/片段/缺元数据回退/limit 单测通过；聚合 API 返回 `local_pdf_hits` 且统计一致；外部无结果时本地命中仍返回；关闭本地检索不阻断外部；本地 PDF 路由只允许库根内存在 PDF、非 ACTIVE/缺失/越界 404。
- UI：新组件/页面旧响应兼容、空状态、链接编码、三语 key、type-check/lint/test/build 通过。
- 队列：归档成功后 PENDING 入队；重复入队幂等；worker 真实消费并完成；源缺失/血缘冲突 SKIPPED；未预期异常保留 PENDING；PENDING 入队不 OCR、不建 attempt；归档钩子失败不影响归档。
- 真实路径：临时库/冻结样本上验证检索命中与队列真实 OCR 消费；源文件 SHA 不变；不写真实库/配置/生产。

## 5. 实现与验证结果

实现文件：`pilotstd/archive_pdf/{b_settings,b_queue,b_worker,b_search}.py`、`pilotstd/manager/facade/_archive_pdf_hook.py`、`docker/api/archive_pdf.py`、`docker/api/query_aggregate.py`、`docker/app.py`、`pilotstd/manager/facade/{_organize,_organize_notify}.py`、`pilotstd/ui/main_window/...`、`web/...`、`scripts/check_response_model_coverage.py`（新增文件响应豁免 + gates/README 同步）、`pilotstd/core/config/defaults.py`。
测试：`tests/unit/archive_pdf` **95 passed**（v1.20 的 94 + v1.21 真实归档入队链 1 例：`test_archive_pdf_archive_e2e.py`）；`tests/test_query_aggregate_local.py` **5 passed**；`tests/unit/manager/organize/test_organize_handler.py` 新增钩子调用 1 例；Web 新增 17 例（组件 9 + 页面 8），全量 vitest 1547 passed；type-check/lint/build 通过；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（v1.20 提交前口径）。真实路径验证（v1.20）：S01/S08/S12/GS-01 入队 4 个 PENDING，worker 真实 RapidOCR 消费 → **4/4 COMPLETED/B/INDEXED**、失败 0、源 SHA 不变；41 页索引 37、OCR 12、空白豁免 4、耗时 78.5s；`企业安全文化` 5 命中、`热轧带肋钢筋` 5、`公称直径` 13、不存在词 0；本地 PDF 路由 200/内联/字节一致。证据见 `retrieval-queue-*`。

## 6. 完整归档 → 自动入队 → worker 端到端验证（v1.21）

- 目的：补上 v1.20 未走的真实链路——真实 `archive_standards` 搬移文件后由归档钩子自动入队，再由 worker 真实消费，而不是直接调用 `enqueue_archived_paths`。
- 方法：临时实例（临时 config/data/logs/library、临时库）；真实 `StandardManager.scan_directory` 扫描 4 份复制进 inbox 的冻结样本（S01/S08/S12/GS-01），再调用 `archive_standards(notify=False, context=系统上下文)`；随后启动真实 `b_worker.start_queue_worker`（出厂默认配置/RapidOCR，poll 0.5s），最后经真实库验证本地检索/聚合接口/本地 PDF 路由。
- 结果：归档 **moved=4/failed=0**（0.08s）；钩子自动入队 **4 个 PENDING、0 attempt、0 文本索引行**；`file_index` 写入 4 行真实元数据；worker **4/4 COMPLETED/B/INDEXED**、失败 0、每作业 attempt=1；41 页索引 37、OCR 12、空白豁免 4、索引字符 24,854；worker 耗时 **72.03s**（端到端 73.89s）；源/冻结原件 SHA 不变。
- 检索/接口：`企业安全文化` 5、`热轧带肋钢筋` 5、`公称直径` 13（GB/T 9019-2015 + GB 1499.2-2024）、`管道材料` 5（HG/T 20646.4-1999）、不存在词 0；命中均带真实 `file_index` 标准号/名称/“现行”，片段含查询词且无路径字段。`/aggregate` 返回 HTTP 200、外部空结果时 `local_pdf_hits=5`；4 个 lineage 的本地 PDF 路由均 200、`application/pdf`、`inline`、`no-store`、字节一致。
- 自动化回归：`tests/unit/archive_pdf/test_archive_pdf_archive_e2e.py` 用真实 `OrganizerService` + 真实 `file_index` + 真实归档钩子 + 队列消费 + 本地检索，锁定“归档成功才入队、入队不建 attempt、元数据可 JOIN”；1 passed。
- 回归/门禁：`tests/unit/archive_pdf` 合计 **95 passed**；所选检索/归档回归 **174 passed**；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。
- 边界：仍为临时实例；未覆盖目标部署实例、Win 真实入口、Web 构建产物；`/aggregate` 外部站点用空替身（不发网络）；本次走 `notify=False` 批量归档路径（与默认路径共用同一钩子调用点，通知发送不在本验证范围）；未覆盖 FTS、合并排序/高亮、队列自动重试、PROCESSING lease。
- 证据：`docs/audits/evidence/2026-12-27-archive-pdf-poc/archive-e2e-*`（结果/报告/日志/脚本）；方案 v1.21 §5.6。
