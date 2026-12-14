# 0.274.21 任务包分析（2026-12-14）

> 基线：`origin/main = 7f3cd155`（`VERSION=0.274.20`）；生产 `/api/health` 实测
> `version=08fc9c7b`、`schema_version=91`（即 0.274.19，未被 0.274.20 覆盖）。
> 本包一版一个版本号：**0.274.21**；部署由用户执行，数据动作走 op。

## 1. 归属（模块/目录/端点）

| 项 | 归属 |
|---|---|
| P2-24 备份恢复入口 | `pilotstd/manager/backup_paths.py`、新恢复模块、`docker/api/backup.py`（或维护 op） |
| P2-24 演练 sample_invalid | `pilotstd/manager/backup_drill.py` + `tests/test_backup_drill.py` |
| P1-11 逐行审计 | `pilotstd/core/file_index.py::validate_paths`（`audit_logs` action `FILE_INDEX_INVALIDATE`） |
| P2-25 retention | `pilotstd/core/retention.py`、`pilotstd/core/retire.py`、`docker/scheduler.py`、`pilotstd/core/config/defaults.py` |
| P2-32 docs 守卫 | `scripts/check_docs_drift.py`（G-052） + `tests/test_check_docs_drift.py` |
| P2-17 库根归位 | `pilotstd/core/path_rules.py`、新/扩展归位 op、`pilotstd/monitor/root_relocation.py` 路线 |
| P2-08 TaskView | `web/src/views/TaskView.vue` 及拆出组件/组合函数、覆盖率门禁评估 |
| P2-03 死代码 | 只读复核 + 按证据删除（本批预计 0 删或极小） |
| P2-12 token 证据 | `docs/governance/ISSUE_LEDGER.md` + 审计/API 只读复核 |
| 数据动作 | `/api/maintenance/ops/*`（root_relocation）、`scripts/ops/backfill_attachment_url.py`、备份演练端点、retire |

## 2. 类别聚合（同类问题一起看）

- 库根 900 条：索引已核实 **file_index 27 + doc_index 873 = 900**，不是单一索引。
  - file_index 27 = 26 个 `45000CV-*.pdf` + 1 个结构施工图说明 `.doc`
  - doc_index 873 = 813 表格 + 12 `.dwg` + 14 个 `45000CV` 配套（含 12 dwg）+ 3 图集 +
    11 征求意见稿 + 24 法规 + 3 目录 + 3 吊车 + 1 对照表 + 1 空文件（按文件名族统计）
  - 目标映射：工程资料 813；工程资料/图纸 41（27 file_index + 14 doc_index）；标准图集 3；
    征求意见稿 11；吊车性能 3；参考资料 28；0 字节 1 → retire。
- 迁移类同类：`validate_paths` 与 `cleanup_missing_registrations` 都可能删登记；本轮只改前者。
- 文件清理同类：`_quarantine`、公告附件、备份裁剪都须走 `retire_path` + 审计先行。
- 备份面同类：演练与恢复共用 `backup_paths`、`_restore_backup`、完整性校验。
- 覆盖率同类：后端有全局阈值/G-034，前端有 G-054 单文件棘轮；diff coverage 目前无工具/无数据，
  “转阻断”需要先确认口径，不能靠新增阈值拍脑袋。

## 3. 改动面与冲突点

- 预计新增：备份恢复模块/端点或 op、retention 扩展、库根分目录归位 op（可能新建模块守 G-010）、
  若干测试。
- 预计修改：`backup_drill.py`、`file_index.py`、`retention.py`、`docker/scheduler.py`、`path_rules.py`、
  `scripts/check_docs_drift.py`、`TaskView.vue`、`VERSION`、`CHANGELOG.md`、台账/架构文档。
- **不改 schema**（行级 retention 采用“导出隔离 JSON + 审计 + 删除”，不建新表）。
- 冲突点：`feat/rootclass-legal-dirs`（7ad9d7de）的 `path_rules` 改动需并入本分支（cherry-pick/merge），
  该分支只加了合法目录；库根归位新增映射与 op 在并入后实现。
- `docs/ops/2026-12-14-root-classification.md` 的清单与本包映射一致（含 26 PDF → 图纸的改判）。

