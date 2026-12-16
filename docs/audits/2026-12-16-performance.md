# 六维盘点：性能（第三维一页，2026-12-16）

> 基线：`main` `27420645`（0.275.5）；PF-01 修复纳入 v0.275.6。生产仍为 `01213e2d`
> （0.275.3，用户已核实）。依据：`docs/plans/2026-12-15-next-audit-plan.md` 第 4 节；
> 生产只读副本/只读文件拷贝 + 临时根，未写生产、未重启服务。下一维按计划为升级回滚 → Win 真机。

## 1. 结论摘要

| 项 | 结论 |
|---|---|
| 本轮新增阻断 | 0 |
| 本轮新增需修 | **0**（PF-01 已修，v0.275.6） |
| 性能回归（副本场景） | 数据对账/扫描/备份/恢复/演练均未超时；PF-01 修复后聚合接口 p95 < 2s |
| 新增观察 | 公告列表 p95 4.12s；备份演练约 7.7s；大文件 hash 采样行为见 §3 |
| 现有 perf 测试 | `tests/perf/` 5 passed（纯逻辑/PDF 基线） |

## 2. 负载与数据

- 生产只读副本：`prod_copy_20261215.bak`，**277,291,008 字节**；`file_index` 1,127 +
  `doc_index` 1,392 = 2,519 个索引文件；`announcement_record` **236,199** 行；副本约 751,373 行。
- 临时库根：2,519 个合成小文件（合计 **661,387 字节**）；对账包含 11 个检查分组 + 6 个
  guard checks；副本对账 `drift_total=94`（合成根差异，不作生产健康结论）。
- 备份/恢复：264 MiB 副本；`Database.backup` 与 SQLite 在线恢复；演练 `run_backup_drill`。
- 大文件：从 `Y:\standards` 只读拷贝生产最大的 10 个文件（合计 **1,603,591,717 字节**）到临时目录；
  不修改源文件。
- 接口：本地 `TestClient` 加载 `docker.app`，使用生产副本 DB + 临时根 + 临时配置，带 admin 会话；
  不是生产 HTTP 流量。

## 3. 真实大文件：扫描 + hash + I/O 量级

- 最大 10 个文件：2 个 221MB RTF、2 个 181MB PDF、1 个 148MB PDF、1 个 141MB PDF、
  2 个 133MB PDF、1 个 125MB PDF、1 个 115MB RTF；完整清单见
  `evidence/2026-12-16-performance/perf-largest-files.json`。
- 从 `Y:\standards` 只读拷贝：**20.882s**，约 **73.2 MiB/s**（合计 1.60GB 读取/写入临时盘）。
- 应用 `hash_file_content`：10 个文件共 **11,141,120 字节实际读入**（每文件 1MB 头 + 64KB 尾），
  耗时 **0.019s**；实现明确对 >1MB 文件采样而非全量。
- 对照全量 SHA-256（仅用于量级比较，不是应用指纹）：读 1.60GB，耗时 **1.841s**。
- `FileScanner`（本次配置显式包含 `.rtf`，确保两个最大 RTF 参与）：10 个文件 3 次
  **0.021/0.017/0.017s**；与合成根 **2,519 个、0.66MB 文件 0.764s** 对比，文件数量/每文件
  固定开销主导小文件扫描，大文件成本被采样 hash 限制。
- **结论**：真实大文件在本应用路径上的 hash I/O 量级约 **10.6 MiB**，不是文件总大小 1.60GB。
  D-62 已记录：采样哈希是现有判重/内容指纹设计，不是缺陷；是否在判重时对大文件补全量比对，
  留用户决定，本轮未改。

## 4. 关键接口 p95

### 修复前基线（v0.275.5）

| 接口 | 方法 | 样本 | p50 | p95 | 结果 |
|---|---|---:|---:|---:|---|
| `/api/query/aggregate`（`query=GB/T 1591-2026&max_sites=1`） | GET | 3 | **31.55s** | **31.84s** | 200；见 PF-01 |
| `/api/monitor/data-reconcile/preview` | GET | 5 | **0.708s** | **0.753s** | 200；含 11 组 + 6 guard |
| `/api/tasks?page=1&page_size=20` | GET | 10 | **0.0138s** | **0.0160s** | 200；任务列表 |
| `/api/announce/results?page=1&page_size=50` | GET | 10 | **4.090s** | **4.118s** | 200；公告列表 |
| `POST /api/query`（5 个缓存号，`force_refresh=false`） | POST | 10 | **0.0447s** | **0.0553s** | 200；5/5 found，5/5 downloadable |

### PF-01 修复后验收（v0.275.6，同一 236,199 行副本）

