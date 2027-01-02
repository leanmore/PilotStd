# 归档 PDF 历史全文回填 · 生产执行 Runbook（P2-06 / DEP-03）

> 状态（2027-01-02）：**生产未执行**。用户 2027-01-01 决定“生产/真实库全量回填待 v0.284.0 部署后再执行”；生产最后已知为 v0.284.0 / schema 101 / status ok（2027-01-02 05:52 +08:00 只读，之后本机网络不可达）。
> 适用：Docker/Web 生产实例的 `pilotstd.db` 与库根（`storage.root_dir`，生产为 `/standards`）。只处理 `file_index` 中 active PDF，写 `archive_pdf_*` 五表；不改原 PDF、不改旧表、不改 schema/迁移。
> 关联：[P2-06 实施报告](../audits/evidence/2026-12-29-win-local-hits-closure/p2-06-backfill/p2-06-backfill-report.md)、[GOV-06 Web 控制设计](../plans/2027-01-01-archive-pdf-backfill-web.md)、[08 边界](../onboarding/08-known-boundaries.md)、[开放项台账](../plans/2027-01-01-governance-open-items.md)（DEP-03）。
> 红线：**先备份、先 dry-run、空闲窗口、单通道执行（CLI 与 Web 不能同时跑）、保留证据**；不自动启动、不在未执行前写“已回填生产”。

## 1. 背景与边界

- 工具：`archive-pdf-backfill`（`pilotstd/archive_pdf/b_backfill.py` → `run_backfill`；CLI 在 `pilotstd/cli/commands/archive_pdf.py`）。回填是**只读抽取原 PDF + OCR/文本索引**，写入 `archive_pdf_*` 五张表；不改 PDF、不删行。
- 生产渠道：
  - **v0.284.0（当前生产）**：只有容器内 CLI；没有 Web 控制。
  - **v0.285.0 起（含 v0.286.0，尚未部署）**：`/monitor/tasks?tab=maintenance` 的 `ArchivePdfBackfillCard`，admin 的 status/dry-run/start/stop 端点。
- 验证基线：仅**全新临时 30 样本历史库**全量回填 30/30 候选（28 COMPLETED + 2 PARTIAL；619 文本行/514,226 字符；墙钟 1,575.428s；复跑 0 候选；源/库 SHA 不变、`integrity_check=ok`；失败页 S25 p5、S28 p2/p4）。**生产库的候选数、覆盖率和耗时需 dry-run 实测，不能外推。**
- 不重试既有失败页；PARTIAL 且有文本行视为已覆盖；没有自动删除回滚；无自动定时/启动回填（`b_worker` 只消费 PENDING 重试 job，历史未索引文件没有 job）。

## 2. 执行前检查（窗口开始）

1. **记录基线**：`GET /api/health` 的 `version`/`schema_version`/`status`/磁盘余量；记录当前时间、操作者、生产实例。
2. **确认无并发回填**：Web/CLI 任一渠道均检查 `status` 与 `state`/`report` 文件；不要同时用 CLI 与 Web，也不要多个 `docker exec` 会话并行。当前单飞是**进程内**互斥（单 uvicorn 进程），不跨进程。
3. **备份（强制）**：
   - 通过 admin `POST /api/backup/create` 创建整库备份，`GET /api/backup/list` 记录最新备份文件名；或由部署主机用 SQLite backup API/停写复制做备份并记录路径。
   - **把该备份复制到 `backups/` 之外的安全目录**并记录：定时备份只保留最近 5 份 `pilotstd_*.bak`，回填前的基线备份不能被裁剪掉。
   - 可选：对备份做 `POST /api/backup/restore/dry-run`（`{"name":"<backup>"}`）只读预检；**不要**调用 restore apply。
4. **磁盘**：`/api/health` 的磁盘余量应能容纳“整库备份 + 回填后 `archive_pdf_*` 增量 + 运行报告/状态文件”；30 样本的 DB 增量仅作参考，生产规模未知。
5. **库根/配置只在服务端**：Web 控制不接受任何 DB/库根/脚本路径参数；CLI 默认取应用库与 `storage.root_dir`（`STANDARD_ROOT` 优先），不要传错路径。生产地址与容器名由运维窗口确认，本文不硬编码。

## 3. 渠道 A：v0.284.0 容器 CLI（当前生产可用）

> 命令在**容器内**执行（镜像已含 `pilotstd`；`scripts/` 不在镜像内）。请使用稳定终端/控制台；中断后 state 可续跑。`-it` 仅在需要交互输出时使用，长会话确保不被客户端断开。

