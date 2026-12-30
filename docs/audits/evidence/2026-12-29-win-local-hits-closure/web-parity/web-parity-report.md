# Web 聚合搜索双端对等实施与验证报告

- 日期：2026-12-29（含同日二次追加）；任务：共享任务 `task-4`（Web 实施协作者 `web-parity`）
- 工作树：`D:\PilotStd-wt\archive-pdf-model`；分支 `feat/archive-pdf-model`；基线 `bfc97e18`
- 覆盖需求：
  1. **P3-02** 信息架构：主标签「外部查询结果 / 本地查询结果」；站点信息为外部结果内二级信息；不合并/不排序/不高亮；
  2. **P2-04** 本地命中状态列三语本地化（raw 中文/英文键 → `aggregate_search.status.*`，未知回显 raw）；
  3. **P2-09** 刷新本地结果（局部 loading、防并发、失败降级）；
  4. **P2-05** 本地索引覆盖率/B 作业摘要（`stats.local_pdf_coverage`）；
  5. **P3-07 / P2-08** 本地检索状态展示与重试（`stats.local_pdf_state`：ok / disabled / unavailable / timeout / error）；
  6. **P2-06** 本地覆盖提示口径更新（已处理及已回填文件；未回填历史文件不出现），三语。
- 性质：Web 前端实施 + 自动化/构建/静态门禁验证。**未做真实浏览器/CUA**（由 root 负责真实浏览器验证）；**未改后端/API/Win**；**未 commit/push**；**未提交 dist 构建产物**（`web/dist` 被 `.gitignore` 忽略）。
- 证据目录：`docs/audits/evidence/2026-12-29-win-local-hits-closure/web-parity/`（脱敏：无正文、无凭据、无真实库路径）。
- 结论：**Web 端上述各项均实施完成；四件套与相关门禁通过**；保留的跨端差异/后端支持候选见 §9，不影响本任务验收。

## 1. 已查阅文档与依据

- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`：D-02（P3-02 主标签/站点信息二级/不合并排序高亮）
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`：P2-04、P2-05、P2-06、P2-08、P2-09、P3-02、P3-07 完成标准
- `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/win-agg-report.md`：Win 现状与口径
- `docs/reference/ui-components.md`、`docs/reference/ui-system.md`：标签页/按钮/令牌约束（Tabs 采用 `FavoritesView.vue` 同款 PrimeVue `Tabs/TabList/Tab/Panels/Panel`；刷新/重试用 secondary `AppButton`；样式全部走设计令牌）
- 后端当前契约（root 已实现，仅阅读未修改）：
  - `docker/api/query_aggregate.py`：`_local_pdf_result` 返回 `local_pdf_hits` + `stats.local_pdf_state`；`stats.local_pdf_coverage`；`AggregateResponse`/`AggregateStats` 契约
  - `pilotstd/archive_pdf/b_coverage.py`：覆盖率口径；`pilotstd/core/status.py`：状态字典；`pilotstd/ui/pages/aggregate_search_semantics.py`：`raw_status_text`
  - `tests/test_query_aggregate_local.py`：`local_pdf_state` 各状态断言（ok/disabled/timeout/error）
- P2-06 提示口径：按 lead 2026-12-29 追加指令的三语精确文案更新（root 同步 Win 同 key）。

## 2. 改动文件

修改（12）：

