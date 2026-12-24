# 任务包（执行版）：法规合规 P2-A 部门规章/规范性文件 + 标准依据提供器

> 2026-12-23（Asia/Shanghai）｜ 分支 `feat/legal-compliance-p1`（从 P1 收口 `1db49b9b` 续做；不合并 main、不部署）
> 基线：P1 收口 schema 98（v97/v98 已落）；方案依据 `docs/plans/2026-12-22-legal-compliance-plan-v6.4.md`。
> 本文是 2026-12-21 草案的执行修订：A0 Task 0 实测后，**原草案 A1 的 `cursor_json`/`total_known` 追加撤回**（SAMR 列表有精确 total + pageNo，不需要 schema 迁移）；A2 采用“P1 flk 服务不动 + 非 flk 专用 `SourceSyncService`”的隔离实现，降低对已发布 P1 的回归风险。
> Task 0 证据：`docs/plans/2026-12-23-legal-p2a-samr-task0.md`、`docs/audits/evidence/2026-12-23-legal-p2a/`。

## 1. 一句话目标与边界

为合规依据库接入 **部门规章 + 部门规范性文件**：先完成 SAMR Task 0 真实取证（首期用户指定，不换候选），再执行 A0→A8；默认全部保持待确认，只有官方有效性目录唯一匹配才写现行/尚未生效。P2 仍不做 LLM/P4、不接强制国标为法规、不改标准主表/标准链、不合并 main/不部署。

## 2. A0–A8 执行结果（本轮）

| 节点 | 本轮落地 | 验证/边界 |
|---|---|---|
| **A0 Task 0** | SAMR 官网四栏目 + 规章库真实取证；选定 `samr_gz_zjh/samr_gz_zjq/samr_gz_lhzd/samr_normative` 四个 source_site；`2026-12-23-legal-p2a-samr-task0.md` | count 128/107/45/336（动态）；有精确 total；不换部委。 |
| **A1 schema** | **不需要变更**（schema 保持 98）：列表 pageNo + count；run 复用 `next_page/total_at_start/notes_json`，job 复用 `row_json`；有效性证据复用 `legal_validity.evidence/evidence_level` | 无需迁移/回滚；P1 迁移与 98 基线不动。 |
| **A2 来源适配层** | 新增 `pilotstd/legal/sources/{base,http,registry,samr}.py`；新增通用 `pilotstd/legal/source_sync.py::SourceSyncService`（full/incremental/reconcile/batch、pause/resume、max_jobs、日预算、snapshot、source_state/witnesses/generation）。**P1 flk `LegalSyncService` 未改** | flk P1 全部回归；SAMR 复用 run/job 台账与 v6.4 来源态/双见证/usable_until；部委无 sxx，因此不做 flk sxx 漂移比对；incremental 日期按详情 PubDate 后过滤。 |
| **A3 正文解析公用** | `docx_clauses.py::parse_text_clauses(lines)` 供 HTML/PDF/DOCX 共用；补“第一条正文无空格”边界；`SamrAdapter` 从官方详情 HTML 抽段落 | DOCX 回归；SAMR 17/29 条真实正文；无正文→unparsed/empty_content，不伪造。 |
| **A4 SAMR adapter** | `sources/samr.py`：4 栏目 pageId；list/detail/正文/附件链接/文号/公布日/生效日/机关；`source_doc_id=art_<hex>`；默认待确认；详情 HTML 留 hash；附件链接留 meta | `tests/unit/legal/test_samr_p2_v64.py`（MockTransport）；真实 CLI 小样本 12 请求（`samr_gz_zjh` 4、`samr_normative` 8），1 QPS、临时库、--max-jobs 1，各完成 1 条后暂停；17/29 条；`live-samr-result.json`。 |
| **A5 批次 manifest** | `SourceSyncService.run_batch` + CLI `legal sync --source <samr> --mode batch --manifest PATH`；JSON 必须含 `operator/batch_id/entries`；URL 条目必须 `source_doc_id` + 官方 `url`/`source_url`；**`local_path` 条目必须带官方 gov.cn 凭证 URL + 标题 + 本地文件**；run notes 记 operator/batch/hash/local_path_entries，job row_json 保留条目（含 batch/operator/hash），meta 记 local_path/local sha/credential/batch/operator；本地文件写 `legal_source_snapshot(method=LOCAL/http_status=0/fetch_mode=local_file)`，DOCX/PDF/HTML 复用同一解析/条款/待确认/见证入库路径 | 单测：URL 批次、local HTML + local DOCX、缺凭证/非 gov.cn/缺标题拒绝、manifest 固定 sha 不符失败；CLI local_path manifest；不伪造 snapshot/hash；PDF 解析路径已实现但未做真实 PDF 样本（挂账）。 |
| **A6 有效性证据** | `sources/samr_validity.py`：官方 `sjfg` 规章库 timeValid 目录（2001=现行有效/2002=尚未生效），按规范化标题唯一匹配回归已有规章；冲突/无匹配/未知码保持待确认；`legal sync` 之外提供 `legal validity-enrich` CLI；**目录变化与来源 generation bump 同事务，提交后 `refresh_source_conclusions` 重算受影响来源双见证；周期性重跑入口 `legal_ministry_validity_refresh`（默认关闭，cron 可配）**；无状态字段的规范性文件保持待确认 | 单测覆盖冲突/未知/无匹配/非规章来源、generation 失效链（旧见证 stale→新代重算→gate 放行）、幂等重跑不 bump、周期入口关闭/开启；真实目录 287 唯一标题、现有规章样本未匹配→保持待确认（`validity-enrich-real-result.json`）。 |
| **A7 配置/调度** | CLI `--source` 动态（flk + 4 SAMR）；`legal sources`；`legal runs --source`；`legal validity-enrich`；`legal.ministry.*`（含 `validity_refresh.enabled/cron`）默认关；Docker 注册 `legal_ministry_incremental/reconcile/validity_refresh`，由 `docker/legal_scheduler.py` 仅在总开关+模式开关同时开时挂 cron；来源失败隔离/单来源 run 串行 | CLI/调度单测；`legal.ministry.enabled=false` 默认、P1 flk 默认不变；未跑生产调度。 |
| **A8 收口** | 本任务包、Task0、证据 README、plan/architecture 文档回写；门禁/测试；提交 feat 分支（不建 PR、不合并 main、不部署） | 见证据 README 最终结果。 |

