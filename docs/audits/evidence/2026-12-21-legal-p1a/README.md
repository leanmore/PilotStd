# 法规合规 P1-A 验收证据（2026-12-21）

- 基线：`origin/main@04105a65`（schema 94）；本批在隔离 worktree 分支上以当时下一可用版本 95 实现；合入前须按最新 main 重新核对版本号。
- 环境：Windows、`D:\PilotStd\.venv\Scripts\python.exe`、临时目录 `%TEMP%`、非生产库；不 push。

## 1. 真实 HTTP 小样本（`live-smoke-result.json`）

- 路径：真实 flk 标题检索 → 详情 → `/law-search/download/pc?format=docx` → 签名链接 → 官方 DOCX → python-docx 解析 → 临时库 `legal_*` 入库。
- 请求：1 QPS，`daily_cap=20`，共 4 次 HTTP（列表、详情、取链接、下载文件），耗时约 4.72 秒；请求全部 `200` 且每题写入 `legal_source_snapshot`（64 位 SHA-256）。
- 目标：《中华人民共和国安全生产法》（bbbs `ff8081817a66b816017a7956b7db0ad4`）。
- 结果：`ok`；`legal_document` 1 行（`content_status=parsed`、`validity_status=现行`、raw status `3`）；`legal_validity` 1 行；`legal_version` 2 条（当前版 1、旧版 1）；`legal_clause` **119 条**（首条“第一条”、末条“第一百一十九条”）。
- 证据字段：`raw_file_sha256=3c83acf841ebaacae3ea4fdcd798c24a8dfe2454c8f45f4d5ad05662fd557035`；`content_hash=87351e9eee04bf58871f23787c31e3414387bab2da60f1bbcf29a42fdde5de06`。
- 说明：该样本详情 `content=null`，仍成功下载并解析 DOCX，验证“`content=null` 不作失败判据”。

## 2. 副本库 apply + rollback（`migration-accept-result.json`）

- 用基线 v94 代码在 `%TEMP%` 创建真实副本库 `base_v94.db`，复制为 `apply.db`，用本分支 `Database` 打开触发迁移（自动备份 `pre_migration_v94_to_v95.bak`）。
- apply：schema 94 → 95；新增 5 张 `legal_*` 表及列/索引，见 JSON。旧表行数与 schema 对象全部不变（排除仅追加记录的 `_schema_version`；行数合计 28，见 JSON）。
- rollback：用迁移前备份恢复到独立 `rollback.db` → schema 回到 94，无任何 `legal_*` 表；旧表行数与 schema 对象与基线完全相等。

## 3. 离线测试与目标门禁

- 测试：`python -m pytest tests/unit/legal -q` → 30 passed；迁移相关 `tests/test_migrations_latest_schema.py tests/test_migrations_full.py` → 127 passed；`tests/test_gate_ast_refactors.py tests/test_arch_layers_gate.py` + 法规模块/迁移回归合计 182 passed（其中两处旧硬编码 schema 计数断言已改为从 `real_schema` 动态推导）；先红后绿：建模块前法规模块 29 failed。
- 门禁（本批范围）：ruff check/format、G-010、G-012 SQL/注释密度、G-047（新代码 0 新增硬编码）、G-050、G-057、G-064（设 `INTENT_TS_PATH` 指向已安装的 TypeScript 编译器后 exit 0）、G-048（194）、G-031/G-052（文档漂移 0）等通过。
- 环境基线修复：本批开始前干净 worktree 上 `vue-tsc` 失败，原因是共享 node_modules 中 pnpm junction 指向已删 worktree、TypeScript 不可用；在隔离 worktree 内执行 `pnpm install --frozen-lockfile --prefer-offline` 重装依赖后 `npx vue-tsc -p tsconfig.app.json --noEmit` exit 0。随后 `bash scripts/check_all.sh --fast --guards --local` **exit 0（所有检查通过）**。未改前端源码，未绕过门禁。