| 文件 | 变更 |
|---|---|
| `web/src/views/AggregateSearchView.vue` | 双主标签调度；`SearchMode = search \| refresh`；`refreshing` 局部加载态与并发保护；透传 `localState` / `localCoverage`；外部渲染拆到子组件；有效行 398 → **265** |
| `web/src/components/AggregateLocalPdfHits.vue` | 标题跟随新三语 key；状态列本地化（`localStatusText`）；刷新按钮；**本地检索状态区**（disabled/unavailable/timeout/error）+ 重试按钮；覆盖率摘要；样式走令牌 |
| `web/src/components/AggregateSitesStatus.vue` | 增加「站点信息」二级小标签（`aggregate_search.view_sites`）；保留 N/M 摘要、失败摘要、可展开脱敏错误与 partial 提示 |
| `web/src/locales/zh-CN.json` / `zh-TW.json` / `en.json` | 新增 `view_external` / `view_local` / `view_results` / `view_sites` / `local.refresh` / `local.retry` / `local.disabled` / `local.unavailable` / `local.timeout` / `local.search_failed` / `local.coverage_summary` / `external_empty_local`；`local.title` 改「本地查询结果 / 本地查詢結果 / Local results」；`local.scope_hint` 改为 P2-06 新口径；既有 key 保留，三语键集一致（3 × 1509） |
| `web/src/types/api.ts` | 新增 `LocalPdfCoverage` / `LocalPdfCoverageJobs`、`LocalPdfState` / `LocalPdfStateStatus`；`AggregateStats.local_pdf_coverage?`、`local_pdf_state?`、`local_pdf_hits?`；`LocalPdfHit.status` 注释更新 |
| `web/src/utils/stdStatus.ts` | 新增 `localStatusKey(raw)`：历史中文值/英文键（大小写不敏感）→ 状态键；未知/空返回 null；与后端 `core.status` 对齐 |
| `web/src/views/AggregateSearchView.localPdfHits.test.ts` | 适配双主标签后的本地命中集成测试（4 例）+ P2-06 提示断言 |
| `web/src/components/AggregateLocalPdfHits.test.ts` | 扩到 14 例：标题/状态三语映射/刷新/覆盖率/无 coverage + P2-06 提示 |
| `web/src/components/AggregateSitesStatus.test.ts` | 增「站点信息 / Site info / 站點資訊」断言 |
| `web/src/utils/stdStatus.test.ts` | 增 `localStatusKey` 中文/英文/别名/未知/空值用例 |

新增（5）：

| 文件 | 作用 |
|---|---|
| `web/src/components/AggregateExternalResults.vue` | 外部查询结果主标签内容：摘要 + 合并/分组切换 + 结果列表 + 站点信息二级区 + 外部空态/本地命中提示；拆出以守 G-010 |
| `web/src/views/AggregateSearchView.tabs.test.ts` | 双主标签、站点信息二级归属、旧后端、外部空态与本地命中提示、三语（8 例） |
| `web/src/views/AggregateSearchView.refresh.test.ts` | 刷新本地结果：成功/加载并发/失败降级/409/刷新后新搜索/旧后端（6 例） |
| `web/src/views/AggregateSearchView.localState.test.ts` | **P3-07/P2-08** 本地状态集成：timeout/error 重试、disabled、unavailable、旧后端兼容、外部不受影响、en 三语（7 例） |
| `web/src/components/AggregateLocalPdfHits.state.test.ts` | **P3-07/P2-08** 组件状态：旧 state/ok、timeout、error（含 settings_invalid）、disabled、unavailable、未知状态兜底、重试 loading/inert、en/zh-TW（9 例） |

完整 diff：`web-parity.diff`；文件清单：`changed-files.txt`；有效行：`effective-lines.txt`。

## 3. UI 信息架构（P3-02）

- **主标签只有两个**（PrimeVue Tabs，非 lazy，仅 2 面板；切换保留外部视图模式/状态）：
  - **外部查询结果**（`aggregate_search.view_external`）：外部摘要 + 「合并列表 / 按站点分组」切换（既有 `AppSelectButton`）+ 结果列表（既有卡片/分组、排序理由、下载能力、收藏/下载动作全部保留）。
  - **本地查询结果**（`aggregate_search.view_local`，命中数 >0 时带计数角标）：`AggregateLocalPdfHits`（标题、条数、覆盖范围提示、覆盖率摘要、状态区/命中列表、0 命中说明、刷新按钮、重试按钮）。