| 路径 | 样本 | p50 | p95 | 结果 |
|---|---:|---:|---:|---|
| `/api/query/aggregate?query=GB%2FT%201591-2026&max_sites=1` | 10 | **0.240s** | **0.350s** | 200；本地 FTS 搜索 0.017s |
| `/api/query/aggregate?query=GB%2FT%201591-2026&max_sites=6` | 5 | **0.442s** | **0.466s** | 200；外部站点仍独立超时 |
| `/api/query/aggregate?query=GB%2FT%2032320-2015&max_sites=1`（本地命中） | 10 | **0.180s** | **0.240s** | 200；本地 7 行 |

本地源超时注入：`local_timeout=0.05s`，人为延迟 `search_announcements` 0.3s；接口返回 200，
`items` 仍含外部结果 `["GB/T 32320-2015"]`，`sites[]`/`stats.sites_detail[]` 中 `公告缓存`
为 `ok=false / error="timeout" / error_kind="timeout" / elapsed_ms=50`。

### PF-01（v0.275.5 发现，v0.275.6 已修）聚合搜索本地公告查询全表 LIKE

- 根因：`/api/query/aggregate` 的本地源 `_append_local → search_announcements` 对
  `announcement_record` + `announcements` 做 4 列 `LIKE '%...%'` 并带相关子查询；
  `EXPLAIN QUERY PLAN` 为 `SCAN r` + TEMP B-TREE。直接调用搜索 31.448–31.733s，接口 p95 31.84s；
  本地源在外部站点并行结束后才执行，不受 `total_budget=12s` 约束。
- 修复：schema v92 `announcement_search_fts`（FTS5 trigram，`rowid=announcement_record.id`）+
  触发器同步；`search_announcements` 改走 `MATCH`。本地源改为独立线程，与外部站点并行；
  `query.aggregate.local_timeout`（默认 2.0s）独立，超时只降级本地源。
- 证据：`evidence/2026-12-16-performance/perf-api-local-search.md`（修复前 31s）、
  `perf-api.json`（修复前接口）、`perf-pf01-acceptance.json`、`perf-pf01-timeout.json`（修复后）。

### 观察（不作为本轮需修）

- `/api/announce/results` p95 **4.12s**：用户可见但未命中既有超时阈值；本轮列为观察。
- 备份演练 **7.71s**、备份创建 **2.34s**、恢复 **2.27s**；无超时/阻塞证据，列为观察。
- `POST /api/query` 本地缓存路径在命中 5 个公告缓存号时 p95 **0.055s**；未命中号会走站点查询，
  不能把该结果外推到全量查询。

## 5. 调度器与手动 op 重叠

场景：生产副本 + 临时根，同时执行

- 调度器 `data_reconcile` 作业体（`run_scheduled`）
- 手动维护 op `data_repair` apply（dry-run 计划 92 项；apply 自动备份 + 92 行更新）

结果（单次）：

| 侧 | 墙钟 | 结果 |
|---|---:|---|
| 调度器 `data_reconcile` | **0.838s** | `stored=true`，`drift_total=94` |
| 手动 `data_repair` apply | **2.763s** | `applied_rows=92`，备份已生成，`audit_id=16185` |
| 合并观察 | — | 两侧均成功；未观察到 `op_locked` / `database is locked` / 超时；`MAINTENANCE_OP_APPLY_FAILED` 0 条 |

说明：重叠的是定时巡检作业体与手动 op；未做 APScheduler 包装层、较多并发或生产网络的重叠压测。
证据：`evidence/2026-12-16-performance/perf-overlap.json`。

## 6. 覆盖边界

- **已测**：真实生产最大 10 文件只读拷贝的扫描/hash；5 个关键接口的本地 TestClient p95；
  调度器巡检作业与手动数据修复 op 的一次真实重叠；PF-01 修复后同一副本的 aggregate 验收与
  本地源超时注入。
- **未测**：生产 HTTP/反代/TLS 链路、真实网络适配器延迟分布、导出/检索入口、多进程调度重叠、
  真实附件 612/隔离区批量、真实大文件全量 hash 不在应用路径内。
- p95 样本量小（接口 3–10 次，大文件 3 次扫描，重叠 1 次）；Windows 本地临时目录与生产容器
  硬件/文件系统不同；全部数据来自副本/临时根，未修改生产数据库、未部署。

## 7. 复现

临时脚本：`C:\Temp\perf_audit.py`（数据对账/扫描/备份/恢复）、`perf_large_files.py` /
`perf_large_io.py`（真实大文件）、`perf_api.py` / `perf_api_cache_timing.py`（接口基线）、
`perf_pf01_acceptance.py` / `perf_pf01_timeout_acceptance.py`（PF-01 验收）、
`perf_overlap.py`（调度器 + 手动 op 重叠）。原始输出：
`docs/audits/evidence/2026-12-16-performance/`。
