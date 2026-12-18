# 六维盘点：升级回滚（第四维一页，2026-12-18）

> 基线：`main` `0a49d227`（v0.275.8）。生产已由用户部署并核实：`version=0a49d227`、
> `schema=92`、`drift=0`。依据：`docs/plans/2026-12-15-next-audit-plan.md` §5；
> 只读生产副本 + 临时目录，未写生产、未重启服务。下一维按计划为 Win 真机。

## 1. 结论摘要

| 项 | 结论 |
|---|---|
| 本轮新增阻断 | 0 |
| 本轮新增需修 | **1（UR-01，高优先级）** |
| v91 → v92 升级路径 | 通过；迁移/备份/幂等/数据不变量均有证据 |
| 手动回滚 | pre_upgrade 备份文件替换 + 旧代码 v0.275.5 打开成功；但需停写、不是 restore API |
| restore 入口跨 schema 回滚 | **被 preflight 拒绝（`schema_version_mismatch`）**，见 UR-01 |
| 版本/标签/镜像 | tag、Release 资产、镜像 digest 与生产版本一致（见 §4） |

## 2. v91 → v92 升级路径

源：`C:\Temp\prod_copy_20261215.bak`（只读副本），升级到 v0.275.8 代码。

| 项 | 升级前 | 升级后 |
|---|---|---|
| `_schema_version` | 91 | 92 |
| `announcement_record` | 236,199 | 236,199 |
| `file_index` | 1,127 | 1,127 |
| `doc_index` | 1,392 | 1,392 |
| `announcements` | 952 | 952 |
| `standard_info_cache` | 1,182 | 1,182 |
| `task_queue` | 138 | 138 |
| `pipeline_runs` | 112 | 112 |
| table count（含 FTS 影子表） | 56 | 62 |
| `announcement_search_fts*` 对象数 | 0 | 9 |

- 迁移耗时 **22.505s**；升级前自动备份 `backups/pre_migration_v91_to_v92.bak`
  存在（277,291,008 字节，schema 91，`announcement_record=236,199`）。
- 迁移后 FTS 行数 **236,199**；`search_announcements("GB/T 32320-2015")` 返回 7 条；
  `Database` 第二次打开 **0.033s**，无新增迁移/备份，幂等。
- 旧配置缺 `query.aggregate.local_timeout` 时由默认值兜底为 **2.0**，无需配置迁移。
- 复现证据：`evidence/2026-12-18-upgrade-rollback/upgrade-v91-to-v92.json`、`config-compat.json`。

## 3. 回滚路径与 UR-01

### 3.1 restore 入口：跨 schema 被拒

- 升级后用 `backup_restore.preflight(db, "pre_migration_v91_to_v92.bak")`：
  `ok=false`，`reason=schema_version_mismatch`，检查详情 `backup=91 current=92`；
  余下路径/完整性/关键表检查均通过。
- 直接调用 `backup_restore.restore_backup(...)`：抛 `RestoreError`，
  `code=preflight_failed`，`detail=schema_version_mismatch`。
- 该限制是现有设计（`tests/test_backup_restore_p224.py::test_preflight_rejects_schema_version_mismatch`
  明确锁定），不是本轮回归；但 `docs/ops/release-rollback.md` 写的是“回滚靠发布前备份恢复”，
  未说明 restore 入口只接受**同 schema** 备份。于是“用 pre_migration 备份直接走 restore API 回滚”
  在 v92 上不可执行。

### 3.2 可工作的替代路径

- **手动文件回滚**：停写后把 `pre_migration_v91_to_v92.bak` 覆盖回数据库文件，再用
  **v0.275.5 代码**打开：schema 回到 **91**，关键行数不变，打开耗时 0.047s。
  这绕过了 restore API，但必须同时切回旧代码；升级后到备份之间的写入会丢失（runbook 已说明）。
- **代码回滚（保留 schema 92）**：用 v0.275.5 代码打开升级后的 schema 92 库成功
  （0.225s，报告 `db_schema=92`，关键行数不变）。但这只回退镜像/代码，不回退 v92 表；
  且 v0.275.5 不使用 FTS，PF-01 性能修复会丢失。不能当作数据级回滚。
- 证据：`old-code-on-v92.json`、`old-code-after-manual-restore.json`、
  `upgrade-v91-to-v92.json`。

### UR-01（新增，需修，高优先级）

跨 schema 回滚的 **restore 入口不可用**，而 runbook/验收口径要求升级前备份恢复。
建议二选一并在发布流程中固化：

1. 在 `release-rollback.md` 明确“schema 升级后的回滚只能停写后手动替换 DB + 旧镜像”，
   删除/纠正确认会误导为可直接走 restore 入口的表述；或
2. 给 restore 增加受控的「版本回退」流程（明确需要先切旧代码、目标 schema、数据丢失窗口、
   审计与恢复后校验），不能只放开 preflight 的同 schema 检查。

## 4. 版本 / 标签 / 镜像一致性

- `v0.275.5` tag 指向 `27420645`；`v0.275.8` tag 指向 `0a49d227`（与生产 `version` 一致）。
- GitHub Release `v0.275.8` 已发布，资产 `PilotStd-v0.275.8-win64.zip`，217,249,631 字节。
- 镜像 `ghcr.io/leanmore/pilotstd:v0.275.8` 的 digest：
  `sha256:853eb8551b5d7ed16eebce5291d8143494666f0ffe4178cdcd1cb1e6e1d22015`。
- 证据：`evidence/2026-12-18-upgrade-rollback/version-consistency.json`。

## 5. 回归与覆盖边界

- 本地相关回归 **170 passed**：迁移全链/空库/最新 schema、G-012/G-062 静态 schema 门禁、
  备份恢复预检/roundtrip/失败回滚/令牌审计、备份下载鉴权与路径。
- 已测：v91 生产副本升级；迁移前备份生成；二次打开幂等；FTS 回填与查询；
  旧配置缺新键默认值；restore 入口拒绝跨 schema；手动文件回滚 + 旧代码打开；
  代码回滚打开 schema 92；tag/Release/镜像/生产版本核对。
- 未测：真实生产容器内 HTTP restore 路由；跨多个 schema 的更老备份矩阵；
  生产配置内容（未读取）；Windows exe 原位替换升级（计划在 Win 真机维覆盖）；
  同 schema 完整 restore roundtrip 本轮以现有回归测试覆盖、未在生产副本重跑。
- 本页未写生产、未重启服务；副本/临时目录由本页脚本创建。

## 6. 复现

临时脚本：`C:\Temp\upgrade_audit.py`（v91→v92 升级、备份、幂等、restore 入口）、
`C:\Temp\old_code_open.py`（v0.275.5 代码打开旧/新 schema）、
`C:\Temp\pilotstd_upgrade_audit\`（临时副本与原始 JSON）。
原始证据：`docs/audits/evidence/2026-12-18-upgrade-rollback/`。
