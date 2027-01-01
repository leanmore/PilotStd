# 治理运行观察记录 · 第九轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：GOV-09 Win 通知构建语言/日期/历史正文边界（本 PR）。**生产部署与历史时钟修复仍待窗口**（DEP-01/DEP-02）。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；GOV-09 批次 |
| 覆盖 PR/任务 | 本 PR（GOV-09，拆自 GOV-03 审计 C1–C6/A6） |
| 记录人 | 本轮执行/复核 |
| 适用范围 | 通知构建器日期、Win 构建语言传播（worker/聚合器）、通知日志历史 body 边界；不含生产部署/历史时钟修复（DEP-01/02）、不含 Web 失败面板显示 |

## 1. 运行了什么

- **事前**：读审计 A6/C1–C6、`_builders_*.py`、`_format_utils.py`、`manager.py`、`aggregate_buffer.py`、`_dispatcher.py` 与 Win `_theme_ops._apply_language`/`_ui_setup_ops._wire_tray_event_sink`；确认通知构建/聚合可能在 worker 或 `threading.Timer` 线程执行（新线程语言默认 zh_CN）。
- **事中**：C1–C6 日期改走 `pilotstd.i18n.datetime_format`（失败/任意串原文回退；聚合去掉 `[:16]` 截断）；`NotificationManager.set_build_language` + `build_language_scope` 使 `_build_message` 与聚合器摘要/事件格式化器按显式构建语言输出；Win `_apply_language`/`_wire_tray_event_sink` 同步 UI 语言；历史 `notification_log.title/body` 定为“创建时语言快照、不重绘”。
- **事后**：新增单测 18 passed + GUI 测试 3 passed；通知相关 398 passed + 1355 passed（仅一处旧日期断言按 GOV-09 更新后通过）；完整本地门禁与 PR CI 见归档。
- **没有样本**：真实 Windows 人工视觉检查、真实托盘气泡/渠道投递（本地代码级/后端测试）；生产部署/历史时钟修复（DEP-01/02）；Web 失败面板显示（仍 raw `created_at`）。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 构建器日期未本地化且截断 | C1 `_builders_validity` 直接拼 raw；C2 `_format_utils` `[:16]` + T→space；C3 `checked_at` UTC 原样；C4/C5 任意字符串原样；C6 预计下载日期 raw ISO | 切语言后日期不跟随；聚合时间丢秒与偏移 |
| 通知构建/聚合线程不继承 UI 语言 | `_dispatcher.send_event` 在调用线程构建；聚合器在 `threading.Timer` 回调线程构建；`i18n` 用 `ContextVar`，新线程默认 zh_CN | 即使 UI 为 en，worker/定时器构建的通知仍是 zh_CN（GOV-09 核心缺口） |
| 显式构建语言可验证 | 单测：新线程 `get_language()=="zh_CN"` 时，管理器 `set_build_language("en")` 后 `_build_message` 输出 en 日期；未设置时保留调用线程上下文；聚合器 `build_language` 在定时器线程生效 | 桌面端 UI 语言显式传播；服务端默认语义不变 |
| 构建器日期本地化与回退 | 新用例 18 passed：C1 三语、C2 不截断、C3 UTC→本地、C4/C5 任意串 `"t"` 原样回退、C6 三语预计日期；C1 非 ISO "大约2026年1月" 原文回退 | 只对可解析 ISO 本地化，不丢历史脏值 |
| 历史正文是快照 | `notification_log.title/body` 为构建/发送时渲染文本；GOV-09 决定**不做结构化存储改造**，明确“创建时语言快照、不重绘”；测试落库 en 通知后切 zh_CN，历史行 title/body 不变；新建通知用当前语言 | 历史 body 不会随语言切换重绘；未来若要重放需另立 schema/迁移 |
| Win 同步点 | `_apply_language`（启动与设置关闭后）与 `_wire_tray_event_sink`（接本地托盘）调用 `_sync_notification_build_language()`；真实 window fixture 验证 en→zh_CN 可切换 | 窗口实际入口把 UI 语言交给通知管理器（QDateEdit 等不受影响） |
| 首版实现触发启动早期回归（已修） | 首版 `_sync_notification_build_language` 直接访问 `self._mgr`：它是延迟属性，在 `_setup_log_handler`→`_apply_language` 阶段触发 `_init_manager`，此时 `_progress_pipeline` 尚未创建 → `_init_core` 抛 `AttributeError`，本地复现 `test_e2e_announce`/`test_main_window_core`/`test_main_window_table` 8 失败，PR CI 报 `test-gui-unit (1)(2)`、`test-e2e` 失败；`tests/test_windows_tray_routing.py` 3 失败（fake window 无新方法） | 修复：新增 `_manager_if_ready()` 只读已创建的 manager（不触发懒初始化）；`_apply_language` 与 `_wire_tray_event_sink` 改为调用模块级 `_sync_notification_build_language(self)`（fake window 兼容）；管理器创建后由托盘接线再同步。修复后 tray 6 passed、GUI 126 passed、完整门禁通过 |
| 旧断言按新口径更新 | `test_message_builders_snapshot` 的 `2023-12-01` → `2023/12/01`；`test_p0_security_endpoints` 的 token 消息 `2026-09-26` → `2026/09/26 12:00:00` | 两处均为 GOV-09 预期行为变化，不是放宽门禁 |
| 生产未部署/历史修复未执行 | 只读 `/api/health` 仍 v0.284.0（`6d17740d…`）、schema 101、status ok；DEP-01/DEP-02 开放 | 不能写“已部署/已修复生产” |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：审计 C1–C6 已登记；GOV-09 按审计落地；旧日期断言在回归中真实暴露并按新口径更新；未新增/放宽门禁。
- [x] **承载物缺口**：构建器日期无统一本地化；通知构建语言未从 UI 显式传递给 worker/聚合线程；历史 body 边界未声明；已补 `build_language_scope`/`set_build_language`、日期格式化与文档契约。
- [ ] 规则缺失：不新增门禁；通知语言/日期口径由 `notification-system.md` 第六节与测试锁定。
- [ ] 外部环境/任务类型变化：无（生产事项属 DEP-01/DEP-02 窗口）。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| C1–C6 日期 raw/截断 | 统一改用 `datetime_format`；聚合去掉 `[:16]`；任意/非法串回退原文 | `_builders_validity.py`、`_format_utils.py`、`_builders_defense.py`、`_builders_system.py`、`_builders_system_security.py`、`_builders_batch.py` | 本 PR | 新用例 18 passed |
| worker/定时器线程语言不继承 UI | 新增 `build_language_scope`；`NotificationManager.set_build_language` 覆盖 `_build_message` 与聚合器摘要/格式化器；Win `_apply_language`/`_wire_tray_event_sink` 同步 | `pilotstd/i18n/__init__.py`、`manager.py`、`aggregate_buffer.py`、`_theme_ops.py`、`_ui_setup_ops.py`、`main_window/__init__.py` | 本 PR | 新单测 3（worker/聚合/传播）+ GUI 3 passed |
| 历史 body 是否结构化 | 明确“**创建时语言快照，不重绘**”；不做 schema/迁移改造（历史行无结构化字段/ISO，回填会误配） | `docs/architecture/notification-system.md` 第六节、review-09、测试 `test_notification_log_body_is_language_snapshot` | 本 PR；未来若需历史重放另立任务 | GUI 测试 + 文档 |
| 生产部署/历史修复未执行 | 保持 DEP-01/DEP-02 开放；不写“已部署/已修复生产” | 开放项台账 | 待用户窗口/执行通道 | 只读 health |

