# 法规合规 v6.4 P1 修正验收证据（2026-12-22）

> 状态：**P1 修正（抓取层事实/新鲜度/队列/运行期/使用层闸门纯函数与服务）已补齐并通过本包 §2.4 验收；P2 未启动。**
> 基线：`origin/main@4d55d4ef`（v0.281.0，schema 96）；分支 `feat/legal-compliance-p1` 基于该提交；本批 schema **98**（临时，整合时按最新 main 动态重分配）。不动 main、不部署、不写生产、未开启调度；`legal.incremental.enabled`/`legal.reconcile.enabled` 默认仍 false。

## 1. 本批落地（v97 → v98）

### 1.1 数据层

- v97 `_migrate_legal_freshness.py`：`legal_validity` 追加 `list_at/detail_at/last_sampled_at/coverage_annotation`；`legal_sync_run.pause_reason`；新表 `legal_source_state`、`legal_witness_conclusion`；`state_generation` 同 UPDATE bump 的失效协议。
- v98 `_migrate_legal_runtime.py`：`legal_source_state.catchup_state`；新表 `legal_source_alert`（告警台账）、`legal_daily_budget`（day+scope 原子日预算）。
- 迁移版本由 `CURRENT_SCHEMA_VERSION=98` 动态使用；旧迁移 v95–v97 原文未改。

### 1.2 抓取层

- 新鲜度/闸门：`freshness.py`（双见证 `usable_until` 单标量、降级宽限与上界、pending_healthy flip、断供、generation；`evaluate_basis_gate`）、`basis_gate.py`（使用层服务：单 JOIN 读 witness 行+当前 generation，L2 正面证据存在性，现查只加严）、`feed_contract.py`（expected_type/喂养活性）。
- 状态漂移：`reconcile.py` + `sync.py`：已存在文档比较 `sxx/sxrq`；一致逐文档写 `list_at`；不一致同一 UPDATE 置 `待确认`+`next_check_at`；null-safe 不判漂移但入 detail 队列；degraded 时停 sxx 比对，pending_healthy 双跑恢复；fill 追平只补缺；reconcile total 对账 notes（previous_total/total_delta）。
- 统一 detail 队列/worker：`detail_queue.py`（四类去重、优先级、drift 确认 10% 配额、aging、抽样/确认写入）、`collector.recheck_document`（detail+官方 DOCX 成功才写 status/evidence/detail_at；坏档/空正文不伪造）、`collector.sample_detail_status`（只写 `last_sampled_at`）、`detail_recheck.py`（worker + 周抽样运行器）。
- 抽样/生命周期：`drift_sampler.py`：每周 30 随机 + 20 深页/曾 null 段（不足随机补足+标记）；滚动 4 周/200 样本/连续 ≥2 窗降级；4 周 0 不一致→pending_healthy；pending_healthy 双跑/逐文档 flip/全部 flip→healthy；pending 回流 degraded；reconcile 单周期漂移率≥5% 直接 degraded。
- 追平与预算/熔断：`catchup.py` + `sync_runtime.py`：full completed→`fill_pending`→fill reconcile（只补缺）→`sxx_pending`→sxx 对比→`done`；分日靠 daily_cap 暂停/续跑；`compute_incremental_window`/`run_new('incremental')` 双重要求 completed full 且追平完成。`budget.py`：单条 UPSERT 原子日预算（scope=all）、reconcile 页数/变更率/队列抽样估算、多源降级轮转分配（主力优先、超额 deferred）。`flk_client.py`：连续 307/429/403/空响应/封禁达阈值→`CircuitBreakError`，`pause_reason=circuit_break`、`task_state=paused_circuit_break`、不自动 resume。`alerts.py`+`monitor.py`：熔断/降级/恢复/reconcile paused/failed/skipped/无成功 reconcile>1.5×周期/degraded 宽限上界告警；熔断开放抑制 stale reconcile 告警。
- `sync_jobs.py`/`sync_runtime.py` 拆出守 G-010；CLI 参数/退出码/既有入口兼容。

## 2. 迁移验收

- `migration-accept-result.json`：已发布 `4d55d4ef` 代码建 v96 真实副本库 → 本分支迁到 97；旧表行数/schema 对象不变；备份 `pre_migration_v96_to_v97.bak` 恢复回 96。
- `migration-accept-v98-result.json`：HEAD v97 代码建 v97 真实副本库 → 本分支迁到 98（两新表 + catchup 列）；旧表行数/schema 对象不变；备份 `pre_migration_v97_to_v98.bak` 恢复回 97、无 v98 新表。
- `tests/test_migrations_latest_schema.py` + `tests/test_migrations_full.py` 全过；空库全迁移链与重复迁移幂等见单测。

## 3. 真实 HTTP 小样本（`live-gbrq-v2-result.json`）

- 真实 CLI `main()`：临时库（预置 completed full + catchup_state=done）、1 QPS、窗口 2026-12-09..2026-12-09：
  `legal sync --source flk --mode incremental --window-start 2026-12-09 --window-end 2026-12-09 --max-jobs 1 --format json`
