# 待排期任务记录 · Win 聚合搜索接入本地正文命中与打开 PDF

- 状态：**待排期 / 已确认功能缺口**（2026-12-28，M1 方案 A 确认；不计 M1 失败）
- 基线：`e516c7ee`；关联：主线任务包 v1.1（M1 范围 A）、方案 v1.23、契约 v0.6
- 来源：M1 Win 真实入口自检与只读调研（2026-12-27/28）

## 已确认现状

- Win 聚合搜索入口已存在：工具栏“聚合搜索”按钮 + “工具 → 聚合搜索”菜单项；管理器就绪且 `query.aggregate.enabled=true` 时启用（`pilotstd/ui/main_window/parts/_aggregate_ops.py:20-49`、`_ui_setup_ops.py:176-179,243-248`）。
- 聚合窗口只有“合并结果 / 站点明细”两页签，结果表仅外部站点 7 列；**没有本地正文命中区，没有调用 `search_local_pdf_text`，没有打开本地 PDF 的回调/动作**（`pilotstd/ui/pages/aggregate_search.py:159-160,175-236`；全仓 `pilotstd/ui/**` 无 `local_pdf_hits`/`local-pdf` 调用）。
- 本地正文检索与 `/api/query/local-pdf/{lineage_id}` 当前只接在 Web（`docker/api/query_aggregate.py`、`docker/api/archive_pdf.py`、Vue `AggregateLocalPdfHits.vue`）。
- 快捷键（M1 现场核实，2026-12-28）：当前源码未发现聚合搜索的 `QShortcut`/`QKeySequence`/`setShortcut`；入口为按钮/菜单；工具菜单展开无快捷键标注；窗口内输入框 Enter 触发外部聚合搜索。**未发现已绑定键盘快捷键**；若产品预期有快捷键，需在本任务中确认/补绑。
- M1 证据：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/m1-win-entry-report.md`（窗口截图 `screenshots/m1-03-aggregate-dialog.png`）。
- 窗口内也无“B 作业状态/本地索引覆盖”提示；B worker 启动已有接线，但 Win UI 不展示 B 索引结果。

## 后续建议范围（未实现、未授权）

1. Win 聚合窗口新增“本地正文命中”分区，复用后端 `search_local_pdf_text`（只读、当前身份/ACTIVE/本机存在文件；不返回路径/正文全文），字段与 Web 对齐：`lineage_id/standard_number/standard_name/status/page_no/snippet/file_name`。
2. 点击/打开本地 PDF：沿用本地 PDF 打开路由或现有桌面打开方式；需明确是 Web URL 还是桌面文件打开，复用允许根/ACTIVE 校验。
3. 增加本地索引覆盖范围提示（已处理文件/历史未索引）；等待/空/失败状态与外部结果互不阻塞。
4. 复用现有通知/无新增通知结构；不改 schema/契约语义（除非新增打开动作需要）。
5. 测试：Win 对话框本地命中区、打开回调、旧后端无字段兼容、三语 i18n、GUI 回归；真实入口证据。

## 排期与依赖

- 不阻塞 M1（方案 A）/M2/M3/M4；建议在 M4（队列可靠性）后按优先级排期。
- 需要生产 UI/i18n/测试与真实 Win 入口验证；不在 M1 内实施。