- **站点信息是外部结果内的二级信息**：不是主标签；外部面板内以 `AggregateSitesStatus` 的「站点信息」小标签 + `N / M 站点成功` 摘要 + 失败站点摘要 + 可展开逐站脱敏错误呈现；本地面板不含站点信息。测试显式断言 `[role="tablist"]` 只有两类结果、不含「站点信息」。
- **外部与本地不合并/不统一排序/不高亮**：本地面板内无 `.agg-item`/`.agg-rank-reason`；外部面板内无 `.agg-local-item`；同一标准号可在两个主标签各出现一次（有意口径），测试覆盖。
- **空状态语义保持**：`AggregateEmptyState` 仍只在「外部与本地都无命中」时显示（`!items.length && !localHitsCount`），reason 仍只表示外部站点归因；外部无结果但本地有命中的中间态：不显示「没有结果」空状态，外部面板显示 `external_empty_local` 提示（「本地查询结果有 {n} 条命中」）+「本地查询结果」按钮一键切到本地主标签。
- **旧后端降级**：响应无 `local_pdf_hits` 数组时只渲染「外部查询结果」一个主标签；不渲染本地命中/刷新/覆盖率/状态，不误标本地能力；外部结果与空状态不变。新后端返回 `local_pdf_hits: []` 时本地主标签仍出现（0 命中或非 ok 状态均在此展示），只是不显示计数角标。

## 4. P2-04 本地状态列三语本地化

- 映射实现：`web/src/utils/stdStatus.ts` 的 `localStatusKey(raw)`；组件 `AggregateLocalPdfHits.localStatusText(raw)` 再取 `aggregate_search.status.*`。
- 口径与 Win `raw_status_text` 对齐：
  - 中文历史值：`现行→active`、`即将实施→upcoming`、`未生效→upcoming`、`废止/已废止→withdrawn`、`被代替→superseded`、`作废→voided`、`过期→expired`、`待确认→pending`、`未知→unknown`；
  - 英文键：`active/upcoming/withdrawn/superseded/voided/expired/pending/unknown`，大小写不敏感（`Active`/`WITHDRAWN` 可映射），首尾空白剥离；
  - 未知 raw：**原样回显**（不猜测）；
  - 空值：显示 `aggregate_search.status.unknown`（中文「未知」/ 繁體「未知」/ en `Unknown`）——与 Win 对齐，**有意改变**旧 Web「空则隐藏标签」行为；旧测试已同步更新；
  - 示例：en 下 `现行` → `Active`、`废止` → `Withdrawn`；zh-TW 下 `现行` → `現行`、`废止` → `已廢止`。
- 三语测试：组件级全量 raw 值 en、英文键/未知/空值 en、zh-TW、以及页面级 en/zh-TW 断言。

## 5. P2-09 刷新本地结果

- 入口：本地结果区标题行右侧 `AppButton`（`icon=pi-refresh`，label `aggregate_search.local.refresh` = 刷新本地结果 / 重新整理本機結果 / Refresh local results）；0 命中时也常驻；旧后端无本地标签故无入口。
- 交互：按钮 emit `refresh` → `AggregateSearchView.onRefreshLocal()` → `runSearch('refresh')`：
  - 保留当前主标签与旧结果，仅刷新按钮 `loading`/禁用（aria-busy），不显示整页骨架屏；
  - 同时禁用搜索框与搜索按钮；`loading || refreshing` 时 `runSearch` 拒绝重入，重复点击/回车不产生并发请求；
  - 成功后替换为新响应：新索引命中可见、覆盖率摘要更新、仍停留本地主标签；
  - 非 409 失败：toast `aggregate_search.search_failed` + 保留旧结果/当前标签（失败降级），按钮恢复可用，可再次刷新；409：进入未启用内联提示并清空结果（既有语义）；路由切换取消返回 null：忽略；
  - 刷新完成后发起新搜索：回到「外部查询结果」并进入整页加载态。