## 3. 来源/协议与不变量

- 来源身份：`flk` 保持 `LegalSyncService`；SAMR 四个官方栏目为独立 source_site，独立 run/state/generation；不把四个栏目混成一个 cursor。
- 列表：官方 CMS unit API；`pageSize<=50`（实测 50 可用）；`count` 为运行期总数；`has_more = page_no*page_size < count`；空页但 has_more 或 list_seen≠total 显式失败（SourceListIncomplete），不当完成。
- 增量：仅本地缺失行入 job；详情 `PubDate` 后过滤；窗口外 skipped 不落库；旧文档刷新 `list_at`；full 重抓全部；reconcile 只补缺+刷 list，不做 sxx 状态比对。
- 有效性：无状态栏目一律待确认（L1 页面证据，不冒充 L2）；官方目录唯一匹配才写现行/即将实施（L2，保留 lawId/timeValid 证据）；不写标准链/不改 standard_validity（标准依据提供器只读）。
- 留痕：`SourceHttp` 每响应写 `legal_source_snapshot`；`legal_daily_budget` scope=all；1 QPS；429/5xx/网络有界退避；日预算耗尽→paused(daily_cap)可续。
- 广域来源终态：`task_state=scheduled`（或 paused/skipped）、`drift_mode=healthy`、`catchup_state=done`、`state_generation` 初始 0；显式接入 `refresh_source_conclusions` 双见证。部委无 sxx/status 漂移信号，暂不启用 drift 三态采样；此为与 flk 的已知差异。
- P1 已发布版本（main@4d55d4ef/schema96）与生产不受影响；本轮不合并 main、不部署。

## 4. 标准依据提供器（P2 必做）

- 新增 `pilotstd/legal/standard_basis.py`；只读 `standard_validity`/只使用 `legal_source_state(standard_basis)` 的 generation，**不改 standards/standard_validity 主表、不写标准链、不注册 ALL_ADAPTERS**。
- 单一见证 `type=standard`；`usable_until`：status=现行 时取 `next_check_at`，为空则 `9999-12-31T23:59:59+08:00`；非现行→None；有 last_checked_at 的现行行提供 L2 证据。
- 不进入 drift_mode 三态；task_state 只 `scheduled/disabled`，`set_standard_basis_enabled`/`bump_standard_basis_generation` 是仅有的 generation bump 入口（标准公告/来源配置刷新）；旧 `based_on_generation` 见证 stale。
- 使用层仍走 `evaluate_basis_gate`：status 现行 + L2 证据 + fresh witness + 适用性 + 来源启用；`tests/unit/legal/test_standard_basis_v64.py` 覆盖。
- **标准公告刷新接线（2026-12-23 收口补口）**：`pilotstd/announcement/_persist.py::persist_batch` 在公告三写同一 `BEGIN IMMEDIATE` 事务内调用 `bump_standard_basis_generation_on_conn`，公告/缓存写失败回滚时 generation 一并不前进；单测 `test_standard_announcement_bump_v64.py` 覆盖成功 bump + 旧见证 stale + 失败回滚。
- **P2-B 范围（2026-12-23 补口）**：`standard_basis.py` 区分 `GB` 强制、`GB/T`/`GB/Z` 推荐；推荐性必须带 `adoption_basis`（法规/强标引用、企业声明采用、合同约定、企业文件引用之一）+ `adoption_evidence`；非 GB 编号须 `scope_override` + `scope_evidence`，否则 `scope_unverifiable`；无法确认不引用。口径见 `docs/plans/2026-12-23-legal-p2b-standard-scope.md`。

## 5. 验证与交付

- 单测：`test_samr_p2_v64.py`（7）、`test_samr_validity_v64.py`（3）、`test_standard_basis_v64.py`（4）、`test_standard_announcement_bump_v64.py`（1）、CLI 追加 4；P1/公告回归见证据 README。
- 真实小样本证据：`live-samr-result.json`、`validity-enrich-real-result.json`、Task0。
- 门禁：`bash scripts/check_all.sh --fast --guards --local` / `--ci` 严格模式；G-064 专项 0。
- 提交：feat 分支仅 add 明确路径；不提交历史 untracked 输入 plan；不 push main/不创建 PR/不部署。
