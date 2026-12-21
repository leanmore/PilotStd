# 法规合规 P1-B 验收证据（2026-12-21）

- 基线：`origin/main@04105a65` + P1-A 提交 `01338f4e`（分支 `feat/legal-compliance-p1`，临时 schema 95）；P1-B 分支上暂用 schema 96，合入前按最新 main 重分配。
- 环境：Windows、`D:\PilotStd\.venv\Scripts\python.exe`、临时 `%TEMP%`、不碰生产库；未 push。

## 1. 真实 gbrq 增量小样本（`live-gbrq-result.json`）

- 真实 CLI `python -m pilotstd.cli.commands` 的 `main()` 路径（脚本内配置临时 `host_paths`，不是生产 DB）：
  `legal sync --source flk --mode incremental --window-start 2026-12-09 --window-end 2026-12-09 --max-jobs 1 --format json`
- 1 QPS、临时库、共 **4 次** HTTP 请求（1 列表 + 详情 + 取下载链接 + 下载 DOCX），全部 200；`snapshot_count=4`。
- 结果：exit code **0**，run status `completed`，`total_at_start=1`、`jobs.done=1`、`failed=0`；job attempts=1。
- 入库：《生产安全事故隐患排查治理条例》（bbbs `ff808181a22bcb4901a27c8f8d7f2f29`），`validity_status=即将实施`（官方 sxx=4、2027-01-01 生效），`content_status=parsed`，60 条 `legal_clause`。
- 另以同一临时库执行 `legal runs --format json --limit 5`：exit 0，输出该 run 及 jobs 计数。
- 这证明 gbrq 过滤参数经 CLI→service→collector→client 真实透传并完成一次抓取；不证明 1 QPS 长跑、全部类别或全量抓取。

## 2. v95→v96 副本库 apply + rollback（`migration-accept-result.json`）

- 用 P1-A 提交 `01338f4e` 代码在 `%TEMP%` 创建真实 v95 副本库 → 用本分支代码打开自动迁移到 **96**，新增 `legal_sync_run`/`legal_ingest_job` 及索引；备份 `pre_migration_v95_to_v96.bak`。
- 旧表（含 P1-A 五张 legal_* 表）行数与 schema 对象在 apply 后完全未变（行数合计 28，见表结构证据 JSON）。
- 用迁移前备份恢复到独立 `rollback.db`：schema 回 95、无 sync 台账新表，旧表行数与 schema 对象与基线完全相等。

## 3. 测试/门禁（命令输出留痕）

- `tests/unit/legal` + `tests/cli/test_legal_cli.py`：**43 passed**（P1-A 30 + P1-B 13）；新增先红后绿。
- 迁移相关 `tests/test_migrations_latest_schema.py` + `tests/test_migrations_full.py`：127 passed（P1-B 新增后）。
- 目标门禁：ruff check/format、G-010、G-012 schema/注释密度、G-047、G-050、G-064、G-048/052、G-031 等；本轮实跑 `bash scripts/check_all.sh --fast --guards --local` exit 0，`bash scripts/check_all.sh --fast --guards --ci` 严格模式 exit 0；G-064 单独复跑 0 违规。
- P1-A 未验证项继续挂账：只有 1 篇法律真实 HTTP；1 QPS 长跑未验；其他类别/决定类 DOCX 覆盖未验；部委来源/强制国标依据/LLM 未做；全量后端/前端测试到整合点再跑。
