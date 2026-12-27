# 本地正文检索入口 + 归档后异步队列 · 真实路径验证（2026-12-27）

> 范围：临时库 + 冻结副本（S01/S08/S12/GS-01）；归档入队 → 后台 worker（真实 RapidOCR）→ 本地正文查询 → 本地 PDF 打开；不写真实库/配置/生产，不改输入 PDF。

## 1. 方法与配置

- 临时库：`C:\Temp\archive-pdf-retrieval-queue-20261227\retrieval-queue.db`；输入为 `C:\Temp\archive-pdf-poc-20261227` 的样本/guard 副本；逐项源 SHA 前后复核。
- 配置：`config_from_settings(None)` 即 `FACTORY_DEFAULTS`（`ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`min_ocr_score=0.5`，阈值与 A_POC/阈值 v2 同口径）；配置快照 `dfeda4fb8c2fe7dc...`、`index_version=b-text-v1:dfeda4fb8c2fe7dc`。
- 入队：`enqueue_archived_paths` 直接对 4 个 PDF 做哈希 + PENDING 作业（真实归档路径的钩子调用由单测覆盖；本验证未走完整 `archive_standards` 文件搬移）；入队后 pending=4；worker `start_queue_worker` 真实线程消费，`stop_queue_worker` 关闭。
- 验证设置：`archive_pdf.queue.enabled=true`、`worker_enabled=true`、`poll=0.5s`（覆盖默认 5s）、`batch=1`；检索默认 `limit=20`、`snippet=120`。

## 2. 队列/worker 结果

| ID | 状态 | 页 | 已索引 | OCR 页 | 空白豁免 | 失败 | 索引字符 | 源 SHA 不变 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| S01 | COMPLETED/B/INDEXED | 7 | 7 | 7 | 0 | 0 | 4,878 | True |
| S08 | COMPLETED/B/INDEXED | 5 | 5 | 0 | 0 | 0 | 1,738 | True |
| S12 | COMPLETED/B/INDEXED | 6 | 6 | 5 | 0 | 0 | 2,173 | True |
| GS-01 | COMPLETED/B/INDEXED | 23 | 19 | 0 | 4 | 0 | 16,065 | True |

- 4/4 作业 COMPLETED/B/INDEXED、失败 0；合计 41 页、索引 37、OCR 12、空白豁免 4、索引字符 24,854；入队 4、pending 4→0；worker 启动 true；总耗时 78.5s。
- S01 纯扫描 7 页全部 OCR/索引；S08 已有文字层 5 页直接索引；S12 6 页（1 HAS_TEXT + 5 OCR）；GS-01 签名样本 23 页（索引 19、空白豁免 4、OCR 0）。

## 3. 本地正文命中

| 查询 | 命中条数 | 命中文件 |
|---|---:|---|
| 企业安全文化 | 5 | S01.pdf |
| 热轧带肋钢筋 | 5 | G_SIGNED_01.pdf |
| 公称直径 | 13 | G_SIGNED_01.pdf, S12.pdf |
| 不存在的检索词 | 0 | — |

- 查询全部分词 LIKE 命中当前身份文本；不存在的检索词返回 0；`公称直径` 同时命中 S12 与 GS-01。
- 本验证未给临时库写入 `file_index` 元数据，故命中 standard_number/name/status 为空、UI 回退 file_name；元数据 join/回退由单测覆盖；片段只记录长度，不把 OCR 正文写入报告/日志。

## 4. 本地 PDF 打开路由

- `GET /api/query/local-pdf/01MAVHAVSSYDK63GBXCCTB3WVX` → HTTP 200；`application/pdf`；`inline; filename="S01.pdf"`；`Cache-Control: no-store`；返回字节与源文件一致=True（1,765,706 bytes）。
- 路由测试以 `STANDARD_ROOT` 指向冻结样本目录；越界/非 ACTIVE/缺失/非 ULID 的 404 路径由 `tests/test_query_aggregate_local.py` 覆盖；生产认证由全局中间件负责。

## 5. 结论与边界

- **结论**：归档后 PENDING 入队 + worker 异步 OCR/索引 + 本地正文检索 + 本地 PDF 打开在临时库/冻结副本上真实跑通；4/4 COMPLETED、失败 0、源 SHA 不变；查询与路由均符合契约。
- **未验证/未做**：完整 `archive_standards` 文件搬移→自动入队的真实端到端（钩子调用有单测；本验证直接调用入队）；Win 聚合入口/本地检索框；FTS/中文分词与合并排序/高亮；队列自动重试/PROCESSING lease 接管；真实库/配置/生产部署；不 push/合并。
- 产物：`retrieval-queue-result.json`、本报告、`retrieval-queue-run.log.txt`、`scripts/run_retrieval_queue_validation.py.txt`。
