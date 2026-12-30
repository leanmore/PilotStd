# Win 聚合搜索本地正文命中与打开本地 PDF · 2026-12-29 残余收口报告（2026-12-30 第二轮更新）

- 日期：2026-12-29（Asia/Shanghai）
- 更新：2026-12-30 第二轮（v1.3：FTS 运行期埋点/阈值 CLI 已实施并归档；无障碍按“保持现状”；查看器按“主流查看器可正常打开即通过”；UIA/Web timeout 完成定性与处置方案；合并仍暂缓、未 push/合并/部署/写生产；见 §10）。
- 分支/工作树：`feat/archive-pdf-model`，`D:\PilotStd-wt\archive-pdf-model`
- 依据：用户 2026-12-29 修正——残余清单全部 **23 项（P1×4、P2×10、P3×9）均为合并门禁**；实施类必须完成、归档、回写清单；决策类结论落纸；**P2-06 历史文件全量回填必须实施完成**；任何一项未闭环不得合并。项目含 Win + Web 两端，本报告同时给出两端证据。
- 结论：**23/23 项已闭环**（完成标准、证据归档、清单 v1.2 回写）；**未 push、未合并 main、未部署、未写真实库/配置/生产**；打包 exe 在临时隔离环境验证，不代表生产部署。
- 最终代码/证据绑定：实现 `bc9d8a42`；修复 `04308ba1`；P2-09 测试 `a256acd4`。Web e2e 严格绑定 `bc9d8a42` 导出；`git diff bc9d8a42..a256acd4 -- web/ docker/` 为空、`b_search.py` 仅换行格式，故 Web/检索证据适用于最终代码；打包/DB/最终代码源运行 CUA 绑定 `04308ba1`/`a256acd4`。
- 关联文档：残余清单 v1.2（`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`）；决策记录 D-01..D-05（`...-decisions.md`）；证据索引（`docs/audits/evidence/2026-12-29-win-local-hits-closure/README.md`）；方案 v1.29；契约 v0.8；backlog；架构/边界/实施日志/测试基线。

## 1. 提交与范围

| 提交 | 内容 |
|---|---|
| `bfc97e18` | 基线：残余清单 v1.1（全部 23 项合并门禁） |
| `bc9d8a42` | 实现：Win/Web 本地命中残余收口（检索全量候选/最新版本/取消超时、历史回填 CLI+覆盖率、API 状态、Win 两主标签与面板能力、Web 两主标签与状态/重试/覆盖率、i18n、pytest/Vitest、spec 补 prompts） |
| `04308ba1` | 修复：迁移 checksum 源码口径清单（源码↔冻结 exe DB 双向兼容）、worker `contextvars` 语言上下文、`BaseTable` Tab 导航、清单/兼容测试、Win 状态矩阵与 i18n/a11y 测试 |
| `a256acd4` | 测试：P2-09 打开期间真实新增索引 → 手动刷新可见（不重开/不重跑外部） |
| 文档提交 | 本报告、清单 v1.2、决策记录、证据索引、方案/契约/backlog/架构/边界/实施日志/测试基线（`git log` 见提交记录） |

- 未改 schema/迁移/表/列/事件/配置键；无新增快捷键（D-03）；不新增应用内查看器（D-01）。
- 新增模块：`pilotstd/archive_pdf/b_backfill.py`、`b_coverage.py`、`pilotstd/cli/commands/archive_pdf.py`、`pilotstd/ui/pages/aggregate_search_tabs.py`、`aggregate_local_pdf_support.py`、`pilotstd/core/db/migration_checksums.json`；Web 新增 `AggregateExternalResults.vue` 等。
- 外部站点结果语义/本地/外部独立关系不变（D-02、D-05）；外部站点正确性不在本清单。

## 2. 产品决策与发布口径（P2-02 / P3-02 / P3-03 / P2-01 / P3-01）

| 决策 | 结论（落纸 `...-decisions.md`） | 落地 |
|---|---|---|
| D-01 / P2-02 | 不自带/不内嵌 PDF 阅读器；继续交系统默认查看器 | Win `open_local_pdf`；Web 链接到同源 PDF 路由；文档/边界 |
| D-02 / P3-02 | 主标签改为 **外部查询结果 / 本地查询结果**；站点信息降为外部结果内二级信息；外部/本地不统一合并、排序、高亮 | Win `aggregateTabs` + `aggregateExternalTabs`；Web 两主标签 + `AggregateExternalResults.vue`；测试/CUA/真实浏览器 |
| D-03 / P3-03 | 不新增快捷键 | 未加 `QShortcut`/`QKeySequence`/`setShortcut`；入口仍为工具栏/工具菜单；发布口径固化于本报告 §2、方案 v1.29、backlog、清单 v1.2 |
| D-04 / P2-01 | 不做“保证自动跳页”；Win 打开文件，tooltip 明确“不保证自动跳到命中页码”；Web `#page=N` 为 best-effort 并验证 | Win `open_tooltip` 三语；Web 链接保留 `#page=N`，真实浏览器打开并核对响应/`%PDF-`/页数/渲染；边界文档 |
| D-05 / P3-01 | 外部结果仅应用展示口径；正确性/可达性归外部聚合专项；离线/探针提示 ≠ 外部结果正确性 | Win 实测外部摘要（`管道材料` 21 条/5/6 站点；`Article 1` 10 条/4/4 站点）；Web 隔离环境 `items=0` 但应用 `sites_ok`；不以此作外部正确性证据 |

**发布说明草案（P3-03 / P2-01 / P2-02）**：聚合搜索当前**没有**快捷键（入口为工具栏按钮/工具菜单，输入框 Enter 仅触发搜索）；本地正文命中与外部结果分属两个主标签，站点信息在“外部查询结果”内的二级页签；本地命中通过系统默认 PDF 查看器打开，**不保证自动跳到命中页**；本地正文检索覆盖已处理及已回填文件，未回填的历史文件不会出现在结果中；历史库可使用 `archive-pdf-backfill` CLI 进行只读回填。

## 3. 23 项闭环核对表

