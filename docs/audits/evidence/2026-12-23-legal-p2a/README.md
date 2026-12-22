# 法规合规 P2-A 验收证据（SAMR 部委来源 + 标准依据提供器，2026-12-23）

> 状态：**A0→A8 + 收口补口（A5 local_path、标准公告同事务 bump、SAMR 目录定期重跑/generation 失效链、P2-B 强制/被引用口径）开发落地；小样本实测 + 单测；P2-A 未合并 main、未部署、未开生产调度。**
> 基线：`feat/legal-compliance-p1` HEAD `1db49b9b`（schema 98）续做；本批**无新迁移**（schema 仍 98）。
> 方案/任务包：`docs/plans/2026-12-22-legal-compliance-plan-v6.4.md`、`docs/plans/2026-12-21-legal-compliance-p2a-task-package.md`；Task 0：`docs/plans/2026-12-23-legal-p2a-samr-task0.md`。

## 1. 本批落地

- **A0**：SAMR 四官方栏目 Task 0；选定 `samr_gz_zjh`（128）、`samr_gz_zjq`（107）、`samr_gz_lhzd`（45）、`samr_normative`（336），count 动态；不换部委。
- **A1**：不改 schema（列表有精确 total + pageNo，无需 cursor/total_known）。
- **A2**：`pilotstd/legal/sources/`（`base/http/registry/samr/samr_validity`）+ `pilotstd/legal/source_sync.py::SourceSyncService`（非 flk；full/incremental/reconcile/batch、pause/resume/max_jobs、日预算、snapshot、source_state/witness/generation）；P1 flk `LegalSyncService` 未改。
- **A3**：`docx_clauses.parse_text_clauses(lines)` 公共解析；官方详情 HTML 段落→条款；`第X条` 紧邻正文补空格。
- **A4**：`SamrAdapter` 列表/详情/正文/附件/文号/公布日/生效日/机关；`source_doc_id=art_<hex>`；默认待确认；详情 HTML hash + 附件 URL 留 meta。
- **A5**：`SourceSyncService.run_batch` + CLI `legal sync --source <samr> --mode batch --manifest PATH`；operator/batch_id/entries 校验、run notes 留 manifest hash、官方 URL 条目、同 UNIQUE 幂等；**local_path 条目已支持**：必须官方 gov.cn 凭证 URL+标题+source_doc_id，可选固定本地 sha256，DOCX/PDF/HTML 解析（`sources/samr_local.py`），写 `snapshot(method=LOCAL/http_status=0/fetch_mode=local_file)` 与 local_path/本地 sha/credential/batch/operator/manifest sha 到 meta，复用同一解析/条款/待确认/见证入库路径，不占 HTTP 日预算；缺凭证/非 gov.cn/缺标题/哈希不符拒绝。**边界：PDF 解析实现但未做真实 PDF 样本（挂账）。**
- **A6**：`sources/samr_validity.py` 读 `sjfg` 官方规章库 `timeValid`（2001 现行有效/2002 尚未生效），规范化标题唯一匹配；冲突/无匹配/未知码保持待确认；CLI `legal validity-enrich`；**目录变化与来源 generation bump 同事务，提交后重算受影响来源双见证；`legal_ministry_validity_refresh` 定期重跑（默认关闭）**。
- **A7**：CLI `--source` 动态（flk+四 SAMR），`legal sources`，`legal validity-enrich`；`legal.ministry.*`（含 validity_refresh）默认关闭；`docker/legal_scheduler.py` 注册/按开关挂 cron；单来源失败隔离。
- **标准依据提供器**：`pilotstd/legal/standard_basis.py`；单一 `standard` 见证；不进入 drift_mode 三态；`usable_until=next_check_at`（空则远期）；仅 `scheduled/disabled` + generation bump；同一 `evaluate_basis_gate`；**P2-B** 强制 GB / 推荐 GB/T+GB/Z adoption+evidence / 未知编号 scope_override+evidence；**标准公告刷新入口 `_persist.persist_batch` 同事务 bump**（成功/失败回滚测试）。
- **文档**：`docs/architecture.md`、`docs/onboarding/08-known-boundaries.md`、`docs/onboarding/27-implementation-log.md`、本 README、`docs/governance/capabilities_registry.md`（重新生成行号）。

