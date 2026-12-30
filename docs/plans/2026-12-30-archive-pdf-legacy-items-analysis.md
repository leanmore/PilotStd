# 归档 PDF 本地检索：运行期埋点、两个长期遗留项定性与处置方案（2026-12-30）

- 状态：**已实施/已归档（2026-12-30）**；代码提交 `feat/archive-pdf-model` @ `c193b9ad`，文档/证据随后提交。**未 push、未合并、未部署、未写真实库/配置/生产；合并仍暂缓，待用户统一评审决定。**
- 依据：用户 2026-12-30 第二轮指示（FTS 埋点；无障碍保持现状；查看器口径调整；UIA/Web timeout 两项定性与方案；全部处理并归档后再考虑合并）。
- 范围：① 本地 PDF 检索运行期埋点与阈值判定实现；② UIA `0x8001010d`；③ Web 极端合成 timeout 超 10s 预算。决策记录见 `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md` v1.3（D-06、D-09、D-10 等）；证据见 `docs/audits/evidence/2026-12-30-fts-telemetry/`、`docs/audits/evidence/2026-12-30-legacy-items/`。

## 0. 结论摘要

| 项 | 定性 | 影响范围 | 本轮处置 | 后续触发 |
|---|---|---|---|---|
| 运行期埋点/FTS 阈值 | 已实现最小维度脱敏埋点 + 只读汇总/判定 | Win/Web 本地检索；默认 `data_dir/metrics`；不涉及 schema/API 字段 | JSONL 追加 + `archive-pdf-search-metrics` CLI；合成与真实路径验证；未自动切换 FTS | 真实运行积累 7 天窗口数据后按阈值评估 |
| UIA `0x8001010d` | 外部 UIA 客户端读取 Qt 可访问性树时的**间歇性工具/环境交互输出**；未定位到 Qt/COM 源码；非业务代码路径缺陷 | 日志出现 faulthandler 栈；已观察无崩溃/退出码异常/数据影响；真实 Narrator 运行与 2026-12-30 CUA 补测日志为 0；不能保证不复现 | 接受并文档化；不屏蔽日志、不改 Qt/COM；验收/排障指南区分；保留后续专项 | 真实用户/屏幕阅读器报告功能影响、非 UIA 工具场景出现或频率升高 |
| Web timeout 超预算 | **协作式 SQL 阶段 10s 预算在超大单行 LIKE 下不可硬保证** | 极端合成 5×600MB 行：进程内 18.68s、浏览器端到端 41.9–47.2s；正常 30-PDF 约 1.7–6.4ms（limit=20）；无错误命中/外部不受影响；Win 共用同源限制 | 接受为已知边界；新增 outcome/耗时埋点；不调预算、不改语义；给出硬化路线 | 真实 `timeout` 记录、单字 p95 条件触发、用户报告长延迟或代理/客户端超时 |

**两项遗留项没有被本轮代码“消除”**：本轮按用户要求完成了定性、影响范围、处置建议与记录；是否实施硬化/升级是后续独立工作包，需由真实影响或用户决定触发。

## 1. UIA `Windows fatal exception: code 0x8001010d`

### 1.1 已观察事实（证据）

