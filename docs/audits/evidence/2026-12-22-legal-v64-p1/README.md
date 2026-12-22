# 法规合规 v6.4 P1 修正验收证据（2026-12-22）

> 状态：**P1 修正部分完成，未达到“P1 验收全过”；按任务包“P1 验收全过才进 P2”未启动 P2。** 本文件逐项如实标注，不把未做写成已验证。
> 基线：`origin/main@4d55d4ef`（v0.281.0，schema 96）；分支 `feat/legal-compliance-p1` 已 rebase 到该提交；本批 schema **97**（临时，整合时按最新 main 动态重分配）。不动 main、不部署、不写生产、未开启调度。

## 1. 本批已落代码

- schema v97：`pilotstd/core/db/_migrate_legal_freshness.py`（`legal_validity` 追加 `list_at/detail_at/last_sampled_at/coverage_annotation`；`legal_sync_run` 追加 `pause_reason`；新表 `legal_source_state`、`legal_witness_conclusion` 与索引）；`_constants.py`/`migrations.py` 同步；旧迁移未改。
- 新鲜度与闸门：`pilotstd/legal/freshness.py`（`SourceState`/`WitnessConclusion`/`GateDecision`，`derive_conclusions`，`witness_fresh`，`evaluate_basis_gate`，source_state get/transition/refresh/read）；`reconcile.py`（reconcile 列表 `sxx/sxrq` 比对、null-safe、漂移置待核、拒绝写 detail 证据）；`detail_queue.py`（统一 detail 队列、sxx=4 优先、drift 确认 10% 配额、确认/抽样写入）；`drift_sampler.py`（滚动 4 周/200 样本/连续 2 窗降级建议）。
- 同步编排：`sync.py` 增加增量 completed full 基线闸、full/reconcile 完成刷新双见证、task_state/generation 联动、`pause_reason`、reconcile 漂移调用；调度装配拆至 `sync_jobs.py` 守 G-010；`sync_repository.py` 加 `pause_reason`/`has_completed_full` 等；`collector.py` full 成功写 detail_at、sxx=4 写 next_check_at、使用 Status 字面量；`repository.py` 支持 detail_at/coverage 清空。
- 配置：`legal.reconcile_period_days=7`、`legal.detail_rotation_days=30`、`legal.reconcile.detail_confirm_ratio=0.1`；既有 incremental/reconcile 默认 false 未改；无 full_sync_on_init。
- 测试：`tests/unit/legal/test_freshness_v64.py` 新增 14 例；更新 P1-B 增量/调度测试先建 completed full 基线（符合新前置）。P1-B 测试契约其余保持，未删旧用例。

## 2. 迁移验收（`migration-accept-result.json`）

- 用已发布 `4d55d4ef` 代码建真实 v96 副本库 → 本分支打开自动迁移到 **97**：新增两表/四项 validity 列/`pause_reason`；自动备份 `pre_migration_v96_to_v97.bak`。
- 旧表行数、旧 schema 对象（排除新增表/索引）在 apply 后未变；用备份恢复独立 `rollback.db` 后 schema 回到 96、无新表、旧表行数一致。

## 3. 测试与门禁

- 目标测试：`tests/unit/legal` + `tests/cli/test_legal_cli.py` **57 passed**（P1-A 30 + P1-B 13 + P1 修正 14）；含迁移与 gate 回归合计 **209 passed**。
- 门禁：`bash scripts/check_all.sh --fast --guards --local` exit 0；`bash scripts/check_all.sh --fast --guards --ci` 严格模式 exit 0；`check_g_064_intent_comments.py` 单独复跑 0 违规；ruff check/format 通过；迁移 apply+rollback 通过。
- 未跑真实 HTTP（本批修改为状态/新鲜度/队列纯逻辑与迁移；沿用 P1-B 的 4 请求真实小样本证据，不冒充本轮重新实测）；未跑全量后端/前端测试，留到整合点。

## 4. 任务包 §2.4 验收逐条（当前事实，不粉饰）

| 验收项 | 状态 | 证据 / 缺什么 |
|---|---|---|
| list_seen==total_at_start；跨页去重；失败清单；每请求 snapshot | 既有 P1-B ✓ 回归 | P1-B 测试 13 例仍通过；本批未改列表覆盖逻辑 |
| DOCX 正文/raw_file_sha256/分类统计；content=null 非失败 | 既有 P1-A ✓ 回归 | P1-A 30 例通过；本批未改下载解析 |
| sxx 映射、sxx=4 写 next_check_at、sxx=2 未验证 | **部分** | full 成功为 upcoming 写 next_check_at；sxx=2 仍既有映射；本批未新增 lsyg/xgwj 语义 |
| 迁移副本库 apply+rollback；旧表不变；不写死 schema | **✓** | `migration-accept-result.json`；测试用 CURRENT_SCHEMA_VERSION |
| §5.7 property test（全枚举矩阵） | **部分** | 14 例含 `test_property_matrix_conclusion_windows_generation_and_gate` 枚举 mode×task_state×sxx-null×见证组合×generation 匹配；仍缺 expected_type/喂养任务活性全矩阵与 transition 全枚举 |
| 状态漂移（bbbs/gbrq 不变 sxx 3→1） | **✓ 核心** | `reconcile_existing_row` 单测；reconcile 已不再对存在文档一律 continue；未做真实 HTTP 复跑 |
| 首次 sxx 对比追平、两类峰值串行/分日 | **✗ 未完成** | 未实现分日追平批次与配额编排；full 完成后自动追平未实现 |
| 统一 detail 队列消费/优先级/预留 | **部分** | `build_detail_queue`/`plan_detail_batch` 纯函数+单测；没有真正消费 worker 把 detail 请求接回 collector |
| 抽样 4 周/200 样本/连续 2 窗、池不足、pending_healthy 双跑、flip、宽限上界 | **部分** | `evaluate_drift_windows` 纯函数+单测、`derive_conclusions` 宽限/flip/fault 单测、state transition 单测；没有自动调度、真实抽样采集与告警接线 |
| generation bump/重算/stale；首建 gen0 | **✓ 核心** | 同 UPDATE bump + refresh + 单测 X3；`transition_source_state` 无变化不 bump；重算可重跑 |
| 闸门：null/过期/generation→拒；status/证据/coverage/现查加严 | **✓ 纯函数** | `evaluate_basis_gate` 单测覆盖；`compliance` 服务层未建，未接 P4 |
| 总预算/熔断/多源同降 | **✗ 未完成** | 沿用 FlkClient 既有 daily_cap/snapshot 计数；未实现全请求池预算编排、阈值熔断自动转人工、告警接线 |
| 文档回写/门禁 | 本轮进行中 | 见最终汇报；`docs/architecture.md`、`core.md`、18/README、testing-baseline、08/27 本条另记 |

## 5. 明确未验证 / 边界

- 未对任何部委来源做真实抓取；**P2 未开始**（部委规章/规范性文件、标准依据提供器均未实现）。
- 未做全量抓取、1 QPS 长跑、其他类别 DOCX、lsyg/xgwj 全语义、LLM/合规审查。
- 电路熔断自动识别、运行期预算分配、队列 worker/告警、全量后追平均未实现；本文件不声称 P1 验收通过。
- 已有 P1-B 已发布 main `4d55d4ef` 未被本批改写；本批仅在 feat 分支提交（见最终汇报）。
