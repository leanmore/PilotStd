# 2026-12-29 Win 聚合搜索本地正文命中与打开本地 PDF · 残余收口证据索引

- 结论：残余清单 **23/23 项已闭环**（P1×4、P2×10、P3×9；全部为合并门禁）；Win + Web 两端证据已归档。**未 push、未合并 main、未部署、未写真实库/配置/生产**。
- 清单：`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`（v1.2 §六）
- 总报告：`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`
- 决策：`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`（D-01..D-05）
- 提交：实现 `bc9d8a42`；修复 `04308ba1`（迁移 checksum 清单/worker i18n/BaseTable Tab）；测试 `a256acd4`；文档提交见 `git log`。
- 配套文档：方案 v1.29（`2026-12-27-archive-pdf-double-layer-top-level.md`）；契约 v0.8（`2026-12-27-archive-pdf-data-model-contract-v0.1.md`）；backlog；`docs/architecture.md`；`docs/architecture/modules/ui.md`；`docs/onboarding/08-known-boundaries.md`；`docs/onboarding/27-implementation-log.md`；`docs/testing/testing-baseline.md`。

## 证据目录

| 路径 | 内容 | 关键结论 |
|---|---|---|
| `p1-01-packaging/` | 最终 exe 构建/verify/selfcheck/CLI/DB 矩阵/run 环境；`final2/` = `04308ba1`（最终验收）；`final/` = `bc9d8a42`（标 SUPERSEDED）；`superseded-bfc97e18/` = 旧构建 | exe `9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`（282,784,658 B，0.283.0）；verify PASS；selfcheck 15/15；`--cli` exit 0；DB 矩阵 (a)–(e) 全 PASS；**打包 exe GUI 点击级 CUA 受审批限制（见下）** |
| `p1-02-p3-06-viewer.md` | P1-02/P3-06 替代验证：CUA 授权超时、SumatraPDF handoff、PDFium 回读、Chromium 真实渲染、跨查看器矩阵/评审 | 真实 Chromium 查看器渲染（HGT 4/5、GBT 4/6、吊车 11/15）；SumatraPDF 目标文件确认；无未解释打开失败；**SumatraPDF 窗口视觉未截图** |
| `p1-03-p2-10/` | 检索召回/性能/超时基准、哨兵、报告/JSON/脚本 | 37/37 候选与 Top-20（30x/10x/50x）；p95 25.021/161.209/769.380ms；50x 短词组 p95 1,083.737ms（>1s 目标、<1.5s 上限）；timeout 10s 开销 +1.0%；极小 timeout 45/45（p95 52.96ms）；cancel 2.212ms；哨兵 48/48 |
| `p1-04-fatal-exception/` | `0x8001010d` 对照复现报告/JSON/日志摘录 | 空闲 0、仅 windows 0、UIA 树 1 条；应用继续/退出 0；UIA/Qt COM 交互环境噪声；未改 Qt/COM |
| `p2-03-i18n-a11y/` | Win 三语/四主题/DPI 矩阵、a11y、P2-04/P2-05/P3-08 证据与日志 | 36/36；a11y 3/3（strict forward Tab/空格/双击）；20 状态×3 语=60；覆盖率 SQL 对照；tooltip 全过 |
| `p2-06-backfill/` | 历史回填实施报告/结果/dry-run/复跑/日志/脚本；`p2-06-backfill-addendum.md` | 30/30 候选；28 COMPLETED+2 PARTIAL；619 行/514,226 字符；1575.428s；复跑 0；SHA 不变/integrity ok；临时实例非生产；harness mtime 披露 |
| `p2-07-states/` | Win 状态矩阵（a–i 9/9）、P2-09 刷新、既有 15 例日志、P2-05 SQL 对照 | 9/9 PASS；P2-09 新增索引→手动刷新 1/1；既有 15 passed；ruff 通过 |
| `p3-04-atexit/` | atexit LogHandler 修复前后真实退出对照 | 修复前 2 条 → 修复后 0 条；退出码 0 |
| `web-parity/` | Web 对等实现四件套/门禁/报告/差异 | type-check/lint 0 error；Vitest 184 files/1580 tests；build 通过；三语 1509 keys 一致；G-010/G-040/G-055/G-027/G-064（web 0 违规） |
| `web-e2e/` | Web 真实浏览器（Playwright Chromium + 真实 uvicorn + 真实 `web/dist` + 回填 30 样本库副本）报告/结果/原始 JSON/截图/脚本/日志 | **653/653 断言**（5 组：主 422、错误 70、禁用 62、超时 65、缺失/越界 34）；真实 PDF 查看器渲染/页码、三语/主题、刷新、真实 error/timeout/disabled/重试、404 |
| `win-final/` | root CUA 真实入口报告/截图 | 源运行 5 状态 + en/zh_TW + 最终代码源运行（5/6/0、打开、退出）；**2026-12-30 打包 exe GUI CUA 真实入口（5/6/0、打开、SumatraPDF 页面、正常退出 exit 0）**；**SumatraPDF 与 Edge 实际窗口页 1/5、4/5**；截图 `01`–`21b`；`win-cua-report.md`（§A 源运行、§B.1 exe 补测、§B.2 源运行、§B.3 Edge） |
| `privacy-scan/` | 隐私/凭据/OCR 扫描结果 | 302 文本文件 + 150 OCR 片段探针：真实账号/凭据/OCR 0 命中；占位符/变量引用已归类 |
| `evidence-review-signoff.md` | 证据复核/隐私签核（P3-05） | PASS；限制如实披露；执行侧复核 |