证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-04-fatal-exception/`（`README.md`、`fatal-exception-evidence.json`、`log-excerpt.txt`）；`docs/audits/evidence/2026-12-30-legacy-items/legacy-items-evidence.json`。

- 2026-12-29 两轮源码运行对照（临时实例）：
  - 首轮：启动后 18s 无 CUA → 0 条；随后读取 Qt 窗口 UIA 树 → 1 条 fatal；应用继续运行、UIA 树成功返回、退出码 0。
  - 第二轮：启动后 16s 无 CUA → 0 条；仅 `listApps/getApp/getWindows` → 0 条；随后 `getAccessibilityTree` → 1 条；退出码 0。
- 错误码 `0x8001010d` = `RPC_E_CANTCALLOUT_ININPUTSYNCCALL`（输入同步调用期间不允许出站 COM 调用）；公开资料将其与 Qt 可访问性/UI Automation 与 COM 的交互关联（见归档 JSON references）。未在 PyQt6/Qt/COM 源码层继续定位。
- 2026-12-30 后续（只读计数，未重跑对照）：打包 exe GUI 点击级 CUA 补测与 Windows Narrator 真实测试后，临时运行根 `run/logs/app.log` 中 `Windows fatal exception` 为 **0**；exe CUA 补测 stderr 为 **0**；打包 exe CUA stderr 为 **0**。这支持“间歇/依赖时序与客户端”，不支持“已修复”。
- 真实 Windows Narrator 于 2026-12-30 成功朗读核心控件（`docs/audits/evidence/2026-12-30-screen-reader/`）；这证明 Narrator 在本次场景可用，但不是全部 UIA 客户端/版本的保证。

### 1.2 定性

- **性质**：目前证据最支持的定性是“**外部 UIA 客户端读取 Qt 可访问性树时，Qt-UIA-COM 交互产生的间歇性环境/工具交互输出**”，由 Python faulthandler 将线程栈写入日志；它不是本地检索/打开 PDF/归档/DB 业务代码路径的已知缺陷，也不是已确认的进程崩溃。精确的 COM 调用栈与 Qt 内部根因**未定位**，因此不能宣称“完全排除 Qt/驱动/客户端缺陷”。
- **触发条件**：仅在**主动读取 UIA 可访问性树**时观察到（2026-12-29 两次）；空闲、仅窗口枚举未出现（同两轮）；2026-12-30 的真实 CUA/ Narrator 运行日志未出现，说明并非每次读取必现。无外部 UIA 工具时未观察到。
- **影响范围**：
  - 主要影响：日志出现 `Windows fatal exception` 栈，可能干扰排障、验收自动化或用户对“崩溃”的判断；外部 UIA 客户端（屏幕阅读器/自动化工具）可能在不同版本/时序下触发。
  - 已观察功能影响：**无**——应用继续运行、UIA 树仍可读、退出码 0；未观察到本地命中、打开 PDF、DB、归档数据异常；2026-12-30 Narrator 核心控件朗读通过。
  - 平台：Windows 桌面 Qt 应用；Web（浏览器）不经过 Qt/UIA，不适用。
  - 不确定性：不能排除某些 UIA 客户端/系统版本下更严重（卡顿、朗读失败或客户端崩溃）；未做此类矩阵测试，且用户已明确无障碍“保持现状”，不再追加投入。
- **是否合并阻塞**：不阻塞。已有隔离复现、影响评估与处置；作为已知边界保留。

### 1.3 处理方案 / 处置建议

**本轮选择（已执行）：接受并文档化，不修改 Qt/COM、不屏蔽日志。**

1. 在已知边界、排障/验收指南与证据说明中登记：遇到 `Windows fatal exception: code 0x8001010d` 时，先确认应用是否仍在运行、退出码、UIA/业务功能是否正常、是否由外部 UIA 工具读取树触发；不要仅凭该行判定应用崩溃或数据损坏，也不要因此掩盖真实崩溃日志。
2. **保留** faulthandler 与真实异常日志，不做日志过滤/抑制；不通过升级/降级依赖“静默处理”。
3. 保留真实 Narrator 核心控件验证作为无障碍基线；按用户指示不再追加 NVDA/JAWS/多语言矩阵等投入。
4. 归因证据只写已观察事实和边界；不把“未复现”写成“已修复”。

**若未来触发（另立专项，不在本轮合并门禁内）**：按以下顺序评估，先定位再改：

- 复现：记录 Windows 版本、PyQt6/Qt 版本、UIA 客户端/版本与操作序列，尽量取得更完整调用栈；优先在真实 Narrator 与触发过的 CUA 场景复现。
- 候选措施（需评估）：Qt/PyQt6 升级或补丁；COM apartment/UI 线程初始化或 UIA 预热时机；可访问性桥接/插件禁用对照（注意会损失无障碍，不可默认采用）；必要时改用受支持的 UI 自动化客户端路径。
- 验收：命名场景下不出现该 fatal（或明确记录不具功能影响的可接受边界）；Narrator 核心朗读不回退；退出码/数据/日志正常；无新增无障碍缺陷。
- 复评触发：真实用户/屏幕阅读器报告朗读受阻、卡顿、应用退出；**没有外部 UIA 工具**时日志出现；相同场景频率升高；或应用出现实际功能/数据影响。

## 2. Web 真实 timeout 在极端合成场景下可能超出 10s 预算

### 2.1 已观察事实（证据）

证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/web-e2e/`（`README.md` §5、`raw/states-timeout-result.json`、`data/timeout-prep.json`、`data/ground-truth.json`、`scripts/prep_timeout.py.txt`）；汇总见 `docs/audits/evidence/2026-12-30-legacy-items/legacy-items-evidence.json`。