- 本轮不调整的项及理由：不改 `notification_log` schema/历史行；不改 Web 失败面板 raw `created_at`（显示口径另案）；不改渠道渲染器/投递策略；不改服务端默认语言语义（`build_language=None` 时保持调用线程上下文）。
- 仍开放项：GOV-07（持续复核）、DEP-01（v0.285.0 生产部署待窗口）、DEP-02（`fetch_failures` 历史修复待窗口）。
- 下一次观察重点：下一次真实 Release/部署窗口；生产历史时钟只读盘点；后续通知语言/日期新增字段是否走 `build_language` 与 `datetime_format`。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。审计 C1–C6 被逐项落地；worker/聚合线程语言传播有单测与 GUI 真实窗口测试；通知相关回归 398 + 1355 passed 验证无其它回归。
- **是否减少同类问题/提前发现时点**：通知日期随当前语言显示（失败原文回退）；Win 通知构建不再依赖 worker 线程默认 zh_CN；历史 body 快照契约明确。GOV-09 关闭，**GOV-03a 审计拆项全部收口**（GOV-09/10/11/12 均已清）。
- **什么情况下需要重新审视本框架**：历史通知需要按当前语言重放（需 schema/迁移）；新增通知事件漏用 `datetime_format` 或未走管理器构建；Win 语言切换路径不再经过 `_apply_language`/`_wire_tray_event_sink`。