- **代价（当前后端限制）**：当前后端没有本地独立检索端点（只有 `GET /api/query/aggregate` 含本地命中/状态/覆盖率，以及 `GET /api/query/local-pdf/{lineage_id}` 仅打开 PDF）。Web 的刷新/重试**只能重跑聚合搜索**：会同时重新查询外部站点、重新获取下载能力/收藏状态、重算覆盖率；外部摘要/失败站点/partial 归因可能变化。Win 的刷新/重试只重跑本地检索线程，不发起外部网络（见 §9）。

## 6. P2-05 覆盖率 / B 作业摘要

- 契约：`GET /api/query/aggregate` → `stats.local_pdf_coverage` 可选对象 `{total_active_pdfs, indexed_active_pdfs, unindexed_active_pdfs, indexed_pages, indexed_chars, jobs:{pending,processing,completed,partial,skipped,failed}}`；DB 不可用/异常为 `null`。
- 展示：本地结果区静态覆盖提示之后一行 `.agg-local-coverage`，与 Win 相同 key `aggregate_search.local.coverage_summary` 与三语文案：
  - zh-CN：`已索引 3/10 份 PDF（42 页） · B 作业：完成 5、部分 1、跳过 1、失败 1、待处理 1、处理中 2`
  - zh-TW：`已索引 3/10 份 PDF（42 頁） · B 作業：完成 5、部分 1、跳過 1、失敗 1、待處理 1、處理中 2`
  - en：`Indexed 3/10 PDFs (42 pages) · B jobs: completed 5, partial 1, skipped 1, failed 1, pending 1, processing 2`
- 兼容/健壮性：
  - 旧后端无 `local_pdf_coverage`、或值为 `null`（DB 异常）：**隐藏该行**，保留静态覆盖范围提示；不谎报 0 覆盖率（测试覆盖）；
  - `jobs` 部分键缺失按 0 兜底；0 命中时覆盖率仍显示；
  - 非 ok 状态下（disabled/timeout/error 且 DB 可用）覆盖率仍显示；unavailable（DB 未就绪，coverage 为 null）则隐藏，静态提示仍在；
  - coverage 只在本地结果面板内展示，不进入外部结果/主标签摘要。
- 类型：`LocalPdfCoverage` / `LocalPdfCoverageJobs`、`AggregateStats.local_pdf_coverage?`；测试三语 + 0 命中 + 缺失 job 键 + 无 coverage/`null`。

## 7. P3-07 / P2-08 本地检索状态与重试

- 契约：`stats.local_pdf_state = { status: "ok"|"disabled"|"unavailable"|"timeout"|"error", error: "local_search_timeout"|"local_search_failed"|"local_search_settings_invalid"|"" }`；非 ok 时 `local_pdf_hits` 仍为 `[]`，外部结果照常。旧后端无该字段。
- 类型：`LocalPdfState` / `LocalPdfStateStatus`（status 放宽为 `string` 以兼容未来新增）；`AggregateStats.local_pdf_state?: LocalPdfState | null`。
- 组件（`AggregateLocalPdfHits.vue`）消费 `state`，按状态渲染 `.agg-local-state`（`role="status"`，`data-state`/`data-error` 保留机器码供排查）：

| state.status | 展示 | 重试按钮 | 「本地正文未命中」 |
|---|---|---|---|
| 缺失 / null / 空 status / `ok` | 正常命中列表或 0 命中说明 | 无（标题行刷新入口照旧） | ok 且 0 命中时显示；缺失时按旧兼容显示 |
| `disabled` | `aggregate_search.local.disabled`：「本地正文检索未启用 / 本地正文檢索未啟用 / Local full-text search is disabled」 | **无** | **不显示** |
| `unavailable` | `aggregate_search.local.unavailable`：「本地正文检索不可用（本机数据库未就绪）/ … / Local full-text search is unavailable (local database not ready)」 | **无** | **不显示** |
| `timeout` | `aggregate_search.local.timeout`：「本地正文检索超时，请缩小检索范围或稍后重试 / 本地正文檢索逾時… / Local full-text search timed out; narrow the query or try again later」 | **有**「重试本地检索 / 重試本機檢索 / Retry local search」 | **不显示** |
| `error`（含 `local_search_failed`、`local_search_settings_invalid`） | `aggregate_search.local.search_failed`：「本地正文检索失败 / 本地正文檢索失敗 / Local full-text search failed」+ 红色边框 | **有**重试按钮 | **不显示** |
| 未知非 ok 状态 | 按错误态兜底（`local.search_failed`） | **有** | **不显示** |