- 触发变体：5 行不命中「管道材料」的文本前置 600MB ASCII 填充，DB 副本约 3.15GB；`indexed_chars` 放大到 3,146,242,226；页面/文件数仍 619/30；正常 30-PDF 库约 1.7–6.4ms（limit=20）。
- 进程内直接调用真实 `search_local_pdf_text(timeout_seconds=10.0)`：抛出 `SearchTimeoutError`，实际 `elapsed_s=18.68`。
- 真实浏览器经真实 uvicorn：3 次 timeout 态请求 `client_wait_s` = **47.2 / 42.2 / 41.9s**；HTTP 200、`stats.local_pdf_state={status:"timeout",error:"local_search_timeout"}`、`local_pdf_hits=0`；外部聚合摘要未被阻断（6/6 站点成功、items=0，仅应用口径）；65/65 timeout 组断言通过（含三语、重试、loading/disabled/旧提示保留）。
- 归档 API 的 `elapsed_ms`（约 5.1s）是**外部聚合**耗时，不代表本地检索完成时间；浏览器等待还包含外部聚合与本地超时超调。归档证据未进一步拆分进程内 18.68s 与端到端 41.9–47.2s 的差值来源（可能包含外部聚合、运行环境、缓存/调度差异），不能把差值全部归因于本地检索；但两者均超过 10s，足以确认预算可超调。

### 2.2 机制分析

- `docker/api/query_aggregate.py::_local_pdf_result` 先做外部聚合，再调用 `search_local_pdf_text(..., timeout_seconds=LOCAL_PDF_SEARCH_TIMEOUT_SECONDS)`（10.0s）；`SearchTimeoutError` 映射为 `local_pdf_state=timeout`，外部结果保留。
- `pilotstd/archive_pdf/b_search.py` 的 `_iter_search_rows` 通过 SQLite `set_progress_handler` 每 1000 个 VM 指令检查取消/截止时间；`timeout_seconds` 仅在 SQL 执行阶段检查。单条超大文本行的 `LIKE` 可能在两个检查点之间长时间占用 SQLite，因此 10s 不是硬墙钟保证。
- Python 评分/片段阶段只检查 `cancel_event`，不检查 `timeout_seconds`；代码未实现外部强制中断或硬截止。
- Win 与 Web 共用 `search_local_pdf_text`，`pilotstd/ui/pages/aggregate_local_pdf.py` 同样使用 `LOCAL_SEARCH_TIMEOUT_SECONDS=10.0`；**同源限制**，但本合成变体只对 Web 实测。

### 2.3 定性

