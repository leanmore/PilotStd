# 任务包分析 · 归档 PDF 数据模型骨架（schema v101）

- 日期：2026-12-27
- 分支：`feat/archive-pdf-model`；worktree：`D:\PilotStd-wt\archive-pdf-model`；基线 `origin/main@7ed26b18`
- 状态：本批仅做数据模型骨架（迁移 + ULID/状态白名单 + 测试）；**不做 A/B 处理、OCR、文本索引查询、检索接入**；不碰真实库/DB/配置；不 push/不合并/不发布。

## 7 项分析

1. **归属**：`pilotstd/core/db/`（迁移）+ 新纯逻辑包 `pilotstd/archive_pdf/`（ULID、状态常量/迁移白名单、job_key）；测试 `tests/unit/archive_pdf/`；文档 `docs/architecture.md`、`docs/onboarding/18-schema-migrations.md`、`docs/architecture/modules/core.md` 等。
2. **类别聚合**：现有 schema v100，下一迁移号动态取 101；本次只新增 5 张 `archive_pdf_*` 表 + 索引，不改任何旧表/旧迁移；同类迁移参照 `_migrate_compliance_p4.py`（幂等 CREATE + 索引 + 备份回滚测试）。
3. **改动面与冲突点**：新文件为主；`_constants.py` 仅 bump 版本与注释；`migrations.py` 仅追加 import；`scripts/check_arch_layers.py::CORE_PACKAGES` 增 `archive_pdf`；不触碰现有运行时入口。main/其他 worktree 不修改。
4. **并行/串行与关键路径**：数据模型骨架先；A PoC/阈值原型另行并行（本批不启动）。本批无并行写入冲突。
5. **验收**：
   - 空库迁移到 101，5 表/索引/约束存在；
   - v100 副本库 apply → v101、旧表行数/对象不变；备份恢复回滚到 v100，新表消失、旧数据不变；
   - ULID：26 位 Crockford、时间前缀可排序、唯一、同毫秒单调；
   - `job_key` DB 唯一索引：重复插入报错；
   - 终态合法组合与非法组合被 CHECK 拒绝；状态迁移白名单函数覆盖允许/拒绝/重试条件；
   - 幂等/重跑迁移不重复建表/不破坏数据。
   - 门禁：目标测试 + `check_all.sh --fast --guards --ci`（必要时 docs 同步）。
6. **门禁预检**：G-010 行数、G-012 SQL/注释、G-013 测试联动、G-064 注释 why、docs sync/架构层；按现有迁移风格写。
7. **发版口径**：本批是未发布内部 schema 骨架；不单独发版、不合并 main；后续 A/B/检索按任务继续。schema 101 仅分支/测试库验证；**不迁移真实 DB**。

## 本批不做

- 不写 A PoC/OCR、不引入 PyMuPDF/新依赖；
- 不写文本索引/FTS/搜索入口；
- 不迁移真实配置/标准库/DB；
- 不写归档主流程接入点；
- 不做历史回填。
