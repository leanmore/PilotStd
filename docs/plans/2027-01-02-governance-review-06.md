# 治理运行观察记录 · 第六轮（2027-01-02）

> 使用 `docs/templates/governance-review.md` 填写。窗口：GOV-10 Win 业务日期显示本地化与导出/项目保存 raw 边界（本 PR）。生产部署仍待窗口，未执行。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-02（Asia/Shanghai）；GOV-10 小批次 |
| 覆盖 PR/任务 | 本 PR（GOV-10，拆自 GOV-03 审计 B1–B4） |
| 记录人 | 本轮执行/复核 |
| 适用范围 | Win 业务日期显示/导出/项目保存/语言切换重绘；不含通知（GOV-09）、QDateEdit（GOV-11）、数据层时区（GOV-12）、生产部署（DEP-01） |

## 1. 运行了什么

- **事前**：读 `docs/plans/2027-01-01-win-datetime-display.md`（§4.2 B1–B6 审计、§5 P1 业务日期、§6 推荐实现）、`docs/architecture/modules/ui.md`；用现有 `format_date` 实测仅年份/中文/非法日期的回退行为。
- **事中**：新增 `pilotstd/ui/date_cells.py`（显示/raw 辅助）；接入工作台行初始化（B1）、查询结果写入两条路径（B2：MainWindow + QueryUIHandler）、公告列表发布日期（B3）、`_table_to_list` 导出/项目保存（B4）、`_retranslate_ui` 切语言重排；`build_result_cells` 保持纯数据映射，`_query_summary` CSV 保持 raw。
- **事后**：定向测试（新用例 + 受影响文件）与相关 GUI 回归；完整本地门禁与 PR CI 结果见归档。
- **没有样本**：真实人工视觉检查（列宽/DPI/主题）、Win 打包、真实历史项目文件样本；通知/QDateEdit/数据层仍按 GOV-09/11/12 开放。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 业务日期源格式不统一 | 实测 `format_date`：`2020-03-06` → `2020/03/06`（zh_CN）、`03/06/2020`（en）；`2020`、`2020-03`、`2020年3月`、`待定`、`2020-13-40` 均原样回退；`20200306` 按紧凑 ISO 解析为日期 | 只对可解析日期格式化，不编造年份/月份；仅年份保持原文 |
| 工作台/查询/公告列表此前显示源串 | B1 `_table_ops`、B2 `_query.py`/`_query_ops.py`、B3 `announcement_center` 直接写入源串；`_table_to_list` 读 `item.text()` | 显示本地方案必须同时保护导出/项目文件，否则会把 `2020/03/06` 写进机器格式 |
| 导出与项目保存共用 `_table_to_list` | `_window_lifecycle._collect_state` 的 `work_table_rows` 与 `_table_io` 导出都调用 `_table_to_list()` | 改读 `UserRole` raw 可同时保护 CSV/TXT 与项目保存；`_add_row_from_dict` 需反向把 raw 显示本地化 |
| `_retranslate_ui` 在测试 fixture 默认提前返回 | 首轮测试切 en 后仍显示 zh_CN 格式；`_ui_translatable` 仅在 `_run_main` 置 True（`_theme_ops._retranslate_ui` 开头早退） | 测试按真实入口置位后重排通过；真实应用切语言会触发重排 |
| 定向测试结果 | `tests/gui/test_win_business_dates.py` **14 passed**；`test_e2e_query` + `test_coverage_queries` + `test_main_window_table` + `test_query_flow_engine` + 新用例共 **129 passed**（首轮失败仅新用例的 `_ui_translatable` 置位）；相关回归 `test_main_window_core`/`test_coverage_theme`/`test_coverage_final`/`test_coverage_final2`/`test_coverage_mainwindow`/`test_stageb_pr1_regressions` **127 passed** | 显示/导出/项目恢复/公告列表路径均有覆盖 |
| 生产仍未部署 | DEP-01 仍开放；只读 `/api/health` 仍 v0.284.0（`6d17740d…`）、schema 101、status ok | 不能写“已部署” |

## 3. 判断：问题出在哪一层

- [x] **规则/门禁被真实运行且有效**：GOV-03a 审计已登记 B1–B4；本轮按审计事实落地并验证，没有新增/放宽门禁。
- [x] **承载物缺口**：显示与导出/项目保存共用 `item.text()`，缺少 raw 边界；已用 `UserRole` + `date_cells` helper 统一，并补 `_retranslate_ui` 重排。
- [ ] 规则缺失：不新增门禁；日期显示规范已由 `datetime_format` 与 `ui.md` 承载。
- [ ] 外部环境/任务类型变化：无。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| B1–B3 业务日期原样显示 | 新增 `date_cells`（`set_business_date_cell`/`create_business_date_item`/`apply_result_cell`/`refresh_business_date_cells`）：可解析 ISO 按当前语言显示，失败回退原文；接入工作台、查询结果两路径、公告列表、项目恢复 | `pilotstd/ui/date_cells.py`、`table_constants.py`、`_table_ops.py`、`_query.py`、`_query_ops.py`、`announcement_center.py`、`main_window/__init__.py`、`_theme_ops.py` | 本 PR | 定向测试 14+129+127 passed |
| B4 导出/项目保存读显示文本 | `_table_to_list` 对日期列读 `UserRole` raw；未标记单元格回退 `item.text()`；CSV/TXT/项目文件保持机器格式 | `_table_io.py`、`_window_lifecycle`（复用 `_table_to_list`） | 本 PR | 导出/项目保存测试 |
| 切语言后旧行残留旧格式 | `_retranslate_ui` 调 `refresh_business_date_cells(self.work_table)`，以 raw 重排 | `_theme_ops.py` | 本 PR | 三语/切语言测试 |
| 生产部署未执行 | 保持 DEP-01 开放；不把发布写成部署 | 开放项台账 DEP-01 | 用户提供生产窗口/执行通道后按 runbook 部署 + 验收 | 只读 health |

- 本轮不调整的项及理由：通知构建器/历史 body（GOV-09）、QDateEdit（GOV-11）、`fetch_failures`/v73 时区（GOV-12）不在本 PR；查询汇总 CSV、诊断/文件名/日志保持机器格式（B5/A16/D6 边界）；不改下载“过新”筛选逻辑（数据逻辑，不展示）。
- 仍开放项：GOV-07（持续复核）、GOV-09（通知）、GOV-11（QDateEdit）、GOV-12（数据层时区）、DEP-01（生产部署待窗口）。
- 下一次观察重点：GOV-09 通知语言/日期、GOV-11 QDateEdit 显示、GOV-12 时区写入与历史数据；下一次正式 Release 的生产部署。

## 5. 结论

- **规则/承载物是否在真实任务中被使用**：是。审计条目 B1–B4 被逐项落地；`format_date` 复用而非另写格式化；定向与回归 GUI 测试真实运行；本地完整门禁/PR CI 见归档。
- **是否减少同类问题/提前发现时点**：业务日期显示与导出/项目保存解耦，导出保持机器格式；GOV-10 关闭，GOV-03a 剩余拆项为 GOV-09/11/12（通知/QDateEdit/数据层）。
- **什么情况下需要重新审视本框架**：`format_date` 语义或日期模板变化；导出格式约定变化；新增业务日期列未走 `date_cells` helper；真实 Windows 视检/打包发现显示异常时。
