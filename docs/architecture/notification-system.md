# 通知系统设计（索引）

> 本文是索引页。通知系统设计的 9 份原文已归档；本页不重复设计内容，只做导航。
> 后续若需合并为一篇完整设计文档，另立任务（见文末）。

## 一、决策结论（唯一权威）

- 决策记录：`docs/DECISIONS.md`（D-01～D-18，通知架构相关）
- 实现摘要：`docs/reference/implementation-digest.md`
- 通知事件字典：`docs/notification_event_dictionary.md`
- 通知覆盖度基线：`docs/governance/notification_coverage.md`

## 二、设计原文（已归档）

归档目录：`docs/.local/archive/2026-11-08/docs/plans/`（保持原相对路径，便于按原文件名检索）

| 系列 | 文件（归档相对路径） | 原始主题 |
|---|---|---|
| redesign | `notification-redesign/00-README.md` | 索引 + 结论速览 + 裁决 |
| redesign | `notification-redesign/02-目标架构.md` | 三层分离、消息模型 +12 字段、Task 模型、渠道能力矩阵 |
| redesign | `notification-redesign/03-实施路径.md` | 六阶段、NOTIFY_REDESIGN_STAGE 一键回滚 |
| system-design | `notification-system-design/00-framework.md` | 36 个用户时刻、11 项待裁决 |
| system-design | `notification-system-design/02-framework-update.md` | 裁决录入、分档策略、阶段 3 重定义 |
| system-design | `notification-system-design/06-spec-and-phasing.md` | SSOT 16 字段、通道 11→2、三步收敛 |
| system-design | `notification-system-design/07-impl-design-A.md` | channel_spec / FieldSpec 字段清单、G-045 校验 |
| system-design | `notification-system-design/08-统筹日程.md` | 依赖图、关键路径、逐项待办 |
| 独立稿 | `notification-refactor-design.md` | i18n / 模板 / 文案 / 覆盖度 / 聚合 五痛点 |

> 采用“保持原相对路径”而非扁平化：`docs/governance/gates.md` 等既有文档按原文件名引用 `notification-refactor-design.md`，扁平化会让 G-032 交叉引用检查产生新增 warning。

## 三、后续合并计划（未执行）

- 当前状态：只归档，未合并
- 触发条件：有维护窗口时，另立任务以 `notification-redesign/02-目标架构.md` 为底稿合并为本文
- 合并时需处理的差异：三套系列的口径冲突（以 `docs/DECISIONS.md` 与 `docs/records/2026-10-24-notification-phase2-decisions.md` 为裁决依据）

## 四、边界说明

- 本页不承载设计细节；任何设计细节以归档原文为准
- 本页不承诺合并时间；合并前，9 份原文是唯一设计依据

## 五、子契约（未归档活文档）

- [通知自定义菜单](../design/notification-custom-menu.md)
- [通知字段契约](../reference/notification-field-contract.md)
- [通知阶段契约](../reference/notification-stages-contract.md)
- [OpenAPI 前后端契约](../testing/openapi-frontend-contract.md)

## 六、通知语言与日期（GOV-09，2027-01-02）

- **构建器日期（C1–C6）**：`_builders_validity`（changed_at）、`_format_utils` 聚合（去掉 `[:16]` 截断/T→space）、`_builders_defense`（checked_at）、`_builders_system`（trust_ip update_time）、`_builders_system_security`（rotated_at）、`_builders_batch`（预计下载日期）统一用 `pilotstd.i18n.datetime_format`；仅可解析 ISO 按当前语言本地化，失败/任意字符串原文回退（如 `"t"`、`"大约2026年1月"`）。
- **构建语言**：`NotificationManager.set_build_language(lang)` 显式设置构建语言——`_build_message` 与聚合器摘要/事件格式化器都在该语言作用域内执行；Win 在 `_apply_language`（启动/设置关闭后）与 `_wire_tray_event_sink`（接本地托盘）把 `appearance.language` 交给管理器。worker 线程/`threading.Timer` 线程默认 zh_CN，不再依赖 ContextVar 继承；`None` 时沿用调用线程上下文（服务端默认语义不变）。
- **历史正文边界**：`notification_log.title/body` 是**创建时语言快照，不随语言切换重绘**。GOV-09 决定不做结构化存储改造（历史行未保存结构化字段/ISO，回填会误配）；新通知按当前构建语言生成。未来若需历史重放，另立 schema/迁移任务。
- **测试**：`tests/unit/core/notification/test_notification_i18n_dates.py`（三语日期、回退、worker/聚合线程构建语言）、`tests/gui/test_win_notification_language.py`（Win 同步、worker 线程 en、历史 body 快照）。