## 4. 并行/串行与关键路径

- 关键路径：代码实现 → 测试/门禁 → 发版（0.274.21）→ **用户部署** → 数据动作（9~12）→ 终验。
- 可并行：P2-32、P1-11、P2-08、P2-03、P2-12 互不依赖；P2-24/P2-25/P2-17 各自模块独立。
- 不可并行：版本号/CHANGELOG/台账回写放在所有代码之后；数据动作必须等部署与 health 版本正确。
- 目标目录创建、root_relocation apply、attachment_url apply、备份演练、空文件 retire 都属生产写，
  走维护 op/管理员端点，并在用户部署后按窗口执行。

## 5. 验收（含真实路径）

- 每项：先失败测试 → 再修 → 再跑；贴命令与输出。
- 备份恢复：副本库/临时库预检 → 备份 → 恢复 → integrity_check → 审计；失败注入（恢复后校验失败）
  验证回滚旧库；真实入口走 HTTP 路由；演练用真实配置跑 `ok=true`。
- P1-11：临时库造失效行，断言删前 `FILE_INDEX_INVALIDATE` 审计、审计失败不删、正常行保留、
  mass-delete 保护仍生效。
- retention：dry-run 只读；apply 审计先行；审计失败整组跳过；隔离区/指标/批次/附件各造数据验证；
  附件容量阈值用可注入的 size/free 函数或临时目录。
- P2-17：副本库/临时库跑通“建目录 → dry-run 900 条 → apply → 库根 0 / 缺件 0 / 孤儿 0 / drift 0”，
  并验证 file_index 与 doc_index 各自更新；rollback 可用。
- 覆盖率：TaskView 有效行 ≤400；G-010 警告清零；覆盖率门禁评估有结论与证据。

## 6. 门禁预检

- Python：`pytest`（相关与全量）、ruff、mypy、G-010、G-047、G-005、G-012、G-050。
- scripts 变更：`gates.md` / `README.md` 三级联动、G-031/G-032、check_all --ci 口径。
- web：type-check / lint / test / build、G-054、G-010。
- docs：G-052、G-056、G-048、G-037、dead API。
- 提交/发版：pre-commit 全过、main run success、Release 页资产、镜像已推（三者齐才报已发布）。

## 7. 发版口径

- 一批一版：0.274.21；`VERSION`、`pilotstd/__init__.py`、`CHANGELOG.md` 三处一致。
- 本批覆盖 P2-24、P1-11、P2-25、P2-32、P2-17、P2-08、P2-03、P2-12 + 数据动作。
- 预计 1 个版本；若门禁/CI 自身问题需单独修复，按“只有改发版流程本身才单独走”处理，否则并入本版。
- **已发布**只在 main run success + Release 含资产 + 镜像已推三者齐后写；部署由用户执行。
- 数据动作（建目录/root_relocation/attachment_url/备份演练/空文件 retire）不另发版，部署后走 op。

## 8. 已取证事实（只读，2026-12-14）

- `standards`：空 `code` 714 行、空 `name` 14 行；演练抽样把 `code`/`name` 为空当失败 →
  `sample_invalid` 是**演练校验逻辑过严**，不是备份损坏（`standards.code/name` 是合法可空数据态）。
- 生产 `notification_log` 无 `security_token_refreshed`/`security_password_changed` 行
  （通知当时可能未启用），但 `audit_logs` 有 12-13 轮换证据：
  `id=15445 STATIC_TOKEN_REFRESH (db_synced=true)`、`id=15443 PASSWORD_CHANGE (sessions_revoked=10)`；
  旧 token 401、新 token 已认证（admin 端点 403=角色拒绝）、新密码登录 200、旧密码 401。
- `standard_validity` 1193 行；前导空格/WORD 畸形键 = 0。
- `announcement_record` 236199 行，`source_type` 仅 `网页解析`。
- `query_metrics` 911 行；`batch_state` 268 行；`announcements` 952 行，`attachment_url` 已填 0。
- 库根 900 条索引拆分见 §2；`Y:\standards\工程资料` 与 `工程资料/图纸` 当前不存在。
