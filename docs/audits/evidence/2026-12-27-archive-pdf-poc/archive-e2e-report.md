# 完整归档 → 自动入队 → worker 端到端验证（2026-12-27，v1.21）

> 范围：临时实例（`C:\Temp\archive-pdf-archive-e2e-20261227`），真实 `StandardManager` 扫描/搬移 + 真实归档钩子 + 真实 worker + 真实 RapidOCR；不改产品代码/契约/迁移，不写真实库/配置/生产，不修改冻结原件，不 push/合并。

## 1. 方法

- 临时宿主机路径：`host_paths.configure_static` 将 config/data/logs/backups/models 指向 `%TEMP%/archive-pdf-archive-e2e-20261227`；`STANDARD_ROOT` 指向临时 library；库为临时 `data/pilotstd.db`，配置为临时 `config/config.json`。
- 输入：冻结样本 `C:\Temp\archive-pdf-poc-20261227` 的 S01/S08/S12（samples）与 GS-01（guard）；以原文件名复制进临时 `inbox/`，由真实扫描/解析/搬移处理。复制后源 SHA 与冻结原件一致。
- 配置：`FACTORY_DEFAULTS`（`ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`min_ocr_score=0.5`、queue/search 默认开启）；实际作业快照 `dfeda4fb8c2fe7dc...`。验证脚本将 worker 轮询间隔设为 0.5s（生产默认 5s，仅缩短等待，不改索引配置）。
- 归档：`mgr.scan_directory(inbox)` → `mgr.archive_standards(parsed, notify=False, context=NotificationContext(scope="system"))`；`notify=False` 是批量归档入口（与默认入口共用同一 `register_moved_standards` 钩子调用点；通知发送不在本验证范围）。
- worker：归档返回后检查 PENDING 入队，再启动 `b_worker.start_queue_worker(db, cfg, poll_interval=0.5, batch_size=10)` 真实消费；由临时库检查结果，最后验证本地检索、`/aggregate` 与本地 PDF 路由。
- 接口验证：FastAPI `TestClient` 使用真实临时 `cfg`/`db`/归档文件；外部聚合站点使用空替身（不发网络，`items=[]`）；未挂全局鉴权中间件。
- 运行环境：工作树 `D:\PilotStd-wt\archive-pdf-model`（`feat/archive-pdf-model`，提交 `5707eb97` 之后）；脚本 `scripts/run_archive_queue_e2e_validation.py.txt`；命令 `python -X utf8 C:\Temp\run_archive_queue_e2e_validation.py`。

## 2. 归档与自动入队

| 项 | 结果 |
|---|---|
| 扫描识别 | 4 份（0.01s） |
| 归档搬移 | **moved=4 / failed=0**（0.08s）；inbox 清空 |
| 归档钩子自动入队 | **4 个 PENDING**、`attempt_count=0`、attempt 行 0、文本索引行 0 |
| 血缘 | 4 个 lineage，均为 `ACTIVE` |
| `file_index` 元数据 | 4 行真实写入（见下） |

`file_index` 实际写入（用于检索 `LEFT JOIN`）：

| 归一标准号 | 名称 | 状态 | 归档目标文件名 |
|---|---|---|---|
| AQ 9004-2025 | 企业安全文化建设指南 | 现行 | `AQ 9004-2025 企业安全文化建设指南.pdf` |
| GB 1499.2-2024 | 钢筋混凝土用钢 第2部分-热轧带肋钢筋 | 现行 | `GB 1499.2-2024 钢筋混凝土用钢 第2部分-热轧带肋钢筋.pdf` |
| GB/T 9019-2015 | 压力容器公称直径 | 现行 | `GBT 9019-2015 压力容器公称直径.pdf` |
| HG/T 20646.4-1999 | 化工装置管道材料控制专业提出的设计条件 | 现行 | `HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf` |

> 目标文件名沿用现有 `FileMover`/`safe_code_for_filename` 规则（文件系统安全前缀 `GBT`/`HGT`），`file_index` 中标准号按规范化代号记录为 `GB/T`/`HG/T`；本验证未改归档命名规则。

## 3. worker 真实消费

| 样本 | 标准号 | 作业终态 | 页数 | 索引页 | OCR 页 | 空白豁免 | 索引字符 | attempt | 目标 SHA 与冻结一致 |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| S01 | AQ 9004-2025 | COMPLETED/B/INDEXED | 7 | 7 | 7 | 0 | 4,878 | 1 | 是 |
| S08 | HG/T 20646.4-1999 | COMPLETED/B/INDEXED | 5 | 5 | 0 | 0 | 1,738 | 1 | 是 |
| S12 | GB/T 9019-2015 | COMPLETED/B/INDEXED | 6 | 6 | 5 | 0 | 2,173 | 1 | 是 |
| GS-01 | GB 1499.2-2024 | COMPLETED/B/INDEXED | 23 | 19 | 0 | 4 | 16,065 | 1 | 是 |
| **合计** | — | **4/4 完成** | **41** | **37** | **12** | **4** | **24,854** | — | — |

- 失败 0；worker 耗时 **72.03s**，端到端 **73.89s**；worker 启动/停止标志正常（停止后不在运行）。
- 冻结原件 SHA/大小均未变；4 个归档目标 SHA 与冻结原件逐一一致。
- 与 v1.20 直接入队验证相比，页/索引/OCR/豁免/字符计数一致（41/37/12/4/24,854）；本次耗时 72.03s，另一次同脚本运行 70.03s，差异按运行波动记录，不用于性能比较。

## 4. 本地检索、聚合接口与本地 PDF 打开

直接调用 `search_local_pdf_text(db, query, limit=20, snippet_chars=120)`：

| 查询词 | 命中页数 | 命中标准号 | 说明 |
|---|---:|---|---|
| 企业安全文化 | 5 | AQ 9004-2025 | 片段含查询词；无路径字段 |
| 热轧带肋钢筋 | 5 | GB 1499.2-2024 | 片段含查询词；无路径字段 |
| 公称直径 | 13 | GB/T 9019-2015、GB 1499.2-2024 | 跨两个标准；片段含查询词 |
| 管道材料 | 5 | HG/T 20646.4-1999 | 片段含查询词 |
| 不存在的检索词 | 0 | — | — |

- 命中均带真实 `file_index` 标准号/名称/“现行”，不再为空；证据 JSON 只保留片段长度与“含查询词”布尔，不落正文片段。
- `GET /api/query/aggregate?query=企业安全文化&max_sites=2`：HTTP **200**，外部 `items=[]`，`local_pdf_hits=5`，`stats.local_pdf_hits=5`；首条 `AQ 9004-2025 / 企业安全文化建设指南 / 现行 / page 4`，无 `current_path`，片段含查询词。
- 4 个 lineage 的 `GET /api/query/local-pdf/{lineage_id}`：

| 样本 | HTTP | Content-Type | 处置 | Cache-Control | 字节与目标一致 | 字节数 |
|---|---:|---|---|---|---|---:|
| S01 | 200 | application/pdf | `inline; filename*=utf-8''...` | no-store | 是 | 1,765,706 |
| GS-01 | 200 | application/pdf | `inline; filename*=utf-8''...` | no-store | 是 | 2,646,483 |
| S12 | 200 | application/pdf | `inline; filename*=utf-8''...` | no-store | 是 | 156,766 |
| S08 | 200 | application/pdf | `inline; filename*=utf-8''...` | no-store | 是 | 114,268 |

## 5. 自动化回归

- 新增 `tests/unit/archive_pdf/test_archive_pdf_archive_e2e.py`：真实 `OrganizerService` 搬移文字层 PDF、真实 `file_index` 写入、真实 `archive_standards` 归档钩子入队 PENDING、`drain_pending_jobs` 消费、`search_local_pdf_text` 命中且带标准号/名称/状态。
- 该文件独立运行：**1 passed**（2.95s）；并入 `tests/unit/archive_pdf` 后合计 **95 passed**（v1.20 为 94）；所选检索/归档回归 174 passed；迁移相关回归 141 passed；`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG 警告）。

