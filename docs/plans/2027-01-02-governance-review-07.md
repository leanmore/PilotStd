# 治理运行观察记录 · 第七轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：GOV-11 Win `QDateEdit` 显示格式与日历 locale（本 PR）。生产部署仍待窗口，未执行。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；GOV-11 小批次 |
| 覆盖 PR/任务 | 本 PR（GOV-11，拆自 GOV-03 审计 D1/D2） |
| 记录人 | 本轮执行/复核 |
| 适用范围 | Win 日期输入控件（公告检查起始日期、设置起始日期）显示格式/日历 locale；不含通知（GOV-09）、数据层时区（GOV-12）、生产部署（DEP-01） |

## 1. 运行了什么

- **事前**：读审计 D1/D2、`_announce.py`/`_settings.py`/`_settings_io.py`；确认 `datetime.date` 三语模板（zh `{y}/{m}/{d}`、en `{m}/{d}/{y}`），决定显示格式直接从模板推导、读写保持 ISO。
- **事中**：新增 `pilotstd/ui/date_inputs.py`；`_announce.py` 与 `_settings.py` 创建 QDateEdit 时调用 `apply_date_input_display`（显示格式 + QLocale + 日历 locale）；`_settings_io.py` 与 `_announce.py` 的 `QDate.fromString`/`toString("yyyy-MM-dd")` 保持不动。
- **事后**：新用例 10 passed；相关回归 52 passed（settings/announce 7 文件）+ 100 passed（`test_main_window_core` + `test_base_input`）；完整本地门禁与 PR CI 见归档。
- **没有样本**：真实人工点击日历弹窗（仅代码级断言 `displayFormat`/`locale`/`calendarWidget`）；Win 打包；真实系统 locale 差异（显式 QLocale 后理论无关，但未在多系统实测）。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 输入显示格式写死/依赖系统 | `_settings.py` 原 `setDisplayFormat("yyyy-MM-dd")`；`_announce.py` 原未设 `displayFormat`，依赖 Qt 默认 locale；日历弹窗未显式 locale | 切语言后日期输入仍固定/随系统，与显示层（GOV-03a/GOV-10）不一致 |
| 显示模板可推导输入格式 | `datetime.date` 三语：zh_CN/zh_TW `{y}/{m}/{d}`、en `{m}/{d}/{y}`；推导得 `yyyy/MM/dd` 与 `MM/dd/yyyy` | 单一模板来源，不另写第二份语言→格式映射 |
| QLocale 显式设置可验证 | 新测试断言 `locale_for_language` 为 `zh_CN`/`zh_TW`/`en_US`；QDateEdit 与 `calendarWidget()` 的 locale 均一致；`QDate.fromString/toString(ISO_DATE_FORMAT)` 往返 `2026-01-15` | 日历弹窗与输入控件不再依赖系统 locale；存储格式不变 |
| 设置页/公告对话框接线 | `test_settings_since_date_input_follows_language_and_saves_iso`：en 下 `MM/dd/yyyy`/`en_US`，保存配置仍 `2026-01-15`；`test_announce_check_start_date_follows_language`：`run_dialog` 创建的起始日期控件 en 下 `MM/dd/yyyy`/`en_US`、读取 ISO `2026-01-15` | 两处 QDateEdit 均在真实构建路径配置 |
| 生产仍未部署 | DEP-01 仍开放；只读 `/api/health` 仍 v0.284.0（`6d17740d…`）、schema 101、status ok | 不能写“已部署” |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：GOV-03a 审计 D1/D2 已记录；本轮按审计落地并验证，未新增/放宽门禁。
- [x] **承载物缺口**：输入控件显示格式/locale 未与当前应用语言关联；已用 `date_inputs` 统一，读写仍固定 ISO。
- [ ] 规则缺失：不新增门禁；日期输入约定由 `datetime_format` 模板与 `ui.md` 承载。
- [ ] 外部环境/任务类型变化：无。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| D1/D2 显示格式写死/依赖系统 locale | 新增 `date_inputs`：显示格式从 `datetime.date` 模板推导、显式 QLocale（含 `calendarWidget`）；接入公告检查起始日期与设置起始日期 | `pilotstd/ui/date_inputs.py`、`_announce.py`、`_settings.py`、`docs/architecture/modules/ui.md`、`docs/plans/2027-01-01-win-datetime-display.md`、review-07 | 本 PR | 新用例 10 passed + 相关回归 152 passed |
| 存储值必须保持 ISO | 不改 `_settings_io.py`/`_announce.py` 的 `QDate.fromString/toString("yyyy-MM-dd")`；测试断言保存配置与读取值仍 ISO | 同上（读写格式未改） | 本 PR | 测试断言 `2026-01-15` |
| 生产部署未执行 | 保持 DEP-01 开放；不把发布写成部署 | 开放项台账 DEP-01 | 用户提供生产窗口/执行通道后按 runbook 部署 + 验收 | 只读 health |

- 本轮不调整的项及理由：GOV-09（通知构建器/历史 body/worker 语言）、GOV-12（`fetch_failures`/v73）不在本 PR；不改存储/提交格式；不改 Web；不改下载/汇总等机器格式。
- 仍开放项：GOV-07（持续复核）、GOV-09（通知）、GOV-12（数据层时区）、DEP-01（生产部署待窗口）。
- 下一次观察重点：GOV-09 通知语言/日期/历史 body；GOV-12 时区写入与历史数据；下一次正式 Release 的生产部署。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。审计 D1/D2 被逐项落地；显示格式复用 `datetime.date` 模板；设置页与公告检查对话框的真实构建路径都被测试覆盖；本地完整门禁/PR CI 见归档。
- **是否减少同类问题/提前发现时点**：输入控件与显示模板同源、日历 locale 显式、存储保持 ISO；GOV-11 关闭，GOV-03a 拆项仅剩 GOV-09（通知）与 GOV-12（数据层时区）。
- **什么情况下需要重新审视本框架**：`datetime.date` 模板变化；新增日期输入控件未走 `apply_date_input_display`；真实 Windows 日历弹窗/系统 locale 视检发现显示异常时。