## 关键验证数字（可复核）

- **Win 真实入口（CUA）**：回填 30 样本库 `管道材料` 本地 5、状态现行、覆盖率 30/30（619 页、28 完成/2 部分）、打开 HGT、刷新不重跑外部；合成库长文件名回退/打开/缺失失败；空库 0/覆盖率 0/0/打开禁用；禁用态；越界拒绝；en+暗夜黑、zh_TW+护眼绿；最终代码源运行 `管道材料` 5、`公称直径` 6、空词 0、打开、退出。
- **Win pytest-qt**：状态矩阵 9/9；i18n/a11y 36/36 + 3/3；P2-04 60；P2-05；P3-08；P2-09；既有 15；ruff 通过。
- **Web**：四件套（184/1580）；e2e 653/653。
- **检索**：bench 37/37；timeout/cancel 基准；哨兵 48/48。
- **回填**：30/30、28+2、619 行/514,226 字符、1575.428s、复跑 0、SHA/integrity。
- **打包**：exe SHA `92535992…`；verify PASS（PYZ 3441、33/33、14/14）；selfcheck 15/15；`--cli` exit 0；DB 矩阵 (a)–(e) 全 PASS。
- **Python**：最终相关 15 路径 **404 passed**（399.36s）；迁移 47；backfill 阶段 229；ruff/mypy 通过。
- **门禁**：`check_all.sh --fast --guards --ci` 最终结果见总报告 §6；`check_docs_drift` 0、G-056 0（路由计数已同步 52/174/192 与本分支既有 local-pdf 路由；证据归档 README 死链已修）。

## 限制（务必知情；详见总报告 §5）

