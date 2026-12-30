# 两个长期遗留项 · 证据复核（2026-12-30）

- 对象：① UIA `Windows fatal exception: code 0x8001010d`；② Web 真实 timeout 在极端合成场景下可能超出 10s 预算。
- 方案/定性：`docs/plans/2026-12-30-archive-pdf-legacy-items-analysis.md`；决策记录 v1.3 D-09/D-10；边界 `docs/onboarding/08-known-boundaries.md`。
- 方式：只读复核既有 2026-12-29 归档证据 + 2026-12-30 后续日志计数；**未重跑 3.15GB 合成慢查询、未重跑 CUA/Narrator**。数据汇总见 [legacy-items-evidence.json](legacy-items-evidence.json)；组合隐私扫描见 `../2026-12-30-fts-telemetry/privacy-scan.json`（PASS）。
- 结论：两项均完成**定性 + 影响范围 + 处置方案/建议**；仍保留为已知边界，不由本轮代码消除；未 push/合并/部署、未写生产库。

## 1. UIA `0x8001010d`

- 归档证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/p1-04-fatal-exception/`（README、JSON、日志摘录）。
- 对照结果（2026-12-29，源码运行临时实例）：
  - 首轮：启动后 18s 无 CUA → 0 条；随后读取 UIA 可访问性树 → 1 条；应用继续运行，退出码 0。
  - 第二轮：16s 无 CUA → 0；仅 `getApp`/`getWindows` → 0；`getAccessibilityTree` → 1；退出码 0。
- 错误码 `0x8001010d` = `RPC_E_CANTCALLOUT_ININPUTSYNCCALL`（输入同步调用期间不允许出站 COM 调用）；与 Qt 可访问性/UIA COM 交互相关的公开资料一致，但未做 Qt/COM 源码级定位。
- 2026-12-30 后续只读日志计数（临时运行根，未入仓）：
  - 打包 exe CUA 补测/Microsoft Narrator 运行后的 `run/logs/app.log`：`Windows fatal exception` 计数 **0**。
  - exe CUA 补测 stderr：**0**；打包 exe CUA stderr：**0**。
- 定性：外部 UIA 客户端读取 Qt 可访问性树时触发的间歇性工具/环境交互输出；已观察结果无功能阻断、无退出码异常、UIA 树仍可用、未观察到 DB/本地命中/打开 PDF 影响；**不能据 2026-12-29 两次触发推断每次 UIA 读取必现，也不能据 2026-12-30 未出现断言问题已修复**。
- 处置：本轮接受并文档化；不修改 Qt/COM、不屏蔽日志；验收/排障指南区分该日志与真实崩溃。复评触发：真实用户/屏幕阅读器报告卡顿/崩溃/朗读受阻、无外部 UIA 工具时出现、频率升高或出现功能影响；届时另立 PyQt6/Qt 升级、COM apartment/UIA 预热或可访问性桥接专项评估。

## 2. Web 真实 timeout 超 10s 预算

- 归档证据：`docs/audits/evidence/2026-12-29-win-local-hits-closure/web-e2e/`（README §5、`raw/states-timeout-result.json`、`data/timeout-prep.json`、`data/ground-truth.json`、`scripts/prep_timeout.py.txt`）。
- 合成变体：5 行不命中「管道材料」的 600MB 文本前置填充，DB 副本约 3.15GB；`indexed_chars` 被放大至 3,146,242,226；页面/文件数仍 619/30。
- 实测：
  - 进程内直接调用真实 `search_local_pdf_text(timeout_seconds=10.0)`：`SearchTimeoutError`，`elapsed_s=18.68`。
  - 真实浏览器经真实 uvicorn 发起聚合请求：3 次 timeout 态请求 HTTP 200，`client_wait_s` 分别为 **47.2 / 42.2 / 41.9s**；`stats.local_pdf_state={status:"timeout",error:"local_search_timeout"}`、`local_pdf_hits=0`；外部站点摘要保留（6/6 站点成功、items=0，仅应用口径）。
  - 正常 30-PDF 库 `limit=20` 的真值计时范围 1.7–6.4ms（归档 README 概括 3–6ms）。
- 机制：10s 预算由 SQLite progress handler 在 VM 指令检查点检查；单条超大行的 `LIKE` 可在检查点之间长时间不返回；Python 评分阶段只检查 `cancel_event`，不检查 `timeout_seconds`。因此 10s 是**协作式 SQL 阶段预算**，不是端到端墙钟硬上限。
- 影响：极端合成/超大单行文本下请求延迟可显著超出预算（用户等待、连接占用；若前置代理/客户端超时更短，可能出现客户端侧网络错误，归档证据未触发该情况）；已观察结果无错误命中/无外部结果丢失；超时状态、重试、三语文案、外部独立性均正确。Win 与 Web 共用 `search_local_pdf_text` 与 10s 常量，同源限制；Win 未用此合成库实测。
- 处置：本轮接受为已知边界并记录；不调大/调小 10s、不改超时语义、不自动重试风暴。新增运行期埋点已记录 `outcome=timeout` 与实际 `duration_ms`（Web/Win 来源），可用 `archive-pdf-search-metrics` 的 outcome/时延分布观察真实发生；对单字查询的 `>1500ms` 硬上限触发 FTS/索引评估。后续若出现真实 timeout/长延迟，按遗留项分析 §2 的硬化路线（外部中断/硬截止、Python 阶段截止检查、单行/分块保护、Web 端预算与并发、验收口径）另立工作包。
- 说明：归档证据未拆分浏览器 `client_wait_s`（41.9–47.2s）与进程内 18.68s 的差值来源（含外部聚合约 5.1s、运行环境与缓存差异）；两者均显著超过 10s，不影响“预算可超调”的结论，但精确差值原因未经独立定位。

## 3. 限制

- 本次为只读证据复核，不构成新的复现实验；没有修改任何代码来消除两项问题（新增埋点为观测/处置支撑）。
- UIA 未测试 NVDA/JAWS、其它屏幕阅读器版本或 Qt/COM 内部栈；Narrator 已真实朗读通过，但仅本机中文环境。
- timeout 仅在合成 5×600MB 非命中文本行下触发；未测真实超大页、并发、多 worker、代理超时、长时间资源占用；未实现硬截止。
- 未 push/合并/部署；无生产数据/真实配置/真实用户库访问。