- **共 4 次 HTTP**（list / detail / download_link / download_file），4 条 snapshot，全部 200；budget 台账 `used=4`（共享 scope=all）。
- exit 0、run `completed`、total_at_start=1、job done1 attempts1；《生产安全事故隐患排查治理条例》`即将实施`、`content_status=parsed`、60 条 clause。
- 新机制落库：`detail_at=2026-12-22T21:26:18+08:00`、`next_check_at=2027-01-01T00:00:00+08:00`（sxx=4 即将实施）、`list_at=''`；witness detail `usable_until=2027-01-22T21:26:18+08:00`、`based_on_generation=0`；list witness `usable_until=null`；source_state `healthy/scheduled/generation=0/catchup_state=done`。`legal runs --format json` exit 0。
- 未验证边界照旧：全量 3.2 万未跑、1 QPS 长跑未验、其他类别 DOCX/lsyg/xgwj/部委来源/LLM 未验证；本样本不证明全量或长跑。

## 4. 测试与门禁

- 法务+CLI：`tests/unit/legal` + `tests/cli/test_legal_cli.py` **74 passed**（P1-A 30 + P1-B 13 + v6.4 31：freshness14/runtime8/detail5/lifecycle4）。
- 含迁移与 gate 回归：**226 passed**（74 + 迁移 127 + gate 25）。
- 门禁（最终提交状态）：`bash scripts/check_all.sh --fast --guards --local` exit 0；`bash scripts/check_all.sh --fast --guards --ci` exit 0；G-064 0 违规；G-010/G-012/G-047/G-048/G-050/G-052 等通过；ruff/mypy 通过。

## 5. 任务包 §2.4 验收逐条

| 验收项 | 状态 | 证据 |
|---|---|---|
| list_seen==total_at_start；跨页重复0；失败清单；每响应 snapshot | ✓ 回归 | P1-B 13 例 + 真实 v2 4 snapshot；本批 catchup fill/sxx 仍走同一列表覆盖逻辑 |
| DOCX 正文/raw_file_sha256/分类；content=null 非失败 | ✓ 回归 | P1-A 30 例；detail recheck 用官方 DOCX 解析，坏档不伪造成功 |
| sxx 映射；sxx=4 next_check；sxx=2 未验证 | ✓ | normalization 测试；full 写 next_check（runtime 测试）；sxx=4 到期复检转现行（detail 测试）；sxx=2 gate `unverifiable_status` |
| 迁移副本库 apply+rollback；旧表不变；不写死 | ✓ | 两个 migration JSON；`CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 动态测试 |
| property：mode×witness×expected_type×sxx-null×task_state×过渡态×generation | ✓ | `test_freshness_v64.py::test_property_matrix...` + `test_lifecycle_v64.py::test_feed_contract_full_matrix...`；翻转/宽限/flip/generation stale 另测 |
| 状态漂移：bbbs/gbrq 不变 sxx 3→1；旧增量抓不到、新 reconcile 抓到 | ✓ | runtime catchup sxx 阶段 b1 sxx 3→1→待核+next_check；degraded 停比对测试；真实样本 |
| 首次 sxx 追平 + 填充期追平：串行、分日、逐文档 list_at | ✓ | `test_post_full_catchup_fill_then_sxx...`（fill 不写 list_at；sxx 逐文档写）；daily_cap 分日/续跑沿用 P1-B pause/resume 逻辑；预算估算含 reserve |
| 统一 detail 队列/优先级/drift 10%/sxx4 预留/aging | ✓ | `test_detail_queue_priority_and_drift_budget`（sxx4 首位、drift≤1/10、aging 旧 detail 优先）；worker 单测 |
| 抽样 4 周/200/连续2窗/池不足/pending_healthy 双跑/flip/宽限上界/告警/generation/stale 拒放 | ✓ | `test_lifecycle_v64.py` 4 例 + detail 5 例 + monitor 测试 |
| 总预算/熔断/多源同降 | ✓（P1 能力） | `test_daily_budget...`/共享预算/熔断 trip/不自动 resume；`allocate_rotation_budget` 主力优先+deferred；daily stale 告警与熔断抑制；多源实站接入归 P2 未验证 |
| 闸门：null/过期/generation→拒；status/证据/coverage/现查加严；sxx=2 unverifiable | ✓ | `test_gate_rejections...`、property 矩阵、`test_basis_gate_service...`（stale 即使现查现行也拒；重算后可放行） |

## 6. 明确未验证 / 边界

- **P2 未开始**：部委规章/规范性文件来源 0 个、Task 0 未取证、标准依据提供器未接。
- 全量 3.2 万未跑、1 QPS 长跑未验、其他法规类别/决定类 DOCX、lsyg/xgwj 全语义、强制国标依据、LLM/合规审查未做。
- 多源同降目前只有预算分配纯函数与单来源 flk 实测；多源真实降级顺延未验（归 P2）。
- 抽样周运行器/队列 worker/监控告警已提供可调用服务与单测；未接生产调度（默认关闭，不写生产）；未验证真实长周期漂移。
- 已有 P1 发布 main `4d55d4ef` 未被本批改写；本批仅 feat 分支提交；未合并 main、未部署、未发版。