1. **打包 exe GUI 点击级 CUA（2026-12-30 已补测成功）**：`cua.getApp(PilotStd.exe)` 审批通过；真实入口：启动→聚合→两主标签→本地 5/6/0→打开本地 PDF→SumatraPDF 页 1/5→4/5 渲染→正常关闭，exit 0、atexit 0、fatal 0；外部本轮 0/6 站点成功仅应用口径；证据 `17-exe-local-5-redacted.png`、`18b-sumatra-hgt-page1-of5.png`、`18-sumatra-hgt-page4-of5.png`、`19-exe-local-6-redacted.png`、`20-exe-empty.png`、`win-cua-report.md` §B.1。2026-12-29 审批超时记录保留为历史。
2. **SumatraPDF / Edge 实际窗口（2026-12-30 已补测成功）**：SumatraPDF 窗口页 1/5、4/5（`18b/18`）；Edge 窗口页 1/5、4/5（`21b/21`）；另保留 PDFium 回读与 Web Chromium 真实渲染；跨查看器矩阵见 `p1-02-p3-06-viewer.md`。仍待补测 Firefox/Acrobat 等；应用内查看器不做（D-01）；自动跳页不保证（D-04）。
3. **50x 短词组 p95 1,083.737ms 略超 1s 目标**（<1.5s 上限；q13/q14 单字高命中）；未采用 FTS（条件立项）。
4. **timeout 仅 SQL 阶段强制**（Python 评分阶段只检查 cancel）；合成超慢单行 LIKE 不可中断，10s 预算可超调（正常库毫秒级；Win/Web 同源）。
5. **Web 刷新/重试重跑整轮外部**；Web 管理员“设置→界面语言”下拉未即时生效属既有 `SettingsView.vue` 缺陷（持久化偏好+reload 正常；本次未改）；`<html lang>` 静态；Web 站点信息为内联二级（Win 为二级页签），均满足 D-02。
6. **历史回填仅临时 30 样本库**；生产/真实用户库全量回填未执行；无自动删除回滚；不重试失败页；崩溃单文件事务可能留 PROCESSING。
7. **旧跨 Python 版本冻结 DB** 的 legacy 兼容边界（`co_code` 依赖字节码版本；同版本 exe 打开一次自愈；新 DB 存清单 norm 跨版本一致）；CI 3.12 与本地 3.14.2 差异；CI 建议增加冻结↔源码 DB 对照。
8. **外部站点仅应用口径**（D-05）：Win 探针离线而外部有结果；Web 隔离 items=0、应用 `sites_ok` 仅应用口径；不评估外部正确性/可达性。
9. **屏幕阅读器未测**（仅 accessibleName/UIA 可用）；UIA 触发 `0x8001010d` 仍记录（P1-04）；旧历史证据不改。
10. 未做真实生产/目标部署；未 push/合并/部署；未写真实库/配置/DB。

## 2026-12-30 后续补测与启动事项

- **用户确认**：23/23 闭环、三项补充说明处置口径、四项现在启动、两项调研后确定；P3-02 未来合并展示须带来源标签；P2-06 验收口径（空闲时段/断点续跑/自然记录/不另设抽样与阈值）。见决策记录 v1.2、清单 v1.2 §七、总报告 §9。
- **新增证据目录**：
  - `win-final/17-exe-local-5-redacted.png`、`18b-sumatra-hgt-page1-of5.png`、`18-sumatra-hgt-page4-of5.png`、`19-exe-local-6-redacted.png`、`20-exe-empty.png`、`21b-edge-hgt-page1-of5.png`、`21-edge-hgt-page4-of5.png`（2026-12-30 补测：打包 exe GUI CUA、SumatraPDF/Edge 实际窗口）。
  - `2026-12-30-screen-reader/`：Windows Narrator 真实朗读测试（`narrator-speech-recap-local-results.png`、`transcript.json`、README）。
  - `2026-12-30-web-locale-live/`：Web 语言下拉即时生效 + `<html lang>` 同步修复的真实浏览器验证（133/133 检查、16 张截图、四件套日志、live-results.json、README）。
- **补测结果**：打包 exe GUI 点击级 CUA 成功（exit 0、atexit 0、fatal 0）；SumatraPDF 与 Edge 实际窗口页 1/5、4/5 渲染确认；屏幕阅读器真实测试用 Narrator 完成（限制：静态计数/覆盖率未通过朗读、NVDA/JAWS/多语言未测）；Web 语言修复 133/133（管理员/非管理员/三语/无刷新/持久化/`<html lang>`）。
- **调研结论**（`docs/plans/2026-12-30-archive-pdf-followup-research.md`）：生产真实库回填**主动启动（人工/计划空闲窗口），不自动执行**；单字高频 FTS 阈值：ACTIVE 文本行 ≥25,000 或字符 ≥20,000,000（≈50x 的 80%），或真实单字 p95 >1.0s 持续 2 个连续 7 天窗口 / 任一 >1.5s，或单字 ≥10%/≥50 次/日且命中页大（无频率埋点，需先记录）；达到阈值启动评估（非自动切换）。
- **仍未完成/边界（2026-12-30 第二轮口径更新，见下节）**：Firefox/Acrobat 等查看器不再要求逐项测试（D-08）；Narrator 限制改为已接受边界（D-07）；生产真实库回填未执行；FTS 仅阈值/评估触发未实施（本轮已补运行期埋点/CLI，FTS 仍未实施）；Web 超时预算在合成超慢单行可超调；UIA `0x8001010d` 已定性并登记；外部站点仅应用口径。

