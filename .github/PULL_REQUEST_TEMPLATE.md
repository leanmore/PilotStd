## 变更说明

<!-- 请简要描述本次变更的内容 -->

## 三位一体治理体系执行确认

### 文档支柱

- [ ] **已阅读相关文档**：请列出本次任务阅读的文档名称
- [ ] **已同步更新文档**：请贴出更新的文档及变更行，或填写 `N/A`

### 测试支柱

- [ ] **测试已通过**
- [ ] **新增/修改代码已有对应测试**
- [ ] **先补测试再提 PR**：新增/改动逻辑先写失败测试（diff coverage 门禁当前**只报告不阻断**，数据积累后再定阈值；测试先行是目标实践，门禁只是兜底）

### 门禁支柱

- [ ] **本地检查已通过**（`scripts/check_all.sh` 零警告）
- [ ] **严格模式已复刻**：若改过 `.github/workflows/`、`pilotstd/ui/`、`scripts/`、`docs/architecture/modules/`（本地 `--local` 会打印"严格模式提醒" WARN），已跑 `bash scripts/check_all.sh --ci`，不把"本地绿、CI 红"带进 PR
- [ ] **文档与代码已在同一个 commit 中提交**
- [ ] **新增/改动的兜底分支写了 why（不是 what）**：守卫/降级/异常回退/配置特例/非显然阈值说清“何时走到、正常路径为何不走、后果或代价”；已自明项用 `# 无需注释: <理由>` 或在评审中说明（G-064 全仓阻断）
- [ ] **新增/修改可见文案已先写三语 key 再写模板**（Web `web/src/locales/*.json`、Win `pilotstd/i18n/*.json` 的 `zh-CN` / `zh-TW` / `en` 对齐，无遗漏；Schema 字段的 `settings.<key>`/`_help`/`_placeholder`/`_options.<value>` 与字段定义同提交，未直接渲染后端中文元数据）→ 规范见 [coding-standards.md](docs/reference/coding-standards.md)「UI 文案与 i18n」，排查见 [i18n-troubleshooting-sop.md](docs/reference/i18n-troubleshooting-sop.md)
- [ ] **新增/调整页面、卡片、对话框或路由**：已先填写 [feature-intake.md](docs/templates/feature-intake.md)（现有入口/复用或合并/影响面/验收），并同步 [ui-surface-map.md](docs/reference/ui-surface-map.md)；无则写 N/A

## 🛡️ 质量门禁自查（i18n / 安全 / 状态恢复）

- [ ] **i18n 安全**：所有 `*Key` 字段均已通过 `t()` / `$t()` 包装，ESLint `no-raw-i18n-key` 无告警
- [ ] **状态恢复安全**：Store 中 `role` / `permission` / `token` 等敏感字段未出现在 Pinia 持久化 `paths` 白名单中
- [ ] **登出原子性**：若涉及登出逻辑修改，已同步更新 `clearUser()` + `_initialized` 标记 + 后端注销 API
- [ ] **Fallback 一致性**：若修改了 i18n 文件或 Fallback 数组，两者值已保持同步
- [ ] **E2E 覆盖**：若本次修复涉及权限/i18n/状态恢复，已补充或更新对应 Playwright 用例

## 🔍 P3 人工审查前置自查（Claude Code 必填）

> ⚠️ 以下勾选框由 Claude Code 在提交前逐项验证。未勾选或 **"说明"字段留空** 将导致人工审查直接退回。

### G-035 测试联动
- [ ] **G-035 测试补测专项**：本次新增/修改的测试用例中，所有断言值（期望输出、边界阈值、异常消息）均已与当前生产代码逻辑核对一致，无过期硬编码
  - 说明字段：[列出本 PR 涉及的模块名 + 核对的生产代码文件路径]

### G-036 文档联动（10 条触发规则）
- [ ] 已逐条检查以下触发规则，对应文档已更新或标注合法 N/A：
  - [ ] API 行为变更 → `docs/architecture.md`
  - [ ] DB/查询逻辑变更 → `docs/architecture.md`
  - [ ] 工具链配置变更 → `docs/development.md` 或 `docs/ci-lessons.md`
  - [ ] E2E 测试变更 → `docs/testing/e2e-test-manifest.md`
  - [ ] Handler/Engine 范式变更 → `docs/guides/*.md`
  - [ ] 架构决策新增/修改 → `docs/adr/*.md`
  - [ ] 门禁规则变更 → `docs/governance/gates.md`
  - [ ] 代码规范/适配器开发变更 → `docs/reference/*.md`
  - [ ] 配置项变更 → `docs/configuration/*.md`
  - [ ] Spec/Plan 变更 → `docs/superpowers/specs/*.md`
- [ ] 或：本次变更未触发任何文档联动规则
  **说明：** ___

### G-037 触发条件对齐
- [ ] `AGENTS.md` 与 `docs/index.md` 的文档索引已双向比对一致
- [ ] 或：本次变更不涉及文档索引或触发条件调整
  **说明：** ___

### G-038 历史遗留错误清零
- [ ] `ruff check . && mypy .` 全量通过，无任何 lint/类型错误
- [ ] 未使用 `# noqa` 或 `# type: ignore` 静默告警
- [ ] 或：仅修改已有 noqa/type-ignore 注释且附带清理计划
  **说明：** ___

## 发版口径

- 损失判据：<现象/影响面/首次出现/证据；无则写“无”>
- 可合并项：<台账编号；无写“无”>
- 预计版本数：<几版，每版装什么>
- 单独发的理由：<写不出就填“否，攒批”>