## 2. 真实 HTTP 小样本（`live-samr-result.json`）

- 入口：真实 CLI `main()`，临时库 `C:\Temp\samr-p2-live-gh5v89o6`，1 QPS，`--mode full --max-jobs 1 --format json`。
- `--source samr_gz_zjh`：3 个列表页（128 行）+1 详情 = **4 请求**；`--source samr_normative`：7 个列表页（336 行）+1 详情 = **8 请求**；合计 **12 次 HTTP**、12 snapshot、`legal_daily_budget` day=2026-12-23 scope=all used=12。
- 两次均 exit **2 paused(max_jobs)**：jobs done=1、failed=0、pending=127/335；`list_complete=1`、`total_at_start=128/336`、`next_page=4/8`；未跑全量。
- 落库：部门规章《涉企收费违法行为处理办法》（publish 2026-12-04、effective 2027-01-01、机关“国家市场监督管理总局、中华人民共和国财政部”、17 条）；部门规范性文件《铁路产品认证管理办法》（publish 2024-05-07、文号 国市监认证发〔2023〕22号、29 条）。
- 有效性：两条均 `待确认`、`evidence_level=L1`；`list_at=detail_at` 写入；source_state 因 paused(max_jobs) 为 `task_state=skipped`、generation=1、`drift_mode=healthy`、`catchup_state=''`（未完成 full，不伪造 done）。
- 边界：此样本只验证真实入口/解析/台账/暂停，不证明全量或长跑；没有开启调度、没有写生产。

## 3. A6 真实目录（`validity-enrich-real-result.json`）

- 真实调用 `run_samr_rule_validity_enrichment`（`sjfg getLawStore.do`，validLevel=规章，pageSize=50）：官方库返回 289 行、规范化去重 **287** 个规章标题。
- 对真实小样本已入库的 1 条规章《涉企收费违法行为处理办法》：`unmatched=1`，保持 `待确认`/L1；不猜现行。其余 0→无。
- 单测覆盖 2001→现行、2002→即将实施、冲突/未知码/无匹配/非规章来源保持待确认。

## 4. 测试与门禁

- 法务+CLI：**93 passed**（`tests/unit/legal` + `tests/cli/test_legal_cli.py`；`test_samr_p2_v64.py` 7、`test_samr_validity_v64.py` 3、`test_standard_basis_v64.py` 4、`test_standard_announcement_bump_v64.py` 1、CLI 8）。
- 含迁移/公告/门禁回归：**367 passed**（法务+CLI + `test_migrations_latest_schema/full/blank_db` + `test_gate_ast_refactors` + `test_check_gate_ast_only` + `test_arch_layers_gate` + `test_config_migrate` + `test_announcement_matcher_full` + `test_announce_reparse_audit_027417` + `tests/announce`）。
- 门禁：`bash scripts/check_all.sh --fast --guards --local` **exit 0**；`bash scripts/check_all.sh --fast --guards --ci` 严格模式 **exit 0**；`check_g_064_intent_comments.py` 0 违规；ruff 通过。
- 已知环境告警：G-012 注释 `[LANG]` 对既有历史文件不阻断；G-010 STALE 警告为历史文件行数，本轮无超限。

## 5. 验收/完成度与未验证边界

| 项 | 状态 | 说明 |
|---|---|---|
| Task 0 SAMR 可用性/真实入口 | ✓ 实测 | 四栏目 API、详情正文、附件、PubDate；12 请求小样本。 |
| A1 迁移 | N/A（已论证不改） | schema 98；无副本迁移/回滚需求。 |
| A2/A3/A4 来源/解析/CLI | ✓ | 单测 + 真实小样本；P1 flk 回归。 |
| A5 batch manifest | ✓（URL + local_path） | local HTML/DOCX 单测 + CLI manifest 测；缺凭证/非 gov.cn/缺标题/哈希不符拒绝；PDF 路径实现但真实 PDF 样本未验（挂账）。 |
| A6 有效性 | ✓ | 规章官方目录；冲突/无匹配/未知码保持待确认；目录 changed 同事务 bump + 重算双见证；定期重跑入口默认关。规范性文件无官方目录→待确认；全量匹配率未验。 |
| A7 调度 | ✓ 默认关 | 注册 incremental/reconcile/validity_refresh；未开生产调度、未跑真实定时。 |
| 标准依据提供器 | ✓ 单见证 | 同事务公告 bump（成功/回滚）、generation/disabled/远期/拒放行单测；P2-B 强制/被引用范围门单测；引用关系自动抽取未做。 |
| P2-B 范围口径 | ✓（提供器门） | 文档 `docs/plans/2026-12-23-legal-p2b-standard-scope.md`；调用方提供 adoption/scope 证据；非 P4 审查、非自动引用抽取。 |
| 全量/长跑/真实漂移 | 未验证 | SAMR 全量 616 未跑、1 QPS 长跑未验；部委无 sxx 漂移采样；长周期抽样未验。 |
| 其他边界 | 挂账 | P4/LLM 未做；其他部委未接；引用关系自动抽取/事件驱动重审未做；不合并 main、不部署、不写生产。 |

