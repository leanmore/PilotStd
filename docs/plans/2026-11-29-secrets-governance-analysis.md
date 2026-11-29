# 任务包分析：密钥治理（推荐 #8，2026-11-29）

> 依据 AGENTS.md §0.0：先分析后执行。任务来源：`2026-11-29-remaining-work-analysis.md` A6 的推荐 #8。
> 本文件记录执行前的归属/聚合/改动面/并行判定/验收/门禁预检；执行结果见 `27-implementation-log.md`。

## 1. 问题归属

| 子项 | 归属模块/目录 | 关键文件/端点 |
|---|---|---|
| 来源优先级（env > 加密库 > 旧明文） | core/config + notification | `pilotstd/core/config/{secrets,manager,crypto,migrate}.py`、`notification/_credentials.py`、`_channel_registry.py` |
| 掩码回显（settings/notice 配置） | docker/api | `docker/api/settings.py`、`docker/api/notification_config.py`、`notification/channel_spec_data.py` |
| 写入端点 admin + 审计（G-051） | docker/api | `PUT /api/settings`、`PUT /api/notification/config` |
| 一次性迁移/回滚 | core/config | `migrate_plaintext_secrets()`、`ConfigManager._load()` |
| 测试 | tests | 新增 `test_secrets_governance.py`；扩 `test_log_redaction.py`；更新掩码基线 |
| 文档/版本 | docs + 版本文件 | `08`、`core.md`、`docs/configuration/README.md`、`27`、capabilities、`0.231.0` |

## 2. 类别聚合

- **来源类**：OCR/查询/渠道密钥的环境变量命名与覆盖层 —— 由一个注册表派生，禁止各处硬编码。
- **加密类**：敏感键判定盲区（`corpsecret/token/encoding_aes_key/secret/app_key`）→ 统一到 SSOT。
- **回显类**：所有读接口只回 `***`/host 掩码；webhook_url 含 access_token 属密钥。
- **写入类**：掩码/留空=不修改；明文=加密；审计只记键名。
- **迁移类**：启动自愈 + 幂等 + 备份也加密 + 失败回滚。
- **同类潜在项**：`wechat_ip.cookiecloud_*`、静态 API 令牌（管理页需明文，例外并登记边界）。

## 3. 改动面与依赖（冲突点）

- 共享写入点：`config/manager.py`（所有配置读写的咽喉）、`notification/_credentials.py`（渠道凭据）、
  `docker/api/settings.py`（G-010 警告档 416 行，**不允许净增长**）。
- 门禁耦合：G-010（settings.py 行数）、G-013（本任务为 feat，无 fix 测试要求但新增测试）、
  G-031（`pilotstd/core/` → `core.md`）、G-047（新增中文日志需 i18n/英文）、G-051（写端点权限矩阵）、
  G-052（文档漂移：新增 schema 键/环境变量需与文档一致）、G-018（前端敏感字段）。
- 迁移与 `ConfigManager.save()` 的写盘语义强耦合：迁移必须在 save 前把明文原文件移走，避免 `.bak`
  又复制出一份明文。

## 4. 并行/串行判定

- 串行：`secrets.py` → crypto/manager/credentials → API 层 → 测试/文档（依赖方向单向）。
- 可与其它 lane 并行：不触碰 `web/src/views/AggregateSearchView.vue`、`pilotstd/download/`、`.github/`。
- 本 lane 独立 worktree（`C:\Temp\wt-secrets`，分支 `feat/secrets-governance`）。

## 5. 验收方式

| 子项 | 证据 |
|---|---|
| env 优先级 | `test_env_overrides_encrypted_config_and_not_persisted` / `test_channel_env_overrides_precede_encrypted_db`（env>DB/文件；env 不落盘/不落库） |
| 迁移 | `test_plaintext_migration_encrypts_and_backs_up`（密文+备份加密+幂等）、`test_migration_rollback_on_write_failure`（失败回滚） |
| 掩码 | `test_settings_read_masks_ocr_and_query_secret`、`test_notification_config_read_masks_webhook_and_secrets`、`test_mask_secret_forms` |
| 日志/审计 | `test_credential_write_does_not_log_plaintext`、`test_settings_secret_write_requires_admin_and_audits`、`test_log_redaction.py`（静态扫描） |
| 权限 | 上述 HTTP 级用例：user → 403、admin → 200 + 审计键名 |
| 回归 | `pytest tests/test_*settings*.py tests/test_notification*.py` 零回归 |

## 6. 门禁与约束预检

- G-010：`docker/api/settings.py` 有效行 416（警告档基线 416）⇒ 新逻辑下沉 `secrets.py`，
  API 层只做等行数替换（实测 410，未增长）。
- G-031：改 `pilotstd/core/` ⇒ 同批更新 `docs/architecture/modules/core.md`；跑
  `check_module_doc_mappings.py` 与 `check_g_031_docs_sync.py`（`DOCS_SYNC_RANGE`）。
- G-052：新增配置键/schema/环境变量 ⇒ 更新 `docs/configuration/README.md`，跑 `check_docs_drift.py --fix`。
- G-051：写端点保持显式 admin；通知配置为**用户级**凭据接口（既有权限模型），补审计断言。
- G-047：新增日志用英文/`t()`，避免中文硬编码。
- 安全红线：测试只用 `fake-*` 假密钥；`.fernet_key` 加 `.gitignore`；不得把真实值写入快照/日志。