```bash
# 1) 只读 dry-run（不写 state/不索引；--report 是唯一写出的脱敏报告）
docker exec -it <container> python -m pilotstd.cli.commands archive-pdf-backfill \
  --dry-run --report /app/data/backfills/archive_pdf_backfill_dryrun_<YYYYMMDD_HHMM>.json

# 2) 正式运行（默认 batch-size 10、相邻文件间隔 0.5s；可加 --limit N 分批；无 --limit 则跑完剩余候选）
docker exec -it <container> python -m pilotstd.cli.commands archive-pdf-backfill \
  --report /app/data/backfills/archive_pdf_backfill_run_<YYYYMMDD_HHMM>.json

# 3) 中断后继续（同一 state 文件，默认 <db>.backfill-state.json；不要加 --fresh）
docker exec -it <container> python -m pilotstd.cli.commands archive-pdf-backfill \
  --report /app/data/backfills/archive_pdf_backfill_run_<YYYYMMDD_HHMM>_resume.json
```

- 退出码：**0** = 本次运行完成（允许 PARTIAL/SKIPPED 与失败页）；**1** = 参数/配置/执行失败或存在失败项；**2** = 被中断（state 可续跑）。
- 常用参数：`--db`（默认应用库）、`--library-root`（默认 `storage.root_dir`/`STANDARD_ROOT`）、`--batch-size`（默认 10）、`--limit N`（本次最多处理 N 个候选）、`--min-interval-seconds`（默认 0.5）、`--state-file`（默认 `<db>.backfill-state.json`）、`--fresh`（忽略旧状态重新开始，**非必要不用**）、`--report`（脱敏 JSON）、`--format json|text`。
- 分批只是**操作者的窗口控制**（不是强制抽样）；按用户 2026-12-30 口径：空闲窗口、断点续跑、自然记录失败页，不另设抽样/阈值。
- 停止：中断终端（Ctrl+C/SIGINT）→ 退出码 2，state 逐项已原子保存；再次执行同一命令续跑。

## 4. 渠道 B：v0.285.0+ Web 控制（部署 v0.286.0 后使用）

页面：`/monitor/tasks?tab=maintenance` → 历史 PDF 回填卡片（`ArchivePdfBackfillCard`）。

1. 查看覆盖率（`total_active_pdfs`/`indexed_active_pdfs`/`unindexed_active_pdfs`/页/字符）与当前运行状态、state/report 摘要。
2. 点击 **dry-run**（只读）：返回候选/已选/排除计数与覆盖率；不写 DB/state/report。
3. 二次确认后 **start**：`{"confirm": true}`（后端硬约束）；后台线程执行，HTTP 立即返回；默认续跑、进程内单飞；`already_running` → 409。
4. 监控进度；需要时 **stop**（请求在当前文件完成后停止，断点保留；不阻塞 HTTP）。
5. 完成/失败/停止后查看状态与报告摘要；失败只写安全错误码，详细异常在服务端日志。

API 等价调用（admin session cookie + `X-CSRF-Token`；不要打印/保存凭据到仓库）：

```bash
curl -s -b cookies.txt http://<host>:9028/api/maintenance/archive-pdf-backfill/status
curl -s -X POST -b cookies.txt -H "X-CSRF-Token: <csrf>" \
  http://<host>:9028/api/maintenance/archive-pdf-backfill/dry-run
curl -s -X POST -b cookies.txt -H "X-CSRF-Token: <csrf>" -H 'Content-Type: application/json' \
  -d '{"confirm":true}' http://<host>:9028/api/maintenance/archive-pdf-backfill/start
curl -s -X POST -b cookies.txt -H "X-CSRF-Token: <csrf>" \
  http://<host>:9028/api/maintenance/archive-pdf-backfill/stop
```

- 生产 v0.284.0 **没有**这些端点；不要对 v0.284.0 调用。部署 v0.286.0 后先确认 `/api/health` 的 version/schema，再用卡片。
- **Web 控制缺口**：start 前**不自动备份**、无 `plan_token`/计划绑定、不写 `task_execution_history`；因此第 2 节的强制备份与手工留证必须执行，不能因为“点了开始”就跳过。

## 5. 执行后验收（缺一不可）