## 6. 差异与验证边界

- 相对 v1.20 直接调用入队的验证，本次真实走通：扫描 → `archive_standards` 搬移 → `register_moved_standards` 钩子自动入队 → worker → 检索/聚合/路由；`file_index` 元数据 JOIN 实测通过。
- 仍为临时实例，不是目标部署实例；未覆盖 Win 真实入口、Web 构建产物、真实认证中间件。
- 本次走 `notify=False` 批量归档路径；默认 `notify=True` 的通知发送未在本验证中观察（两者共用同一钩子调用点）。
- `/aggregate` 外部站点为空替身，仅验证“外部空结果时本地命中仍返回”及元数据/片段/统计；未验证真实外部站点合并排序/高亮。
- 仅覆盖 4 份冻结样本；未做 B 全量 30 样本/页型豁免、FTS/中文分词、队列自动重试、PROCESSING/lease 接管、历史回填、真实库/配置/生产部署。
- 本验证未改产品代码、schema、契约语义；方案 v1.21、契约 v0.5、任务包已回写。

## 7. 产物

- `archive-e2e-result.json`（脱敏：无正文片段、本地命中对象无路径字段；保留结果、计数、元数据、片段长度与含词布尔）
- `archive-e2e-report.md`（本报告）
- `archive-e2e-run.log.txt`
- `scripts/run_archive_queue_e2e_validation.py.txt`