- **性质**：**协作式 SQL 阶段超时预算在极端大行文本下的精度边界 / 未实现硬截止**。属于性能与请求延迟边界，不是结果正确性、权限或数据完整性缺陷；不是本轮埋点引入（既有实现）。
- **触发条件**：极端合成或异常大的单行文本使单次 `LIKE` 超过检查间隔/预算；正常 30-PDF 数据不触发。真实生产若出现异常大页/异常文本行、极慢存储或负载争用，可能放大延迟，需以真实数据观察，不能假设生产一定有/没有此类行。
- **影响范围**：
  - 极端场景下请求实际墙钟可大幅超预算（本证据 18.68s 进程内；41.9–47.2s 浏览器等待）；占用服务端工作线程/DB 更久，用户等待变长；若客户端/代理超时短于实际耗时，可能出现客户端侧网络错误（归档证据未触发，状态/重试语义正确）。
  - 已观察无错误命中、无脏数据、无外部结果丢失；超时映射、三语文案、重试、loading/disabled、外部独立性均通过；65/65 timeout 断言通过。
  - Win 同样只做 SQL 阶段检查；若未来在 Win 触发，本地检索可能晚于 10s 返回超时提示。Web 刷新/重试会重跑外部（既有口径）。
  - 不构成 FTS 启动依据本身；新增 outcome/耗时埋点可观察真实 timeout 及耗时，单字硬上限条件可触发 FTS/索引评估。

### 2.4 处理方案 / 处置建议

**本轮选择（已执行）：接受为已知边界 + 观测补齐，不做硬截止改造。**

1. 记录为已知边界；不加大或减小 10s 预算、不改变 timeout 映射与重试语义、不自动重试风暴；不宣称“10s 硬上限”。
2. 新增埋点记录 `outcome=timeout`（及 `error/cancelled`）与实际 `duration_ms`、来源；`archive-pdf-search-metrics` 输出 `summary.windows.current.stats.outcomes` 与 `duration_ms`/`single_char` 分布；单字查询任意 >1.5s（含 timeout 耗时）触发 FTS/索引优化评估。**本轮未新增独立超时告警或自动降级**；如后续需要，另立监控项。
3. 真实发生 timeout/长延迟时，先看 `archive-pdf-search-metrics` 的窗口 outcome/耗时与来源，保留请求/DB 时间线；结合是否超大行/慢存储判断。
4. 不把“无数据可复现”当作“生产不会发生”；生产/真实库尚未执行此极端测试，作为未验证边界保留。

**若后续触发（另立硬化工作包）**——建议按风险/成本分阶段评估，而不是直接引入复杂架构：

1. **低成本/低风险先评估**：
   - 在 Python 评分/片段阶段增加截止检查（仍需解决 SQL 不可中断的根本问题；可作为补充）。
   - 评估 SQLite 外部 `connection.interrupt()` 看门狗（独立线程/定时器）能否可靠中止超大行扫描；需要验证不误伤并发连接、不泄漏句柄、abort 后连接可复用；仅作为候选，不预先假定有效。
   - 对极端超长文本行设置索引/检索保护（如拒绝/截断/分块或标记异常页）；这会影响召回/索引语义，必须先定义产品规则并评估真实页大小分布。
2. **硬保证方案**：
   - 调用方级硬截止：Web 在独立线程/进程执行本地检索并在墙钟预算到达时返回 timeout；对不可安全终止的线程，需要可靠的中断/隔离（进程可终止，但引入启动/序列化成本）；必须处理后台清理、连接关闭、并发限制与重试幂等。
   - 将本地检索与外部聚合的预算/并发关系显式化（例如并行或剩余预算），避免总请求时间失控；不能因此阻断外部结果。
3. **索引层优化**：FTS/其他索引可能降低平均延迟，但不能自动保证超大单行 tokenization/扫描的硬截止；应与上述超时控制一起评估，且按 §3 阈值/评估触发，不自动切换。
4. **验收建议**：合成 5×600MB 非命中行场景下，HTTP 在既定墙钟预算 + 明确容差内返回 `timeout` 状态（具体容差在专项定义）；外部结果/站点摘要不受影响；三语/重试/loading 语义保持；正常 30-PDF 检索无明显回退；无连接/线程/临时文件泄漏；不得以“进度回调已存在”作为硬保证。

**复评触发**：真实用户/日志出现 `outcome=timeout`（尤其非合成数据）；`archive-pdf-search-metrics` 的单字 p95 连续两个 7 天窗口 >1.0s 或任意单字 >1.5s；Web 代理/客户端出现超时或连接中断；用户报告明显长延迟；或规模/FTS 评估启动时同步评估超时控制。

## 3. 本轮实施：运行期埋点与阈值判定