- 重试机制：重试按钮 emit 既有 `refresh` → 父级 `runSearch('refresh')`（与 P2-09 刷新共用：局部 loading、按钮 loading/inert、搜索禁用、防并发、保留当前标签/旧状态直到新响应、失败降级/409 语义一致）。重试成功后按新 state 渲染：`ok` + 命中 → 命中列表；`ok` + 0 命中 → 「本地正文未命中」；仍非 ok → 对应状态提示。
- 外部结果不受影响：本地 timeout/error/disabled/unavailable 时，外部 `items`、站点失败摘要、partial 提示、空态逻辑仍按外部响应正常渲染；本地状态只在本地主标签内显示，不写入外部结果、不参与外部合并/排序。
- disabled/unavailable 不提供重试按钮（与 lead 要求「timeout/error 给重试」一致），但标题行「刷新本地结果」仍在（用户可手动重跑）；不会自动重试/循环请求。
- 旧后端/上一版新后端兼容：
  - 旧后端（无 `local_pdf_hits`、无 `local_pdf_state`）：仅外部主标签，无本地状态/空态/刷新；
  - 上一版新后端（有 `local_pdf_hits`、无 `local_pdf_state`）：按既有命中/0 命中空态处理，无状态提示。
- 测试：`AggregateLocalPdfHits.state.test.ts` 9 例 + `AggregateSearchView.localState.test.ts` 7 例（共 16 例），覆盖状态展示、重试、并发保护、旧后端兼容、外部不受影响、en/zh-TW 三语。

## 8. P2-06 覆盖提示口径（三语）

`aggregate_search.local.scope_hint` 更新为：

- zh-CN：`本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中`
- zh-TW：`本地正文檢索涵蓋已處理及已回填檔案；未回填的歷史檔案不會出現在結果中`
- en：`Local full-text search covers processed and backfilled files; unbackfilled historical files are not included.`

- 旧提示字面量（含测试断言/组件注释）已全部检索并同步更新：`AggregateLocalPdfHits.test.ts`、`AggregateLocalPdfHits.state.test.ts`、`AggregateSearchView.localPdfHits.test.ts`、`AggregateSearchView.tabs.test.ts`、`AggregateSearchView.localState.test.ts`、`AggregateLocalPdfHits.vue` 注释。
- 静态提示在本地结果区常驻（有命中/0 命中/非 ok 状态/无 coverage 均显示），与覆盖率摘要（动态、可缺失）互补；Win 侧 root 同步同 key。
- 报告/证据中旧提示描述已更新（本文件不再使用旧文案作为当前文案）。
- **历史文档说明**：`docs/plans/2026-12-27-*`、`docs/onboarding/27-implementation-log.md` 及残余清单中仍保留旧提示/“历史文件未索引”字样，属于当时基线/历史快照与残余项描述（非当前 UI 文案），本次未改写历史记录；当前 Web 实现/测试/证据已全部使用新口径。清单回写由 lead/root 统一处理。

## 9. 与 Win 的差异 / 限制 / 需要 backend 的项