1. **再次 dry-run / 看 status**：记录 `candidates/selected`；期望所有候选已处理（复跑候选 0 或仅剩已记录的失败候选）。`overall` 的 completed/partial/skipped/failed/pages_* 与 state/report 一致。
2. **覆盖率**：`indexed_active_pdfs` 上升、`unindexed_active_pdfs` 下降；记录运行前后数字；未回填历史不会出现在本地正文检索中（UI 提示已说明）。
3. **数据库**：`PRAGMA integrity_check` 为 `ok`；`file_index` 行数不被回填改变；`archive_pdf_*` 五表行数增加；DB 大小与备份大小记录。
4. **抽查**：`/aggregate` 本地正文命中区可见新回填结果（或读 `stats.local_pdf_coverage`）；失败页/失败原因逐条记录（如 `failed_pages`）。
5. **原始文件**：抽取至少 1–2 份样本 PDF 的 SHA256 与运行前一致；B 通道不改 PDF。
6. **退出码/状态**：CLI exit 0/1/2 与报告一致；Web 状态 `completed/stopped/interrupted/failed` 与报告一致；**exit 1 / status=failed 不得写成完成**。
7. **证据归档**：dry-run 报告、运行报告、state 文件、备份文件名/安全副本路径、覆盖率前后、失败页、integrity 结果、Web 状态截图/摘要；更新台账 DEP-03 与 `08-known-boundaries`（生产回填状态）。归档位置可为 `docs/audits/evidence/` 或 `D:\PilotStd-archive`，并写清“已执行的生产证据”。

## 6. 失败与中断处理

| 现象 | 处置 |
|---|---|
| 退出码 2 / Web `stopped` / 进程重启后 `interrupted` | state 已保存；**不加 `--fresh`** 重新执行同一 CLI，或 Web 再次 start（默认续跑）；核对 `resumed`/已处理数 |
| 退出码 1 / `run.failed>0` / `failed_pages` | 保留报告与失败项；区分文件级失败与页级失败；**不反复硬刷**，记录后另案评估（如 OCR/页面类型/超大页/竖排等） |
| Web `failed` / 启动失败（`db_not_found`、`library_root_missing`、`config_invalid`、`start_failed`） | 不改路径参数硬试；按错误码检查 DB/库根/配置与日志；必要时回滚到备份 |
| 磁盘不足/服务异常 | 立即 stop（或中断 CLI）；不要继续写；评估是否用备份恢复 |
| 误用 `--fresh` | state 重置不删已有索引；确认实际已索引情况；如有数据异常，按第 7 节回滚 |

## 7. 回滚

- 回填**没有自动删除回滚**；回滚依据是**运行前整库备份**（第 2 节）。
- 首选：停写/维护窗口内用 `POST /api/backup/restore/dry-run`（`{"name":"<backup>"}`）→ 记录 `plan_hash` → `POST /api/backup/restore/apply`（`{"name":"<backup>", "plan_token":"...", "confirm":true}`）；只适用于同 schema 备份，恢复后重跑 `/api/health` 与完整性自检；恢复会丢失备份后的所有写入（含回填索引与业务新写入），记录恢复点。
- 手工回滚：停容器/停写后，用整库备份替换 DB（WAL 模式一并处理 `-wal`/`-shm`），再启动校验；操作见 `docs/ops/release-rollback.md`。
- 代码回退不会删除已写入的 `archive_pdf_*` 行；若只是代码回退，索引仍在，需按数据回滚边界处理。
- 不要手工删 `archive_pdf_*` 单表行当回滚（无受控删除路径，可能破坏 lineage/作业一致性）。

## 8. 已知缺口与边界（执行前必须知道）

- **无自动备份/计划令牌/任务历史**：CLI 与 Web 控制均需操作者手工备份与留证；Web 控制未接 `task_execution_history`，只能在审计 `ARCHIVE_PDF_BACKFILL_START/STOP` 与 state/report 中查。
- **单飞仅进程内**：多 worker/多副本、CLI 与 Web 同时运行不互斥；执行前确认单实例、单通道。
- **长时/资源**：生产候选与耗时未知；OCR CPU/内存占用可能影响在线查询；空闲窗口执行，必要时 `--limit` 分批或 stop 后择时续跑。
- **失败页不自动重试**；PARTIAL 且已有文本行视为已覆盖；搜索质量/覆盖率以实际报告为准。
- **状态/报告文件**：state 含真实 DB/库根路径（内部资料，不对外/不入公共附件）；report 为脱敏 JSON；文件不自动清理，保留至验收结束。Web 另写 `<db>.backfill-web-status.json` 与 `<db>.backfill-report.json`。
- **回填不改变 FTS 策略**：FTS 未采用，仅阈值触发评估；单字高频/超大文本行的检索性能边界见 `docs/onboarding/08-known-boundaries.md`。
- **不自动启动**：部署/重启/调度都不会自动开始历史回填；必须按本 runbook 人工发起。

## 9. 与 DEP-03 的收口口径

- 只有完成“备份 → dry-run → 实际运行 → 失败页/完整性/复跑核对 → 证据归档”后，才能把 DEP-03 标为关闭/已执行，并在台账写日期、生产版本/schema、备份文件、覆盖率前后与证据路径。
- 若只跑了 dry-run/小批或中途停止：如实写“部分完成/已停止，state 可续跑”，不得写成全量完成。
- 未执行前保持“生产未回填”，不得用临时 30 样本验证替代生产事实。