> 证据根：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`（下表简称 `ev/`）；Win 真实入口截图在 `ev/win-final/`；详细日志/JSON 见证据索引 README。

| ID | 状态 | 闭环结论（完成标准核对） | 主要证据 |
|---|---|---|---|
| P1-01 | 已闭环 | 最终 exe 从 `04308ba1` 干净导出重建；`verify_win_bundle` PASS、`--selfcheck` OK、`--cli` exit 0；源码/冻结 DB 对照矩阵 (a)–(e) 全 PASS（迁移 checksum 清单修复，旧冻结自愈，旧 M1 可打开）；**2026-12-30 打包 exe GUI 点击级 CUA 补测成功**：启动→聚合→两主标签→本地 5/6/0→打开本地 PDF（SumatraPDF 页 1/5→4/5 渲染）→正常退出（exit 0、atexit 0、fatal 0）；外部本轮 0/6 仅应用口径；目标部署/生产未执行 | `ev/p1-01-packaging/README.md`、`final2/`；`ev/win-final/win-cua-report.md` §B.1、`17-*..21b-*` |
| P1-02 | 已闭环 | **2026-12-30 补测：SumatraPDF 实际窗口页 1/5→4/5、Edge 实际窗口页 1/5→4/5 渲染目标页并截图**；真实浏览器 Chromium 查看器渲染（HGT 4/5、GBT 4/6、吊车 11/15）；PDFium 合成页回读；跨查看器矩阵与限制写入边界；无未解释打开失败 | `ev/web-e2e/screenshots/06-*、07-*、23-*`；`ev/win-final/18、18b、21、21b、13-*`；`ev/p1-02-p3-06-viewer.md` |
| P1-03 | 已闭环 | `b_search` 去 160 行窗口，全量流式候选 + 每页最新版本；37 查询 × 30x/10x/50x 候选集合与 Top-20 均 **37/37**；p50/p95：30x 15.572/25.021ms、10x 99.164/161.209ms、50x 492.014/769.380ms（目标 p95≤1s）；50x 短词组 p95 **1,083.737ms**（>1s 目标、<1.5s 上限；q13/q14 单字高命中主导，已记录监控/复评）；阈值/监控/复评与不采用 FTS 的条件立项写入报告 | `ev/p1-03-p2-10/p1-03-p2-10-report.md` §3.4/§3.5、`p1-03-benchmark-result.json`、`p1-03-timeout-path-result.json` |
| P1-04 | 已闭环 | 对照复现：启动后空闲 0 条；仅 listApps/getApp/getWindows 0 条；`getAccessibilityTree` 后 1 条 `0x8001010d`；应用继续运行、UIA 树可用、退出码 0；归类为 CUA/UIA 与 Qt COM 交互环境噪声，未改 Qt/COM；影响/处置/限制记录并保留（终验 exe 日志同见 §4.1） | `ev/p1-04-fatal-exception/{README.md,fatal-exception-evidence.json,log-excerpt.txt}` |
| P2-01 | 已闭环 | D-04 决策落纸；Win 打开按钮 tooltip 三语“不保证自动跳到命中页码”；Web `#page=N` best-effort 经真实浏览器打开验证；文档/边界明确 | `...-decisions.md` D-04；`ev/web-e2e/` pdf_opens；`ev/win-final/` CUA |
| P2-02 | 已闭环 | D-01 决策：不自带/不内嵌查看器，维持系统默认查看器口径；边界/发布说明明确 | `...-decisions.md` D-01；方案 v1.29；`08-known-boundaries.md` |
| P2-03 | 已闭环 | Win 真实窗口矩阵 **三语 × 四主题 × DPI(default/1.5/2)=36/36**；a11y 3/3（strict forward Tab 可达 refresh/open/close、空格/双击）；修复 worker `tr()`/`format_ui_error` 语言上下文与 `BaseTable` Tab 循环；真实应用 en+暗夜黑、zh_TW+护眼绿、zh_CN 实测；**2026-12-30 Narrator 真实朗读验证**（主窗口/工具栏/对话框/输入框/主标签/本地表/按钮+打开描述；语音回顾截图；静态计数/覆盖率未通过朗读、NVDA/JAWS 未测）；Web 三语/主题/无障碍测试 + 真实浏览器；**2026-12-30 Web 语言下拉即时生效 + `<html lang>` 同步修复并真实浏览器 133/133 验证** | `ev/p2-03-i18n-a11y/{README.md,p2-03-matrix.json,a11y-keyboard.json}`；`ev/2026-12-30-screen-reader/`；`ev/2026-12-30-web-locale-live/`；`ev/win-final/10-en-dark.png`、`11-zh-tw-green.png`；`ev/web-e2e/` |
| P2-04 | 已闭环 | Win 状态本地化 20 状态 × 3 语 = 60/60；CUA 实测“现行/Active/現行”；Web `stdStatus.ts` 三语映射 + 测试 + 真实浏览器（en/zh-TW）；文档口径 | `ev/p2-03-i18n-a11y/p2-04-status-localization.json`；`ev/win-final/04-*、10-*、11-*`；`ev/web-parity/` |
| P2-05 | 已闭环 | 新增 `b_coverage.local_pdf_coverage` + API `stats.local_pdf_coverage`；Win 真实回填 30 样本库显示“已索引 30/30 份 PDF（619 页）·B 作业：完成 28、部分 2…”；Web 真实浏览器显示同口径；pytest SQL 对照；缺失/异常/旧后端降级隐藏且保留静态提示；文档口径固定 | `ev/p2-03-i18n-a11y/p2-05-coverage.json`；`ev/win-final/04-*`；`ev/web-e2e/raw/main-result.json`；`tests/unit/archive_pdf/test_archive_pdf_b_coverage.py` |
| P2-06 | 已闭环 | `b_backfill`+CLI 实施；全新临时历史库 30 样本**全量回填 30/30 候选**（28 COMPLETED + 2 PARTIAL）、619 行/514,226 字符、失败页 S25 p5/S28 p2/p4、复跑 0 候选/already_indexed=30、源/库 SHA 不变、integrity ok；Win CUA 真实回填库本地命中 5 条并可打开；Web 真实浏览器回填库本地命中/打开；UI 覆盖提示三语更新为新口径；报告披露构建 harness 曾仅触碰真实 `data/config.json` mtime（内容一致、已恢复 mtime/删 `.bak`）；**不是生产/真实用户库** | `ev/p2-06-backfill/{p2-06-backfill-report.md,p2-06-backfill-result.json,README.md}`、`p2-06-backfill-addendum.md`；`ev/win-final/04-*`；`ev/web-e2e/` |
| P2-07 | 已闭环 | Win pytest-qt 状态矩阵 **9/9**（空索引、多页、无元数据+长文件名、PARTIAL/FAILED 作业+覆盖率、禁用、缺失文件、越界、超时重试、通用错误重试；真实 DB+`index_pdf`/`b_search`）；根 CUA 真实应用覆盖空、长文件名回退、PARTIAL 覆盖显示、禁用、缺失文件、越界、多页（5/6/18 条）；Web 真实空/禁用/错误/重试/缺失/越界/刷新；均断言/JSON/截图 | `ev/p2-07-states/{README.md,state-matrix.json}`；`ev/win-final/05-*..09-*`；`ev/web-e2e/{raw, screenshots}` |
| P2-08 | 已闭环 | `b_search` 支持 `cancel_event` 与 SQLite progress 超时；Win 本地独立取消按钮、10s 超时→可重试错误；Web 端点 10s 超时→`local_pdf_state=timeout/error`（外部不受影响）；50x 正常 timeout 10s 开销 +5.10ms（+1.0%）、极小 timeout 45/45 触发（p95 52.960ms，线程回收）、cancel 最大中止延迟 2.212ms；限制：timeout 在 SQL 阶段，Python 评分阶段仅检查 cancel（已记录） | `ev/p1-03-p2-10/p1-03-timeout-path-result.json`；`ev/p2-07-states/state-matrix.json`（h）；`ev/web-e2e/raw/states-error-result.json`；`tests/unit/archive_pdf/test_archive_pdf_b_search_control.py` |
| P2-09 | 已闭环 | Win 本地“刷新本地结果”按钮；CUA 实测刷新后命中保持 5 条、外部摘要未重跑；pytest 真实“打开期间新增 `index_pdf` → 点击刷新见 2 条、外部调用不变”；Web 刷新（局部 loading、防并发、失败保留旧结果）；限制：Web 刷新/重试会重跑整轮外部（无独立本地端点） | `ev/p2-07-states/p2-09-refresh.json`；`ev/win-final/` CUA 刷新；`ev/web-parity/`、`ev/web-e2e/` |
| P2-10 | 已闭环 | 同页多 `index_version` 按 `indexed_at DESC,id DESC` 取最新；哨兵 **48/48** 与真值一致（s07/s44 按新规则变化）；bench Top-20 37/37；回归测试与文档 | `ev/p1-03-p2-10/p1-03-p2-10-sentinel-result.json`、报告 §3；`tests/unit/archive_pdf/test_archive_pdf_b_search.py` |
| P3-01 | 已闭环 | D-05 口径落纸：外部结果仅应用口径；Win 实测 `管道材料` 外部 21 条/5/6 站点（csres 超时 8000ms）、`Article 1` 10 条/4/4 站点；`network.probe_targets=[127.0.0.1:9]` 时应用显示离线/探针失败而外部仍返回结果；Web 隔离环境外部 `items=0`、应用 `sites_ok=6/6` 仅应用口径；不评估外部正确性/可达性，归外部聚合专项 | `...-decisions.md` D-05；`ev/win-final/02-*、03-*`；`ev/web-e2e/`；`ev/web-parity/` |
| P3-02 | 已闭环 | D-02 决策落纸；Win/Web 两主标签“外部查询结果/本地查询结果”、站点信息为外部结果内二级页签（结果列表/站点信息）；外部/本地不合并/去重/排序/高亮；Win 测试+CUA、Web Vitest+真实浏览器 | `ev/p2-07-states/state-matrix.json`；`ev/web-parity/`；`ev/web-e2e/screenshots/02-*`；`ev/win-final/01-*..04-*` |
| P3-03 | 已闭环 | D-03 决策落纸；代码未新增快捷键；发布口径固化于本报告 §2、方案 v1.29、backlog、清单 v1.2；无快捷键冲突/焦点回归（a11y Tab 修复不新增绑定） | `...-decisions.md` D-03；本报告 §2；`ev/p2-03-i18n-a11y/a11y-keyboard.json` |
| P3-04 | 已闭环 | `_run_main` 在 `aboutToQuit` 关闭 LogHandler、`logging.shutdown()` 并移除 `_handlerList` 弱引用；5 个源运行临时环境退出 `atexit LogHandler` 错误 **0**；源运行 5 环境 atexit 0/退出 0；打包 exe CLI 退出无 atexit 异常；**2026-12-30 打包 exe GUI 正常退出补测：exit 0、atexit 0、fatal 0**；CUA UIA 的 `0x8001010d` 另见 P1-04 | `ev/p3-04-atexit/`；`ev/win-final/win-cua-report.md` §B.1；`tests/gui/test_run_main.py` |
| P3-05 | 已闭环 | 新证据复核/隐私扫描：Win 本地截图片段列遮挡；Web 截图片段列 `mask`；pytest 证据只记片段长度；不落 OCR 正文/片段/PDF 字节/凭据/真实桌面账号/临时口令；扫描与 sign-off 记录；历史证据不改 | `ev/evidence-review-signoff.md`、`ev/privacy-scan/`；`ev/win-final/*-redacted.png`；`ev/web-e2e/screenshots/*-masked.png` |
| P3-06 | 已闭环 | **2026-12-30 CUA 对 SumatraPDF/Edge 审批通过**并完成实际窗口截取/渲染确认（页 1/5、4/5）；Web Chromium 真实渲染；PDFium 回读；跨查看器矩阵/限制写入；Firefox/Acrobat 等未验证 | `ev/p1-02-p3-06-viewer.md`；`ev/win-final/18、18b、21、21b、13-*`；`ev/web-e2e/screenshots/06-*、07-*、23-*` |
| P3-07 | 已闭环 | Win 错误分类 + “重试本地检索”按钮（超时/错误；禁用/不可用无重试）；Web `local_pdf_state` timeout/error 显示错误 + 重试（真实浏览器 error/retry 证据，disabled/unavailable 不误报未命中）；旧后端兼容；外部结果不受影响；测试/文档 | `ev/p2-07-states/state-matrix.json`（h/i）；`ev/web-e2e/raw/states-error-result.json`；`ev/web-e2e/screenshots/12-*..17-*`；`ev/p2-03-i18n-a11y/` |
| P3-08 | 已闭环 | Win 本地表所有非空单元格设置 tooltip（名称/文件名/状态/页码/片段等），截断列完整值可读；pytest 证据 `p3-08-tooltips.json`；与 P2-03 主题/DPI 矩阵共同回归 | `ev/p2-03-i18n-a11y/p3-08-tooltips.json`、`README.md`；`tests/gui/test_aggregate_local_pdf.py` |
| P3-09 | 已闭环 | 拆分 `aggregate_search_tabs.py`（46 有效行）与 `aggregate_local_pdf_support.py`（94）；最终有效行 `aggregate_search.py` **386**、`aggregate_local_pdf.py` **385**（均 <400，余量 14/15）；G-010 通过；UI 回归与 CUA 通过 | `ev/p1-01-packaging/final2/gate-g010.log`（或最终门禁日志）；`docs/audits/evidence/.../p1-01-packaging/README.md`；`ev/win-final/` |

