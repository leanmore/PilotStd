# 任务包分析：v6.4 P1 修正（执行中快照，2026-12-22）

> 任务包：`docs/plans/2026-12-22-legal-v6.4-P1fix-P2-task-package.md`；方案：`docs/plans/2026-12-22-legal-compliance-plan-v6.4.md`。本文件是执行岗接包后的建图/范围记录，不是方案替代。

## 7 项分析

1. **归属**：`pilotstd/legal/`（freshness/reconcile/detail_queue/drift_sampler/sync/sync_jobs/repository/sync_repository/collector）、`pilotstd/core/db/_migrate_legal_freshness.py`、config defaults、tests/unit/legal；P2 归 `pilotstd/legal/sources/`（本批未开始）。
2. **类别聚合**：本次同类是全部“状态新鲜度/来源态/使用层闸门/漂移与队列”逻辑；新增文件通过共享 `freshness.py` 出口，避免每处另定阈值；P1-B 同类测试全回归。
3. **改动面/冲突点**：schema（新迁移 + 旧表追加列，不改旧迁移）；`legal_validity` 由 collector/reconcile/detail_queue 三处写，统一经 repository/明确 SQL；`legal_sync_run` 加 pause_reason；`sync.py` 膨胀 → 调度装配拆到 `sync_jobs.py` 守 G-010；CLI/调度兼容入口保持。
4. **顺序/关键路径**：阅读 v6.4 全文 → rebase main 4d55d4ef → 失败测试/迁移 → schema → freshness/gate → sync 基线/reconcile → queue/sampler → 测试/门禁 → 文档/证据 → commit。P2 依任务包在不满足 P1 全验收时不启动。单写者串行（同文件/同门禁窗口），未开并行写手。
5. **验收**：迁移副本库 apply+rollback（已完成，见 evidence JSON）；单测 57 passed、含迁移/gate 209 passed；目标门禁；诚实逐条矩阵见 `docs/audits/evidence/2026-12-22-legal-v64-p1/README.md`。真实 HTTP 小样本本批未重跑（纯逻辑/迁移改动，沿用 P1-B 证据并明确标注）。
6. **门禁预检**：G-010（sync 拆出 sync_jobs）、G-012（SQL/注释密度）、G-047（i18n-allow 内部标注）、G-050（坏时间解析告警不静默）、G-064（why 注释）、G-048（core.md count 196）、G-052（文档计数）、迁移测试。
7. **发版口径**：本批仅 feat 分支提交，不合并 main、不部署、不写生产、不开调度；P1 未全验收、P2 未开始，不能对外称发布/完成。P1-B 已发布 v0.281.0 是上一版本，本批没有发版。

## 关键路径实际结果（截至暂停）

- 已落：schema 97、v6.4 双见证折算/使用层闸门纯函数、reconcile 漂移/null-safe、detail 队列/配额、抽样滚动判定、状态 generation 同事务协议（单 UPDATE）、freshness 持久化/读取、同步基线前置与 task_state 联动、14 例新测试（含 property 矩阵）、迁移副本 apply+rollback。
- 未落（不得写已验证）：全量后追平批次与两类峰值分日编排、expected_type/喂养活性全属性矩阵、队列 worker/自动抽样采集与告警、总预算/熔断多源同降自动接线、完整 P4 使用层服务、P2 全部。

## 补齐后（2026-12-22 21:36）

- 上述未落项已补齐：full 后 fill→sxx 追平（`catchup.py`/`sync_runtime.py`）、统一 detail worker+周抽样（`detail_recheck.py`）、预算/熔断/告警/多源轮转分配（`budget.py`/`flk_client.py`/`alerts.py`/`monitor.py`）、expected_type/喂养活性 property 与 transition/lifecycle 测试、真实 gbrq 小样本（4 请求）重跑。schema 最终 **98**；法务+CLI 74 passed、含迁移/gate 226 passed；local/CI 门禁通过。
- P2 仍**未启动**（用户本轮要求只补 P1 1–6；任务包 P1 验收全过后才进 P2）。未验证边界见 evidence README §6 与 08。