| 项 | Win | Web（本次） | 结论/限制 |
|---|---|---|---|
| 主标签 | 外部查询结果 / 本地查询结果；外部内嵌「结果列表 / 站点信息」二级页签 | 外部查询结果 / 本地查询结果；外部内保留合并/分组 + 「站点信息」二级小标签/摘要/可展开 | 主标签与站点信息层级一致；Web 外部视图无需拆分「结果列表」二级页签（合并/分组仍是既有外部视图切换），站点信息不进入主标签列表 |
| 本地标题 | 本地查询结果 | 本地查询结果（三语） | 对齐 |
| 状态本地化 | `raw_status_text`（中文/英文键，空→未知，未知回显 raw） | 同口径；`localStatusKey` + `aggregate_search.status.*` | 对齐；英文键大小写不敏感为 Web 额外健壮处理 |
| 刷新 | 仅重跑本地检索线程，不触发外部网络 | 重跑 `GET /api/query/aggregate`（外部 + 本地 + 状态 + 覆盖率）；局部 loading、防并发、失败保留旧结果 | **差异/限制**：Web 无本地独立检索端点，刷新会重新查询外部；若要求不触发外部，需要后端新增本地检索端点 |
| 本地状态/重试（P3-07/P2-08） | 本地独立线程；失败显示错误+重试；disabled/unavailable 独立状态 | 消费 `stats.local_pdf_state`：disabled/unavailable 明确说明；timeout/error 明确错误+重试；未知非 ok 按错误兜底；不误显示未命中 | 状态展示对齐；**重试走聚合重跑**（会触发外部）；`error` 使用通用「本地正文检索失败」文案，`local_search_settings_invalid` 不单独文案（机器码保留在 `data-error`）；disabled/unavailable 仅标题行刷新可手动重跑，无专用重试按钮（按 lead 要求） |
| local_pdf_state 缺失兼容 | Win 独立本地模块始终有本地状态 | 旧后端无 state 时按既有命中/空态兼容；无法区分旧后端本地失败与 0 命中 | 无法避免的旧契约限制；新后端已解决 |
| 覆盖率 | 本地面板单独覆盖率标签；无数据隐藏 | 本地面板摘要行；无 coverage/null 隐藏；静态提示保留 | 对齐（同一 `coverage_summary` 文案/key） |
| 外部结果 | 外部原样，不合并/排序/高亮 | 外部代码拆到 `AggregateExternalResults`，查询/排序/分组/动作/能力/排序理由/空态均不变；原有 29 例外部测试断言不改通过 | 对齐；本地非 ok 状态只出现在本地标签，外部空态仍按外部响应（不变） |
| 空状态 | 外部标签内空态独立于本地 | 外部与本地都无命中才显示全局 `AggregateEmptyState`（保持既有 Web 语义）；外部无结果但本地有命中时显示本地命中数提示+切换 | 语义保持；本地非 ok 时本地不显示「未命中」，外部空态仍按外部结果 |

**需要 backend 支持的候选（未在本任务实施）**：
1. 本地独立检索端点（与 `local_pdf_hits` + `local_pdf_state` + `local_pdf_coverage` 同构），用于 Web 刷新/重试不触发外部查询，并支持不重开页面/不重查外部的本地恢复；
2. 可选：`local_search_settings_invalid` 的更具体用户文案/错误分类（当前 Web 通用 `search_failed` + `data-error` 机器码）；
3. 可选：本地错误详情字段（当前只有机器码，无脱敏详情文本）。

## 10. 验证结果（最终代码版本，四件套 + 门禁）

均在 `web/` 下执行；日志见证据目录。