## 4. 真实验证摘要

### 4.1 Win 真实入口（CUA）

- **最终打包 exe（2026-12-30 CUA 补测成功）**：`C:\Temp\pilotstd-win-exe-final2-20261229\run\PilotStd.exe`，282,784,658 bytes，SHA256 `9253599281649b7b175468e138bbe26384eb1b38aba9f79a4d9319e534cbde4d`。CUA 打开 exe 主窗口→聚合搜索→两主标签/站点信息二级；`管道材料` 本地 5 条、`公称直径` 6 条、空词 0 条；打开首条→SumatraPDF 窗口（审批通过）初始 1/5，下一页至 **4/5** 实际渲染“3 设计条件及其内容深度…”；正常关闭对话框/主窗口，进程 **exit 0**，stderr/app 日志 atexit 0、fatal 0、无 crash。外部本轮 0/6 站点成功（离线/环境；仅应用口径）。截图 `17-exe-local-5-redacted.png`、`18b-sumatra-hgt-page1-of5.png`、`18-sumatra-hgt-page4-of5.png`、`19-exe-local-6-redacted.png`、`20-exe-empty.png`；详见 `ev/win-final/win-cua-report.md` §B.1。
- **最终代码源运行 CUA**（`a256acd4` 干净导出；数据 = final2 run 的 exe 自建 DB 副本 2 文档/11 行 + `run\library`；`env-finalcode`）：两主标签/站点信息二级；`管道材料` 外部 21 条/5/6 站点、本地 **5** 条（页 4/5/3/1/2）、覆盖率 2/2（11 页、2 完成）；打开首条→SumatraPDF 进程目标 `run\library\HG 化工\HGT 20646.4-1999 …pdf`；`公称直径` 外部 12 条/6/6、本地 **6** 条（页 4/5/1/2/3/6）；`ZZZ不存在的检索词` 外部 2 条/6/6（应用口径）、本地 **0** 条/“本地正文未命中”/打开禁用；正常关闭退出，atexit 0、fatal 1（UIA，P1-04）。截图 `14-finalcode-local-5-redacted.png`、`15-finalcode-local-6-redacted.png`、`16-finalcode-empty.png`；详见 `ev/win-final/win-cua-report.md` §B。**这是源运行，不是打包 exe 窗口**；打包 exe 与源运行的同源关系由构建提交/verify/selfcheck/CLI/DB 矩阵/启动日志佐证。
- **源码态隔离环境**（`C:\Temp\pilotstd-win-envs-20261229\env-*`，代码 `bc9d8a42`，真实 `main.py` + 真实 DB + CUA；后续 `04308ba1` 修复项由 pytest-qt/打包 DB 矩阵/最终 exe CUA 覆盖）：
  - `env-backfill30`（真实回填 30 样本库）：两主标签/外部内“结果列表/站点信息”；`管道材料` 外部 21 条/5/6 站点、本地 5 条（HG/T 20646.4-1999，页 4/5/3/1/2）、状态“现行”；覆盖率“已索引 30/30 份 PDF（619 页）·B 作业：完成 28、部分 2、跳过 0、失败 0、待处理 0、处理中 0”；新覆盖提示；刷新后保持 5 条且外部摘要未变；打开首条→SumatraPDF 进程命令行确认 `...\library\HGT 20646.4-1999 ……pdf`；退出 atexit=0、fatal=1（UIA）。
  - `env-synthetic`（合成 1 页 PDF，88 字符文件名、空元数据）：标题回退文件名、名称空、状态“现行”、第 1 页；打开→SumatraPDF 确认合成文件；移走文件后再点打开→“无法打开本地 PDF：文件不存在或不可访问 / 文件可能已被移动或删除；请确认归档状态后重试”，不启动查看器。
  - `env-empty`：0 命中、“本地正文未命中”、覆盖率 0/0（0 页）、打开禁用；外部 10 条照常。
  - `env-disabled`（临时 config `archive_pdf.search.enabled=false`）：“本地正文检索未启用”、覆盖率隐藏、无重试、打开禁用；外部 10 条/4/4 站点照常。
  - `env-outside`（DB 路径指向库根外，临时副本）：命中可见、打开被拒并显示同一失败提示，不启动查看器。
  - 语言/主题：en+暗夜黑（External results/Local results、Results/Site info、Active、英文覆盖率/提示）；zh_TW+护眼绿（外部查詢結果/本地查詢結果、結果列表/站點資訊、現行、第 4 頁）；zh_CN+经典白（默认）。均为**临时 config 改语言/主题后重启**的真实应用验证；偏好设置对话框的 UIA 读取在本次 CUA 中超时（未完成在线切换），在线切换由 pytest-qt 矩阵覆盖（3 语×4 主题×3 DPI）。
  - 5 个源运行环境退出：`atexit=0`，`0x8001010d` 各 1 条（UIA 读取触发；见 P1-04）。
