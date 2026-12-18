# 发布回滚 Runbook（2026-12-09）

> 适用范围：Web 镜像发布、Win 安装包/便携版自更新、DB schema 迁移后的回滚。
> 原则：**没有自动回滚**；回滚由人按本卡执行，先取证、再备份、后操作。
> 关联：[08 边界](../onboarding/08-known-boundaries.md)「发布链」、`docs/governance/ISSUE_LEDGER.md` HM 系列。

## 一、发布前（必须）

1. `/api/health` 记录 `version` / `schema_version`（唯一版本真相，见 AGENTS L0-11）。
2. 备份数据库与配置：
   - DB：`data/pilotstd.db`（停写或使用 `Database.backup()`）；
   - 配置：`config/config.json` + `.fernet_key`（缺 key 会导致旧凭证不可解）。
3. 记录目标镜像 digest / 安装包版本 / git tag（`git describe --tags`）。
4. 确认迁移是**只向前**：新 schema 不能降级；回滚程序不等于回滚数据。

## 二、Web 镜像回滚

1. 确认上一版镜像 tag/digest 仍在 registry（`docker image inspect`）。
2. 修改 compose 的 image 到上一版 digest（不要用 `latest`）。
3. `docker compose up -d --force-recreate`。
4. 验证：
   - `/api/health` 返回 200/207，`schema_version` 与回滚前一致或更高；
   - 登录、查询、下载、归档各一次只读/小样本；
   - 审计中有 `RELEASE_UPDATE`（result=applied/failed）可对照。
5. **若 schema 已升级**：旧镜像可能不识别新列/新表。优先“前滚修复”；必须降级时，
   用发布前备份恢复 DB（会丢失发布后写入），并记录恢复点。

## 三、Win 自更新回滚

1. 自更新替换前保留上一版 `PilotStd.exe`（同目录 `.old` 或安装包缓存）。
2. 更新失败时审计 `UPDATE_FAILED`（desktop://update）含 version/filename/error；
   按错误分三类处置：
   - 下载/校验失败：重新下载，不改程序；
   - 目录不可写：换可写目录或便携版路径；
   - 替换启动失败：用上一版 exe 覆盖，保留 `%TEMP%` 更新脚本与日志。
3. 回滚后确认 `--selfcheck` 通过（打包产物自检）。

## 四、DB schema 回滚边界

- 迁移注册表只向前（`CURRENT_SCHEMA_VERSION` 单调递增），**没有 downgrade 脚本**；
- `_schema_version` 有 checksum，禁止手改版本号“假装回滚”；
- **同 schema** 的备份恢复走 restore 入口（`/api/backup/restore/dry-run → apply`）；恢复后必须重跑
  `/api/health` 与迁移 checksum 自检；
- **跨 schema 回滚**（例如用 v91 `pre_migration_*` 备份回到 v92 之前）：restore 入口会以
  `schema_version_mismatch` 拒绝，**不要绕过或放开该校验**；必须先停写，覆盖
  `data/pilotstd.db` 为 pre_migration 备份，再启动旧镜像；恢复后核对 `/api/health`、schema
  与关键行数，升级后到备份间的写入会丢失；
- 2026-12-18 在 v91→v92 生产副本验证：跨 schema 手动回滚（停写 + 覆盖备份 + v0.275.5 旧镜像）
  成功，0.047s，关键行数不变；证据见 `docs/audits/2026-12-18-upgrade-rollback.md`；
- 数据修复类迁移（回填/去重/删列）若已执行，恢复备份即回退数据，需评估丢失窗口。

## 五、失败判据（何时停）

- `/api/health` 500 或 `schema_version` 与期望不符；
- 登录/查询/下载主链任一步失败且无法在 30 分钟内定位；
- 回滚后仍无法登录或审计不可写（`get_audit_failure_count()` 持续增长）。
  此时停止继续发布，保留现场（日志/DB 备份/镜像 digest），升级人工处置。