| 命令 | 结果 | 证据 |
|---|---|---|
| `npm run type-check` | **exit 0**（`vue-tsc -p tsconfig.app.json --noEmit` 无错误） | `web-type-check.log` |
| `npm run lint` | **exit 0**；**0 errors / 397 warnings**（warning 级存量为主；本次改动/新增文件仅 4 条 warning：`AggregateExternalResults.vue` 1 条类型函数参数 no-unused-vars + `AggregateSearchView.refresh.test.ts` 2 条 + `AggregateSearchView.localState.test.ts` 1 条 deferred resolver 参数 no-unused-vars，与既有测试同模式；无新增 error） | `web-lint.log` |
| `npx vitest run`（全量） | **exit 0**；**184 files / 1580 tests passed**；耗时 149.51s（最终代码版本，含 P2-06 提示更新） | `web-test.log` |
| `CI=1 VITE_SUPERUSER_USERNAME=superadmin npm run build` | **exit 0**；`built in 4.58s`；`web/dist` 被忽略未提交；仅既有 `AppCard` lightningcss `:deep` 警告（非本次改动） | `web-build.log` |
| 聚合/状态相关定向测试（11 文件） | **89 passed**：`AggregateSearchView.test.ts` 20、`.actions` 1、`.granularity` 8、`.localPdfHits` 4、`.refresh` 6、`.tabs` 8、`.localState` 7、`AggregateLocalPdfHits.test.ts` 14、`AggregateLocalPdfHits.state.test.ts` 9、`AggregateSitesStatus.test.ts` 6、`stdStatus.test.ts` 6（其中 P3-07/P2-08 新增 16 例；P2-06 提示断言已同步） | 见 `web-test.log` |

门禁（全仓脚本）：

| 门禁 | 结果 | 证据 |
|---|---|---|
| G-010 代码规模 | **PASS**（All files within size limits）；本次文件有效行均 ≤400：`AggregateSearchView.vue` 265（原 398）、`AggregateExternalResults.vue` 282、`AggregateLocalPdfHits.vue` 280、`AggregateSitesStatus.vue` 134、`stdStatus.ts` 66、`api.ts` 304、各测试 64–311 | `gate-g010.log`、`effective-lines.txt` |
| G-040 i18n 硬编码 | **PASS**（新增违规 0；`stdStatus.ts` 中历史中文状态值逐行 `// i18n-allow` 标注为数据契约值） | `gate-g040.log` |
| G-055 设计令牌 | **PASS**（A=0，B/C 未超基线；初版 2 处 margin 字面量已改为结构布局） | `gate-g055.log` |
| G-027 `defineOptions` | **PASS** | `gate-g027.log` |
| i18n key 计数 | **PASS**；三语各 40 顶层 / **1509** 叶 key，一致；`aggregate_search` 71 key | `gate-i18n-key-count.log` |
| G-064 意图注释（辅助） | 全仓 `exit 1`（49 处），**`web/src` 违规 0**；49 处均为非 Web（Python/Win 等，属其他协作者/既有项，不在本次写范围）。本次为 Web 新增 guard 补了 why 注释，未新增 Web 违规 | `gate-g064.log`（快照，非本任务必需四件套） |

- 未做：真实浏览器/CUA 验证（root 负责）；多主题/缩放/无障碍专项；后端 API 契约测试（本任务未改后端，root 已补 Python 测试）。
- 证据脱敏：测试 fixture 仅用合成标准号/片段；无真实正文/凭据/真实库路径。`web-test.log` 为全量测试输出（无敏感信息）。

## 11. 自审

- 红线：未改生产/后端/API/Win；未使用 `noqa`/skip/`continue-on-error` 掩盖失败；未打印/写入凭据；未 push/commit；无未验证结论（差异均标注）。
- 不变量：外部结果语义/排序/空态/409/取消/能力回退保持；外部与本地不合并/不排序/不高亮；旧后端不误标本地能力；非 ok 本地状态不误显示为「本地正文未命中」；空状态仅在双无命中时显示；G-010 文件规模受控（主视图从 398 降至 265 有效行）。
- 测试：新增/更新断言覆盖双主标签、站点信息二级归属、三语标签/状态、刷新（成功/加载/并发/失败/409/旧后端）、覆盖率（有/无/0 命中/三语）、**本地状态（ok/disabled/unavailable/timeout/error/未知/重试/旧后端/外部不受影响）**、P2-06 新提示三语；既有外部测试断言不改通过。
- 文档/证据：本报告 + 日志 + diff + 有效行清单已归档；共享任务 `task-4` 完成回写。
- 未越界：本次改动仅 Web 文件与证据目录；工作区中其他 `pilotstd/**`、`tests/**`、`docker/**` 改动为 root/其他协作者并行工作，未触碰、未覆盖。