### 3.1 用户要求与实现选择

用户要求：为“单字高频查询 FTS 启动阈值”补运行期埋点，使频率/时延阈值可实际判定、记录落盘；最小维度：查询词特征（词长、单字/短词标记，**不记录查询词原文**）、时间戳、检索耗时、命中页数/结果规模、检索来源（Windows 本地/Web）；落盘位置与 `win_query_history`、`b_search` 等明确区分；实现方式自定。

实现（`c193b9ad`）：

- 新增 `pilotstd/archive_pdf/b_search_metrics.py`：写入/读回；新增 `b_search_thresholds.py`：窗口汇总与阈值判定（纯计算）。
- 写入点：`pilotstd/archive_pdf/b_search.py::search_local_pdf_text` 在 `source` 为 `win`/`web` 时记录；Win 面板 `aggregate_local_pdf.py` 传 `source="win"`；Web `docker/api/query_aggregate.py::_local_pdf_result` 传 `source="web"`。不传 `source` 的测试/基准不记录。
- 不新增 schema/表/迁移/配置键/API 响应字段；不改变检索结果与超时语义；记录不进入 `duration_ms`。
- 运行期写入为**同步 best-effort**：进程内锁串行追加 → `flush` + `os.fsync`；失败仅 `logger.warning` 并返回 False，不影响检索（已有测试覆盖）。
- 测试统一用 `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE` 重定向到临时目录，确保不写仓库/真实指标。

### 3.2 落盘、字段与隐私

- 默认路径：`host_paths.current().data_dir / "metrics" / "local_pdf_search_metrics.jsonl"`；Docker `./data:/app/data` 持久化；Win 便携版由既有 `host_paths` 决定。可用环境变量 `PILOTSTD_LOCAL_PDF_SEARCH_METRICS_FILE`（或 CLI `--metrics-file`）覆盖。
- 与既有数据区分：`win_query_history` 是 SQLite 中的有效性/名称查询历史表（不是本地全文检索，无耗时）；`b_search` 仅运行日志/异常；本指标是独立 JSONL，不写业务表、不写检索日志。
- 每条记录字段（13 个）：`schema`、`ts`（带偏移 ISO 秒级，查询发起时刻）、`source`（`win`/`web`）、`query_chars`（去首尾空白后的字符数）、`term_count`、`term_lengths`（各词长度，不存词面）、`is_single_char`、`is_short_word`、`duration_ms`（检索实际耗时，含 SQL/评分/片段；不含写指标）、`matched_pages`（有效命中页数，ok 时整数，非 ok 为 null）、`returned_hits`（实际返回条数，非 ok 为 0）、`limit`（实际生效上限，1–50）、`outcome`（`ok`/`timeout`/`cancelled`/`error`）。
- 隐私：**记录函数不接收查询原文/词面/片段/标准号/路径/用户标识**，只接收整数词长和计数；日志不回显坏行内容；证据扫描确认无原文/片段/路径。这不是“匿名用户统计”，也不是遥测上报，只写本地文件。
- 单字/短词定义沿用既有口径：`_query_terms` 按空白拆分去重、最多 8 词；单字=整条查询仅 1 个词且长度 1；短词=任一词长度 <3（M3 回退口径）。混合短词（如“管道 设计条件”）记短词但不记单字。

### 3.3 阈值操作化定义（使“可判定”）

保持 research §B.3 的四项阈值性质（达到阈值启动**评估**，非自动切换 FTS），并补齐原“命中页数大”的可计算定义与样本门槛：

1. **规模前导（OR）**：ACTIVE 且 `text_index.current_sha256 == lineage.current_sha256` 的文本索引行 **≥25,000**，或字符 **≥20,000,000**。与 `b_backfill` 统计口径一致（任意 `index_version`）；重复版本行也计入，属偏保守的提前触发，不会误称已做 FTS。可从 DB 只读计算。
2. **真实时延**：默认 7 天滚动窗口（当前 `[now-7d, now]`，上一 `[now-14d, now-7d)`，不重叠）。
   - 单字时延 p95 **>1,000ms（严格大于）** 且当前窗口样本 **≥20**，并且上一窗口也满足同样条件；
   - 或当前窗口任意单字查询耗时 **>1,500ms**（无样本门槛，含 timeout/cancel/error 的实际耗时）。
   - 时延样本包含全部 outcome；p95 用 nearest-rank（升序第 `ceil(0.95*n)` 个），保留 3 位小数。