- 截图：`01-two-tabs-initial.png`、`02-external-results.png`、`03-external-sites.png`、`04-local-hits-backfill30-redacted.png`、`05-synthetic-long-filename-redacted.png`、`06-missing-file-open-failed-redacted.png`、`07-empty-index.png`、`08-disabled-search.png`、`09-outside-root-open-failed-redacted.png`、`10-en-dark.png`、`11-zh-tw-green.png`、`13-pdfium-render-synthetic-page1.png`、`14-finalcode-local-5-redacted.png`、`15-finalcode-local-6-redacted.png`、`16-finalcode-empty.png`（最终代码源运行）。

### 4.2 Win pytest-qt 真实窗口矩阵（`ev/p2-07-states/`、`ev/p2-03-i18n-a11y/`）

- P2-07 状态矩阵 9/9：空索引、多页命中（页 1/2/3）、无元数据+长文件名、PARTIAL/FAILED 作业+覆盖率 SQL 对照、禁用、缺失文件、越界路径、超时重试、通用错误重试。使用真实 `Database`+`index_pdf`/`b_search` 与合成 PDF；外部仅以 `_FakeService` 隔离网络（证据 README 已注明）。
- P2-03 矩阵 36/36：zh_CN/en/zh_TW × blue/dark/green/light × 默认/`QT_SCALE_FACTOR=1.5`/`2`（DPR 实测 1.5/2，offscreen）；可见文本无原始 key；en 下状态不出现简体；超时详情在 en/zh_TW 已本地化（修复后）。
- a11y 3/3：本地命中态 strict forward Tab `input→search→main_tabbar→local_table→refresh→open→close`；外部命中态 `input→search→main_tabbar→external_sub_tabbar→result_table→close`；错误态 retry 可达；空格激活打开、真实双击打开；屏幕阅读器未测试（仅 accessibleName/UIA 可用；P1-04 说明 UIA 栈）——如实记录。
- P2-04：20 状态 × 3 语全部通过；P2-05：覆盖率标签与 SQL 对照通过；P3-08：所有非空单元格 tooltip 通过；P2-09：新索引→手动刷新 1 例通过；既有本地/GUI 15 例通过；ruff 通过。