## 复现命令（主要）

```powershell
# Python 最终相关套件（在 D:\PilotStd-wt\archive-pdf-model）
& 'D:\PilotStd\.venv\Scripts\python.exe' -m pytest tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf.py tests/gui/test_aggregate_search_dialog.py tests/gui/test_aggregate_search_semantics.py tests/gui/test_aggregate_entry_closure.py tests/gui/test_aggregate_factory.py tests/gui/test_run_main.py tests/unit/test_i18n_completeness.py tests/test_migration_checksum_guard.py tests/test_desktop_packaging_contract.py tests/gui/test_base_table.py tests/gui/test_aggregate_local_pdf_states.py tests/gui/test_aggregate_local_pdf_i18n_a11y.py -q
# 门禁
bash scripts/check_all.sh --fast --guards --ci
# 文档漂移/死链
& 'D:\PilotStd\.venv\Scripts\python.exe' scripts/check_docs_drift.py
& 'D:\PilotStd\.venv\Scripts\python.exe' scripts/check_g_056_doc_deadlinks.py
# Web（在 web/）
npm run type-check; npm run lint; npx vitest run; $env:CI='1'; $env:VITE_SUPERUSER_USERNAME='superadmin'; npm run build
# 打包 exe（临时根）
C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe --selfcheck
C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe --cli task --format json
```

## 临时根与清理

- 临时目录保留在 `C:\Temp`（不提交）：`pilotstd-win-exe-final2-20261229`、`pilotstd-win-envs-20261229`、`pilotstd-web-closure-20261229`（含 3.15GB timeout 变体与临时凭据，勿外传/勿提交）、`pilotstd-p2-06-backfill-20261229`、`pilotstd-m3-fts-20261228` 等。
- 本次启动的 uvicorn/Chromium/PilotStd/Python/SumatraPDF 进程均已停止（仅本次启动的进程）；端口 18766–18769 已释放（见 web-e2e cleanup）。


## 2026-12-30 第二轮增量（FTS 埋点、口径调整与遗留项）

- 新增证据目录（不在本目录内）：`docs/audits/evidence/2026-12-30-fts-telemetry/`、`docs/audits/evidence/2026-12-30-legacy-items/`。
- `2026-12-30-fts-telemetry/`：运行期埋点真实 Web/Win 记录、真实 CLI 报告、合成连续窗口/规模阈值触发、隐私检查、代码提交 `c193b9ad`、最终定向套件 310 passed 日志。
- `2026-12-30-legacy-items/`：UIA `0x8001010d` 与 Web timeout 既有证据只读复核、后续日志 fatal 计数、汇总 JSON；未重跑 3.15GB 合成或 CUA/Narrator。
- 用户第二轮口径：FTS 埋点（D-06，已实施）；无障碍保持现状（D-07）；查看器“主流可打开即通过”、Firefox/Acrobat 不再逐项测试（D-08）；UIA/timeout 定性/方案（D-09/D-10）；合并仍暂缓。详见决策记录 v1.3、清单 v1.3 §八、收口报告 v1.3 §10、方案 v1.31 §5.14、分析 `docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`。
- 旧 2026-12-29/30 证据与签核保留；本目录隐私扫描/签核的 2026-12-30 第二轮增补见 `evidence-review-signoff.md`。