3. **频率优先级**：在**当前窗口**同时满足高频与“命中页数大”：
   - 高频：单字查询占比 **≥10%** 且当前窗口全部检索 **≥20** 条，**或** 单字查询 **≥50 次/日**（`单字条数 / window_days ≥ 50`）；
   - 命中页数大：成功单字查询的命中页数 p95 **≥1,000 页**，且有效命中页样本 **≥20**；
   - 还要求当前窗口全部检索 ≥20 且成功命中页样本 ≥20（频率可判定）。占比/日均包含全部 outcome；命中页只取 outcome=ok。
   - **“1,000 页”是本轮为使“命中页数大”可判定而新增的操作化门槛**：P1-03 30x 单字命中页 196–337、10x 1,960–3,370、50x 9,800–16,850；1,000 处于 30x 之上、10x 下沿附近。该数值不是原 research 的自然常数，后续应按真实分布评审；任何调整必须写入记录，不静默更改。
4. **窗口参数**：CLI 默认 7 天（既定阈值口径）；`--window-days` 仅作探索性分析，改变窗口会改变样本与“连续窗口”含义，**不能作为既定 7 天阈值的等价结论**。
5. **来源合计**：阈值按指标文件内全部记录（Win + Web 合计）计算；`summary.by_source` 给出 win/web 分项供分析，不分别触发。若实际部署把两端指标写在同一文件，合计口径避免因拆分来源而漏判；如未来需按来源分别设阈值，应先明确并另写记录。
6. 任一条件触发 → `triggered=true`、`recommendation=start_fts_evaluation`、列出 `reasons`；否则 `continue_observing`。不可判定原因写入 `notes`（如 `insufficient_single_char_samples_for_p95`、`insufficient_frequency_sample_or_hit_data`、`scale_unavailable`/`db_not_found`/`db_unavailable`），不把小样本或 0 记录当作“已评估为不需要 FTS”。
7. **复评时机（用户 2026-12-30 合并批准时明确）**：生产真实库首次全量回填完成后，按真实命中页分布复评 1,000 页门槛；真实数据首次接近时延阈值时，先确认是正常检索变慢还是 `timeout`/`error`/`cancel` 等长耗时样本抬高 p95，后者先查根因再决定是否启动 FTS 评估；任何调整显式写入记录。真实 7 天数据未积累前，阈值体系为“可用但未验证”，不得引用为“生产已评估为不需要 FTS”；JSONL append-only 增长属预期，不作为程序异常。

### 3.4 CLI 与报告

```powershell
# 默认读取宿主 data_dir/metrics 与默认应用库（只读规模）
python -m pilotstd.cli.commands archive-pdf-search-metrics --format text
# 指定文件/库与 JSON 输出
python -m pilotstd.cli.commands archive-pdf-search-metrics `
  --metrics-file <local_pdf_search_metrics.jsonl> --db <pilotstd.db> --format json