### 4.3 Web 真实浏览器（`ev/web-e2e/`）

- 环境：`04308ba1`/工作树最终代码（`a256acd4` 仅测试差异）干净导出、真实 `web/dist`（`CI=1 VITE_SUPERUSER_USERNAME=superadmin` 构建）、本机真实 uvicorn（临时端口/临时数据）、Playwright Chromium headless；数据为**真实回填 30 样本库副本**（30 份历史 PDF/619 行；非生产）。
- 断言 **653/653 通过**（5 组真实浏览器运行）：主流程 422、错误态 70、禁用态 62、超时态 65、缺失/越界/刷新 34；覆盖登录与真实 `/login`、两主标签、站点信息二级、本地命中计数（与真实检索结果对照）、状态三语、覆盖率、刷新 loading、禁用/error/**真实 timeout**（合成慢查询变体，真实 `SearchTimeoutError`）/重试真实状态、三语/主题、缺失 PDF（404）、越界（404）、刷新后更新/空态、旧后端行为（测试）、外部隔离。
- PDF 打开：真实 Chromium PDF 查看器渲染并截图（HGT 4/5、GBT 4/6、吊车 11/15 等）；响应 200、`application/pdf`、`%PDF-`、页数/页码合法、文件 SHA 与源一致；截图均对正文/片段 `mask`。
- 外站在该环境经代理隔离（`items=0`，应用 `sites_ok` 仅应用口径）；外部正确性不评估（D-05）。
- 限制：Web 刷新/重试会重跑整轮外部（无独立本地端点）；timeout 由 SQLite progress handler 检查，合成超慢单行 LIKE 不可中断，观测到 10s 预算可超调（正常库毫秒级；Win/Web 同源限制）；`unavailable`/旧后端仅单测/Vitest；Web 语言切换走持久化偏好 `ui.language` + reload（管理员“设置→界面语言”下拉未即时生效，属既有 `SettingsView.vue` 未绑定缺陷，非 `bc9d8a42` 引入，已记录）；Web 站点信息为外部结果内联二级标签+摘要/可展开（Win 为二级页签），均满足 D-02“外部内二级”；未做真实生产/真实用户库。

### 4.4 检索与性能（`ev/p1-03-p2-10/`）

- 最终代码（含 timeout/cancel 回调）bench：37 查询 × 30x/10x/50x；候选集合与 Top-20 均 37/37；p50/p95 30x 15.572/25.021ms、10x 99.164/161.209ms、50x 492.014/769.380ms；旧窗口丢失 18.83%/73.65%/91.02%（213/1131、8330/11310、51470/56550）；旧 Top-20 平均重叠 0.9905/0.8257/0.3081 → 修复后 1.0。
- 阈值：目标 p95≤1s、上限 1.5s；全量 37 条三规模达标（50x 最大单查询 1.10s）；**50x 短词组 p95 1,083.737ms 略超 1s 目标、<1.5s 上限**，由 q13/q14 单字高命中主导；已写入阈值/监控/复评（不采用 FTS，维持 M3 条件立项）。
- timeout/cancel：50x 正常 `timeout_seconds=10` 对比无 timeout：p50 482.963→491.904ms、p95 894.526→916.913ms、平均配对开销 +5.10ms（+1.0%），命中差异 0；极小 timeout 45/45 触发（p50 11.894ms、p95 52.960ms、max 53.631ms），线程全部回收；cancel 运行中置位最大中止 2.212ms；超时/取消后 q01 正常命中。限制：timeout 仅在 SQL 阶段强制，Python 评分阶段只检查 cancel（已记录）。
- P2-10 哨兵 48/48 与真值一致，s07/s44 按预期变化；回归 20 passed。

### 4.5 历史回填（`ev/p2-06-backfill/`）

- 服务/CLI：`b_backfill.py`（398 有效行）+ `pilotstd/cli/commands/archive_pdf.py`（161）；dry-run 只读、候选口径、批次/限速、原子 state、幂等、脱敏报告、退出码 0/1/2；回填写五表（血缘/作业/尝试/页结果/文本索引），不改 PDF/原文件；失败页保留 B 语义，不重试/改判。
- 真实运行（全新临时历史库 + 真实 CLI + RapidOCR）：candidates/selected/processed=30/30/30；**28 COMPLETED + 2 PARTIAL**；619 文本行/514,226 字符；索引页 619/630（失败 3 页：S25 p5、S28 p2/p4；其余 EXEMPT）；墙钟 **1575.428s**；`integrity_check=ok`；源/库/DB 身份 SHA 30/30 不变，与 M3 基线一致；复跑 `candidates=0`、`already_indexed=30`、未新增行/未重复 OCR。
- 测试：新增 17 例；`tests/unit/archive_pdf tests/cli` 229 passed；ruff/门禁通过。
- 披露：临时实例非生产；harness 初版曾仅更新真实 `data/config.json` mtime 并生成 `.bak`，内容一致、已恢复 mtime/删 `.bak`；真实 `pilotstd.db` 未打开/修改（详见报告 §4.7 与 addendum）。
- 收口补充：UI 覆盖提示三语更新为“已处理及已回填/未回填历史不出现”；Win CUA `env-backfill30` 与 Web 真实浏览器回填库均验证回填后本地命中/打开（见 §4.1/§4.3）。

### 4.6 打包（`ev/p1-01-packaging/`）

- 最终 exe 从 `04308ba1` 干净导出构建；`verify_win_bundle` PASS、`--selfcheck` OK（15/15）、`--cli task --format json` exit 0（prompts 3 文件已进包）；run 环境为 exe 自建 DB + 注入 2 份已索引文档（首次启动前状态）。
- **DB checksum 修复与对照**：修复前 (a) source→exe FAIL、(b) exe→source FAIL、(c) 旧 M1→source PASS/→exe FAIL（frozen/source 双向不兼容，真实部署阻塞）；修复后（清单 `migration_checksums.json` + 旧冻结口径自愈）矩阵结果：**(a) 源码 04308ba1 创建 DB→新 exe PASS；(b) 新 exe 创建 DB→源码 PASS；(c) 旧 M1→新 exe PASS；(d) 旧冻结 exe（bc9d8a42 final1 run DB）→新 exe PASS（自愈 100 条，v2 57091127→427910d1、v101 c40260db→c44e1f6b，integrity ok、2 作业/11 行/3,911 字符保留）；(e) 新 exe 自建 run DB→源码 PASS**。限制：旧**跨 Python 版本**冻结 exe 创建的 DB 仍可能不被新 exe 识别（`co_code` 依赖字节码版本），需同版本 exe 打开一次自愈或重建；新 DB 统一存清单 norm，跨源码/冻结/版本一致；未在真实生产/目标实例验证。
- 环境边界：打包 exe 只在临时隔离库/DB；`--cli` 修复属于打包完整性；真实目标部署仍需按既有上线流程（备份/窗口）。

### 4.7 证据复核与隐私（P3-05）

- 新增证据目录扫描（见 `ev/privacy-scan/` 与 `ev/evidence-review-signoff.md`）：Win 截图片段列遮挡（黑块/合成内容）；Web 截图 `mask`；JSON 仅记录片段长度/计数/页号/哈希；无 OCR 正文或片段、无 PDF 字节、无凭据/临时口令/JWT、无真实桌面账号（日志摘录中账号名已替换/剔除）；p1-03 大 JSON 只含计数/lineage/页号/耗时与查询文本；p2-06 报告脱敏（文件名为样本名，无正文）；p2-07/i18n JSON 仅标签/长度/哈希；web-e2e 登录证据仅临时 `superadmin` 账号角色信息（非真实桌面账号，未含口令）。
- 历史证据（2026-12-27/28 等）不改；旧 `2026-12-28` 报告中的旧覆盖提示/旧字段描述在方案/契约中标注被新口径取代。

## 5. 残余边界与限制（如实披露）

1. **查看器可视化（2026-12-30 已补测）**：SumatraPDF 与 Edge 的 CUA 访问审批通过；实际窗口截图确认页 1/5 与第 4/5 页渲染（`win-final/18b/18`、`21b/21`）；叠加真实 Chromium 渲染与 PDFium 回读；跨查看器矩阵/限制已更新（`p1-02-p3-06-viewer.md`、`08-known-boundaries.md`）。仍待补测 Firefox/Acrobat 等其它查看器/版本；应用内查看器不做（D-01）；自动跳页不保证（D-04）。
2. **环境噪声**：CUA 读取 Qt UIA 树会触发 `Windows fatal exception: 0x8001010d`（各环境 1 条；应用继续/退出 0；P1-04 已对照定位为 UIA/COM 交互噪声，未改 Qt/COM；真实屏幕阅读器/其他 UIA 客户端未测试）。
3. **性能阈值**：50x 短词组 p95 1.0837s 略超 1s 目标（<1.5s 上限），全量 37 条 p95 769ms 达标；q13/q14 单字高命中主导；未做内存峰值/多线程/锁库专项；FTS 未采用（条件立项）；timeout 仅 SQL 阶段强制。
4. **Web 刷新/重试**：重跑整轮 aggregate（外部+本地+状态+覆盖率），可能改变外部摘要/归因；无独立本地检索端点（Win 只重跑本地）。
5. **历史回填范围**：只验证了临时 30 样本历史库（真实 CLI+OCR）；**生产/真实用户库全量回填未执行**；无自动删除回滚（按运行前备份恢复）；崩溃于单文件事务中可能留下 `PROCESSING` 需既有 B 恢复；不重试既有失败页；并发 B worker 依赖既有 job_key/状态幂等。
6. **打包/DB**：旧跨 Python 版本冻结 DB 的 legacy 兼容边界（见 §4.6）；真实目标部署/升级未执行；exe 无签名（构建现状）；`--cli` 修复与 checksum 清单为本次新增，CI 仍为 Python 3.12，本地构建 3.14.2（跨版本新 DB 用清单 norm 一致，legacy 同版本自愈）；建议 CI 增加冻结→源码 DB 对照。
7. **外部站点**：仅应用口径，不评估可达性/正确性/结果质量；探针离线与外部可用可并存（D-05）；外部正确性归外部聚合专项。
8. **P2-06 harness 披露**：曾仅更新真实 `data/config.json` mtime 并生成 `.bak`，内容一致、已恢复 mtime/删 `.bak`；真实 `pilotstd.db` 未打开；所有回填写入均在临时根。
9. **证据/旧文档**：旧 2026-12-27/28 历史证据与报告保留旧字段/旧提示文字（不篡改历史）；新口径见方案 v1.29/契约 v0.8/新证据目录。旧 `aggregate_search.py` 399 行记录已由重构后 386 行取代；旧 M2 `m2-web-result.json` 含旧 scope_hint 属历史证据。
10. **未验证**：真实生产/目标部署；真实用户库历史全量回填；真实桌面查看器内部窗口视觉（仅进程/引擎替代）；屏幕阅读器；真实外部站点正确性；长跑/高并发/内存；Windows 签名/安装器。
11. **打包 exe GUI 点击级 CUA（2026-12-30 已补测）**：`cua.getApp(PilotStd.exe)` 审批通过；完成 exe 内真实入口（启动→聚合→两主标签→本地 5/6/0→打开本地 PDF→SumatraPDF 页 1/5→4/5→正常退出 exit 0/atexit 0/fatal 0）；P3-04 的 exe GUI 正常退出已验证。早期 2026-12-29 审批超时记录保留为历史（`win-cua-report.md` §B.1）。
12. **Web 观察**：管理员“设置→界面语言”下拉未即时生效与 `<html lang>` 静态为**既有缺陷**（非本次引入）；**2026-12-30 已修复**（`SettingsView.vue` 绑定/`store`→`i18n.global.locale`/`<html lang>` 同步；真实浏览器 133/133 验证，见 `ev/2026-12-30-web-locale-live/`）；Web 真实 timeout 在合成超慢单行 LIKE 下 10s 预算可超调（正常数据毫秒级）；Win/Web 超时均为 SQL 阶段检查（保留边界）。

## 6. 验证命令与门禁

- Python 最终相关套件（15 个测试路径：`tests/unit/archive_pdf tests/cli tests/test_query_aggregate_local.py tests/gui/test_aggregate_local_pdf*.py tests/gui/test_aggregate_search_*.py tests/gui/test_aggregate_entry_closure.py tests/gui/test_aggregate_factory.py tests/gui/test_run_main.py tests/unit/test_i18n_completeness.py tests/test_migration_checksum_guard.py tests/test_desktop_packaging_contract.py tests/gui/test_base_table.py`）：**404 passed**（399.36s，2 条既有 pytest 插件警告）；迁移相关 47 passed；backfill 阶段 `tests/unit/archive_pdf tests/cli` 229 passed。
- 迁移/打包合同：`tests/test_migration_checksum_guard.py`（14 例）+ `tests/test_migrations_latest_schema.py` 等 47 passed；`tests/test_desktop_packaging_contract.py` 等 22 passed。
- Web：type-check exit 0；lint 0 errors/397 warnings（既有+改动 4 条 warning）；Vitest **184 文件/1580 tests passed**；build（`CI=1 VITE_SUPERUSER_USERNAME=superadmin`）通过（`ev/web-parity/`）；Web e2e **653/653**（`ev/web-e2e/`）。
- 门禁：`bash scripts/check_all.sh --fast --guards --ci` → **exit 0，所有检查通过**（最终门禁日志：115 条 ✅ 标记、0 FAIL；含 G-010/G-011/G-012/G-050/G-047/G-056、docs_sync_check、module_doc_mappings 等；另 `check_docs_drift.py` 0 违规、`check_g_056_doc_deadlinks.py` 0 死链）；含 G-010、G-011、G-012、G-050、G-047、G-064、docs_sync_check、module_doc_mappings 等。
- 提交前 `ruff check` 通过；`mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports` 成功（796 files）。
- 不 push、不合并。

## 7. 证据索引

见 `docs/audits/evidence/2026-12-29-win-local-hits-closure/README.md`（总索引）：`p1-01-packaging/`、`p1-02-p3-06-viewer.md`、`p1-03-p2-10/`、`p1-04-fatal-exception/`、`p2-03-i18n-a11y/`、`p2-06-backfill/`、`p2-07-states/`、`p3-04-atexit/`、`web-parity/`、`web-e2e/`、`win-final/`、`privacy-scan/`、`evidence-review-signoff.md`；**2026-12-30 新增**：`docs/audits/evidence/2026-12-30-screen-reader/`、`docs/audits/evidence/2026-12-30-web-locale-live/`、调研文档 `docs/plans/2026-12-30-archive-pdf-followup-research.md`。

## 8. 合并门禁自审

- 23/23 项状态为“已闭环”，完成标准、证据、清单回写齐备（清单 v1.2 §六）。
- 实施类提交代码/测试/证据/文档；决策类结论/理由/影响/复评写入决策记录；P2-06 已实施并归档。
- 全部证据已脱敏/复核；无 OCR 正文/片段/PDF 字节/凭据/真实账号入仓。
- 未 push/合并；待用户评审后另行决定合并与发布（发布口径见 §2）。


## 9. 2026-12-30 用户确认、补测与后续启动事项

- 用户 2026-12-30 回复确认 23/23 闭环、三项补充说明处置口径（CUA 授权为环境/人为因素；50x 短词组 p95 在 1.5s 上限内、不阻塞；补测安排），并确认“现在启动”四项、要求两项调研后确定；详见 `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md` v1.2 与清单 v1.2 §七。
- **已补测/已执行（2026-12-30）**：
  1. 打包 exe GUI 点击级 CUA：成功（`win-cua-report.md` §B.1；`17-*..21b-*`；exit 0/atexit 0/fatal 0）。
  2. SumatraPDF / Edge 实际窗口截取与渲染：成功（页 1/5、4/5；`18b/18`、`21b/21`；`p1-02-p3-06-viewer.md`）。
  3. 屏幕阅读器真实测试：Windows Narrator 真实朗读（主窗口/工具栏/对话框/输入框/主标签/本地表/刷新/打开+描述）；语音回顾截图/转录 `ev/2026-12-30-screen-reader/`；限制：静态计数/覆盖率未通过朗读、NVDA/JAWS/en/zh_TW 未测、未逐格朗读全部表格/未读片段列。
  4. Web 语言下拉即时生效 + `<html lang>` 同步：修复并真实浏览器 **133/133** 验证（`ev/2026-12-30-web-locale-live/`；本轮提交见 git log）。
- **调研结论（`docs/plans/2026-12-30-archive-pdf-followup-research.md`）**：
  1. 生产/真实用户库全量回填：**主动启动（人工/计划空闲窗口），不部署后自动执行**（当前仅 CLI；`b_worker` 只消费 PENDING/重试 job，历史未索引文件无 job；无启动/调度钩子）；给出备份→dry-run→空闲窗口→报告/续跑顺序；如需自动另立任务。
  2. 单字高频查询 FTS 启动阈值：**规模前导 ACTIVE 已索引文本行 ≥25,000 或字符 ≥20,000,000（≈50x 的 80%）**；或真实单字查询 p95 >1.0s 持续 2 个连续 7 天窗口 / 任一 >1.5s；或单字查询 ≥10%/≥50 次/日且命中页大（当前无本地 PDF 查询频率/时延埋点，需先记录）；达到阈值启动 FTS/索引优化**评估**（非自动切换）。当前 30 样本 619 行未触发；50x 合成 30,950 行已触发。
- **P3-02 补充约束（用户 2026-12-30）**：未来若必须合并展示，须带来源标签区分，不得无标识混排；本轮不合并。
- **P2-06 验收口径（用户 2026-12-30）**：空闲时段/断点续跑/自然记录/不另设抽样与阈值——实现符合（批次/限速/state/报告/失败页；空闲窗口由操作者选择）；生产回填未执行。
- **仍未完成/边界**：Firefox/Acrobat 等查看器；Narrator 限制；生产真实库回填未执行；FTS 仅阈值/评估触发未实施；UIA `0x8001010d` 仍记录（P1-04）；Web 超时预算在合成超慢单行可超调；外部站点仅应用口径。

## 10. 2026-12-30 第二轮：埋点、口径调整、遗留项定性与方案

- **用户指示**：同意补 FTS 运行期埋点（最小维度：词长/单字短词标记、时间戳、耗时、命中页/结果规模、Win/Web 来源；不记录查询原文；落盘与 `win_query_history`、`b_search` 区分；实现自定）；无障碍“保持现状”（Narrator 核心验证为准，不再追加投入）；查看器验收改为“产出 PDF 能被主流查看器正常打开即通过”，不再逐项要求 Acrobat/Firefox；UIA `0x8001010d` 与 Web 极端 timeout 超 10s 完成定性/影响范围/方案并纳入记录；以上处理、更新、归档后再统一考虑合并，此前暂不合并/发布/影响主分支。

### 10.1 FTS 运行期埋点与判定工具（D-06，已实施）

- 代码提交 `c193b9ad`：新增 `pilotstd/archive_pdf/b_search_metrics.py`（写入/校验/读回）与 `b_search_thresholds.py`（窗口汇总、来源分项、阈值判定）；`b_search.py::search_local_pdf_text` 增加 `source` 并在 Win/Web 调用点分别传 `win`/`web`；新增只读 CLI `archive-pdf-search-metrics`。
- 记录：独立 JSONL，默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`（环境变量/`--metrics-file` 覆盖）；13 字段：`schema/ts/source/query_chars/term_count/term_lengths/is_single_char/is_short_word/duration_ms/matched_pages/returned_hits/limit/outcome`。**不接收/不落盘查询原文、词面、片段、标准号、路径或用户标识**；写盘失败只告警、不影响检索；写盘耗时不计入 `duration_ms`。与 `win_query_history`（SQLite 查询历史表）和 `b_search`（运行日志）明确分离；无 schema/迁移/表/配置键/API 响应变化。
- 阈值：不改“启动 FTS/索引优化评估、非自动切换”的性质；操作化补充：规模 25,000 行/20,000,000 字符；单字时延 p95>1,000ms 连续两个 7 天窗口（各≥20 样本）或任意>1,500ms；频率占比≥10%（总检索≥20）或≥50 次/日，且成功单字命中页 p95≥1,000 页（样本≥20）、总检索/命中页样本各≥20；时延含全部 outcome，命中页仅 ok。**1,000 页为新增操作化门槛**，需按真实分布评审、调整须记录；`--window-days` 非 7 天为探索性。
- 验证：新增核心测试 24 项（8 埋点 + 10 阈值 + 6 CLI）+ 既有 Web API/Win GUI 来源集成 2 项；定向套件 **310 passed**（最终提交复跑）；`check_all.sh --fast --guards --ci` 通过；ruff 通过、mypy 仅既有第三方 stub 告警。真实 Web/Win 3 条记录 + 真实 CLI 未触发；合成连续窗口 p95=1,200ms 触发、合成 25,001 行规模触发且 DB 只读 SHA 不变；隐私扫描 PASS。证据 `docs/audits/evidence/2026-12-30-fts-telemetry/`；分析 §3、research §B.5。
- 边界：真实 7 天数据/真实生产规模尚未积累；FTS 未实施；打包 exe 尚未含新埋点/CLI（合并前要求则从最终提交重建复验）；无自动轮转/清理；同步 fsync 位于请求路径；timeout 仅作 outcome/耗时记录，无独立告警。

### 10.2 无障碍：保持现状（D-07）

- 按用户 2026-12-30 第二轮明确：当前覆盖满足定位与需要，以 Windows Narrator 核心界面验证为准，**不再追加投入**。Narrator 真实朗读证据 `docs/audits/evidence/2026-12-30-screen-reader/`、pytest-qt a11y 3/3 保留；限制（静态计数/覆盖率未通过朗读、NVDA/JAWS/en/zh_TW 未测等）改为已接受边界，不再作为待办。真实用户/屏幕阅读器如出现明确功能受阻再另立专项。

### 10.3 查看器口径（D-08）

- 按用户 2026-12-30 调整：**主流查看器能正常打开产出 PDF 即通过**；不再要求 Acrobat/Firefox 等逐一测试，后续明确兼容问题再处理。既有 Chromium、SumatraPDF、Edge 实际打开/渲染与 PDFium 回读满足新口径；Firefox/Acrobat 从残余/待办中移除。不变：不做应用内查看器（D-01）、不保证自动跳页（D-04）；不声称逐一验证所有查看器/版本。

### 10.4 UIA `0x8001010d`（D-09）

- **定性**：外部 UIA 客户端读取 Qt 可访问性树时的间歇性工具/环境交互输出（`RPC_E_CANTCALLOUT_ININPUTSYNCCALL`；Qt/COM 源码根因未定位）；非业务代码路径缺陷。2026-12-29 对照：空闲/仅窗口枚举 0、读树后 1（两轮，退出码 0）；2026-12-30 打包 exe CUA/Narrator 后 app.log 与 CUA stderr 计数 0（间歇/时序相关，不能称已修复）。
- **影响**：日志干扰排障/验收，可能由某些 UIA 客户端/时序触发；Windows Qt 适用、Web 不适用；已观察无崩溃/退出码/数据/功能影响，Narrator 核心验证通过；未做其他客户端矩阵（按 D-07 不追加）。
- **处置**：接受并文档化；保留 faulthandler 与真实日志、不屏蔽、不改 Qt/COM；排障/验收区分该日志与真实崩溃；真实功能影响、无外部 UIA 工具出现、频率升高或用户报告时另立专项（Qt/PyQt6 升级、COM/UIA 预热/可访问性桥接评估）。证据 `docs/audits/evidence/2026-12-30-legacy-items/`；分析 §1。**不阻塞合并。**

### 10.5 Web 极端场景 timeout 超 10s 预算（D-10）

- **定性**：协作式 SQL 阶段 10s 预算在极端超大单行 LIKE 下不可硬保证（progress handler 在 VM 检查点之间不可中断；Python 评分阶段只检查 `cancel_event`）；不是结果/权限/数据缺陷，非本轮埋点引入。Win/Web 共用 `search_local_pdf_text` 与 10s 常量，同源限制；合成变体仅 Web 实测。
- **影响/证据**：合成 5×600MB 非命中行、约 3.15GB 下，进程内 18.68s、浏览器端到端 41.9–47.2s；正常 30-PDF 约 1.7–6.4ms（limit=20）；HTTP 200 timeout 状态、重试/三语/外部独立性 65/65 通过，无错误命中/外部丢失。归档未拆分端到端与进程内差值原因，两者均超 10s。
- **处置**：本轮接受为已知边界；不调 10s、不改 timeout 语义、不自动重试风暴；新增 outcome/实际耗时埋点供真实观察；真实 timeout/长延迟/代理超时/用户反馈时另立硬化工作包（SQLite 外部 interrupt 看门狗评估、Python 阶段截止、超长行保护、必要时调用方硬截止；FTS 仅性能优化）。**未实现硬截止**；证据同上；分析 §2。

### 10.6 合并口径与状态

- 以上各项已处理、更新并归档；**合并仍暂缓**，由用户评审后统一决定；本轮未 push、未合并、未发布、未部署、未写生产库/真实配置；`D:\PilotStd` 主工作区本轮未写入（此前同步的 7 份计划文档仍在主工作区，未在本轮更新）。
- 23/23 项闭环记录保持；本轮增量（D-06..D-10）随分支评审；D-09/D-10 为已登记已知边界与处置方案，不要求以代码消除作为合并前提（用户如另定要求则另议）。合并前如要求打包 exe 含新埋点/CLI，需从最终提交重建并复验。
- 仍未完成/边界：生产/真实用户库回填未执行（结论为主动启动）；FTS 未实施、真实 7 天数据/真实生产规模未积累；打包 exe 尚未含新功能；Web `document.title` 静态中文（既有、范围外）；`npm run test:native` 既有失败（非四件套）；UIA/timeout 为已登记已知边界（未代码消除）；查看器不再逐项测试；无障碍保持现状；无自动轮转/清理；无独立 timeout 告警。