## 6. 最终测试/门禁回填

- 法务+CLI：`python -m pytest tests/unit/legal tests/cli/test_legal_cli.py -q` → **93 passed**（60.00s）。
- 含迁移/公告/门禁回归：上述扩展集 → **367 passed**（91.50s）。
- 本地门禁：`bash scripts/check_all.sh --fast --guards --local` → exit **0**。
- CI 严格模式：`bash scripts/check_all.sh --fast --guards --ci` → exit **0**（含 docs_sync_check / capabilities sync / 文档死链等）。
- `python scripts/check_g_064_intent_comments.py` → `violations=0` PASS。
- G-010 行数：`docker/app.py::_start_all_schedulers()` 通过拆出 `docker/legal_scheduler.py` 回到 ≤80；`samr.py` 拆 helper 后 ≤80；新增文件均 ≤400 有效行。
- 说明：本轮只是开发分支提交，未合并 main、未部署、未写生产、未开启调度；P1 已发布版本仍 main@4d55d4ef。

## 7. 收口补口（2026-12-23，P2-A 收口依据）

- **A5 local_path**：`test_samr_p2_v64.py` 新增 local HTML + local DOCX 批次、凭证/标题/sha 拒绝测试；`tests/cli/test_legal_cli.py` 新增真实 CLI `--mode batch --manifest`（临时库、本地 HTML、无网络）/调度注册测试。`legal_source_snapshot` 本地事件 `method=LOCAL/http_status=0/fetch_mode=local_file/response_sha256=文件 sha`；`legal_daily_budget` 不增长；文档 meta 含 local_path/本地 sha/credential_url/batch_id/operator/manifest_sha256；复用同一 `legal_clause`/`legal_validity`（待确认 L1）/双见证入库。
- **标准公告刷新同事务 bump**：`test_standard_announcement_bump_v64.py`：`persist_batch` 成功后 `standard_basis` generation 0→1、旧见证 `witness_fresh(...)=False`、新见证 based_on=1；模拟缓存写失败时公告写与 bump 一起回滚，generation 仍为 1。`tests/test_announcement_matcher_full.py` 等公告测试 95 passed 验证既有刷新流程不回归。
- **SAMR 目录定期重跑 + generation 失效链**：`test_samr_validity_v64.py::test_validity_directory_periodic_rerun_breaks_old_generation`：目录发现现行→同事务写回状态/evidence 并 bump `samr_gz_zjh` gen 0→1，旧见证 stale；提交后 refresh 写 gen1 见证，`check_document_basis` 放行；二次幂等重跑 changed=0、不 bump；`run_scheduled_ministry_validity_refresh_job` 默认关闭、开启后走同一链；调度单测确认 `legal_ministry_validity_refresh` cron 仅在开关开启时注册。
- **P2-B 强制/被引用口径**：`test_standard_basis_v64.py::test_p2b_scope_mandatory_or_referenced_adopted` 覆盖 GB 强制、GB/T 无依据拒绝、合同/企业声明 adoption+evidence 放行、未知编号及 scope_override 证据；口径文档 `docs/plans/2026-12-23-legal-p2b-standard-scope.md`。
- 剩余挂账：本地 PDF 真实样件、真实公告刷新触发和目录定期任务长跑、P2-B 引用关系自动抽取/P4 事件重审；SAMR 全量 616/1 QPS 长跑未跑；部委无 sxx 漂移采样；未开生产调度、未合并 main、未部署。