```

- 只读：不建库、不迁移、不写业务表、不创建指标文件、不自动切换 FTS。退出码 0=报告生成（含未触发/DB 规模不可用）；1=参数错误（如 `--window-days < 1`）、指标文件解码/读取失败或执行失败。
- 报告（`schema_version=1`, `kind=archive-pdf-search-metrics`）含 `metrics`（`file_present/records_valid/records_invalid`）、`summary`（当前/上一窗口、总览与 Win/Web 来源分项、分布）、`assessment`（规模/时延/频率条件、`triggered`、`reasons`、`recommendation`、`notes`、`scale.unavailable_reason`）。不包含指标路径、DB 路径、查询原文或片段。
- 缺 DB/缺归档表：`scale.available=false` + 原因，仍可对频率/时延给报告；缺指标文件：`file_present=false`，仅规模可触发。坏行跳过并计数；编码/读取失败退出 1。
- 已知限制：指标 append-only，无自动轮转/清理；同步 fsync 在请求路径增加毫秒级开销（不进 `duration_ms`）；`timeout` 仅作为 outcome/耗时被记录和汇总，未新增独立告警；打包 exe 尚未包含本轮功能，发布前需从最终提交重建/复验；真实 7 天数据尚未积累。

### 3.5 验证

- 证据：`docs/audits/evidence/2026-12-30-fts-telemetry/`（真实 Web/Win 3 条记录、真实 CLI 未触发、合成连续窗口 p95 触发、合成 25,001 行规模触发、指标/CLI 输出隐私扫描 PASS、DB 只读 SHA 不变）。
- 自动化：新增 24 项核心测试（8 埋点 + 10 阈值 + 6 CLI）；并在既有 Web API/Win GUI 测试中新增 2 项来源校验用例（共新增 26 项）。定向套件（`tests/unit/archive_pdf`、`tests/cli`、`tests/test_query_aggregate_local.py`、3 个 `test_aggregate_local_pdf*.py`）**310 passed**（最终提交代码复跑，日志见证据目录）；代码提交前 `check_all.sh --fast --guards --ci` 通过；ruff 通过；mypy 新模块无新增（仅既有第三方 stub 告警）。
- 未做：真实 7 天窗口数据、真实生产库规模、FTS 实施、时间序列告警/自动评估调度、指标轮转；不把本轮验证当成生产阈值已触发/未触发的证据。

## 4. 记录映射与合并口径

- 用户 2026-12-30 第二轮四类指示：
  - 埋点（§3）→ D-06、清单 v1.3 §八、research §B.5、实现日志/测试基线、证据 `2026-12-30-fts-telemetry/`。
  - 无障碍保持现状 → D-07；不再追加 NVDA/JAWS/多语言等投入；Narrator 验证为基线，边界保留（见 `08-known-boundaries.md` 2026-12-30 第二节）。
  - 查看器口径 → D-08：**只要产出的 PDF 能被主流查看器正常打开即通过；不再要求逐一测试 Acrobat/Firefox 等**；后续明确兼容问题再处理。既有 Chromium/SumatraPDF/Edge 与 PDFium 证据满足新口径；Firefox/Acrobat 不再列为待办/残余。原“查看器未逐项测试”边界由新口径取代。
  - 两项遗留项（§1/§2）→ D-09、D-10；证据 `2026-12-30-legacy-items/`。
- 合并：**仍暂缓**。按用户指示，以上各项已处理、更新并归档后才提交统一考虑；本轮未 push/合并/发布/部署/写生产；`D:\PilotStd` 主工作区未写入（此前已同步的 7 份计划文档仍在主工作区，未在本轮更新）。是否合并、发布由用户评审决定。
- 相关文件：决策 v1.3、清单 v1.3、收口报告 v1.3、方案 v1.31、research §B.5、`08-known-boundaries.md`、`27-implementation-log.md`、`docs/testing/testing-baseline.md`、`docs/architecture.md`、契约 v0.8 附注、backlog、证据 README/签核。

## 5. 参考

- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`
- `docs/plans/2026-12-30-archive-pdf-followup-research.md`
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-04-fatal-exception/`
- `docs/audits/evidence/2026-12-29-win-local-hits-closure/web-e2e/`
- `docs/audits/evidence/2026-12-30-fts-telemetry/`
- `docs/audits/evidence/2026-12-30-legacy-items/`
- Microsoft COM error codes: `https://learn.microsoft.com/windows/win32/com/com-error-codes-3`（错误码释义；已归档于 p1-04 JSON references）
- `pilotstd/archive_pdf/b_search.py`、`b_search_metrics.py`、`b_search_thresholds.py`；`docker/api/query_aggregate.py`；`pilotstd/ui/pages/aggregate_local_pdf.py`；`pilotstd/cli/commands/archive_pdf.py`
