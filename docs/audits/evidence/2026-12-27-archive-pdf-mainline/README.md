# 归档 PDF 双层索引 · 主线推进证据（M1–M4）

- 任务包：`docs/plans/2026-12-27-archive-pdf-mainline-task-package.md`（v1.3，M3+M4 合并里程碑完成、M1–M4 收口）
- 基线：`e516c7ee`（M1 起）→ `a3fec5e3`（M1/M2）→ `3a496ad2`（M2）→ `c669bdaf`（M3）→ `eca0bd19`（M4 完成，`feat/archive-pdf-model`）；关联方案 v1.26、契约 v0.7
- 说明：本目录为 M1–M4 的阶段报告、脱敏 JSON、日志摘录与截图。证据不落 OCR 正文/片段/PDF 字节；样本文档不在仓库。
- 主线总报告：`mainline-report.md`（M1–M4 汇总、里程碑、证据索引、残余与未 push 声明）。

## M1 · Win 端真实入口验证（2026-12-28，方案 A）

- 范围：开发机隔离临时 worktree 中真实 `main.py` GUI；启动 → 扫描 → GUI 归档 → B 入队 → worker → DB/index 终态；本地检索/打开 PDF 归 M2 Web。
- 结果：**通过**；S08/S12 两份冻结样本归档 2、跳过 0；2/2 `COMPLETED/B/INDEXED`、attempt=1；索引 11 行/3,911 字符；目标 SHA 与冻结一致；CUA 全程使用，未降级；等待终态后关闭，无残留 PENDING/PROCESSING。
- 聚合搜索：窗口/工具栏按钮/工具菜单存在；只有“合并结果/站点明细”，无本地命中区/打开 PDF 回调；未发现键盘快捷键绑定（输入框 Enter 仅触发外部搜索）。
- 缺口：Win 本地命中区/打开 PDF 回调 → `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期，不计 M1 失败）；关闭不停止 B worker → 并入 M4。
- 产物：`m1/m1-win-entry-report.md`、`m1/m1-win-entry-result.json`、`m1/m1-log-excerpt.txt`、`m1/screenshots/`。
- 版本：M1 规格 v1.0→v1.1；方案 v1.22→v1.23；任务包 v1.0→v1.1；契约 v0.6 不变。

## M2 · Web 构建产物验证

- 范围：开发机隔离临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（`a3fec5e3`）；本机 `uvicorn docker.app:app --host 127.0.0.1 --port 18765` 挂载真实 `web/dist`；Playwright 1.62.0 + Chromium `channel="chromium"`（headless）真实登录 → `/aggregate` → 本地正文命中 → 打开本地 PDF；**不是 Docker/目标 Web 部署验证**。
- 构建：type-check / lint（0 errors / 393 既有 warnings）/ test（180 文件 1547 例）/ build 全通过。**关键发现**：既有 dist 与无 VITE env 构建一致，PROD 下因缺 `VITE_SUPERUSER_USERNAME` 白屏（G-028）；按 CI Docker 构建口径 `CI=1 VITE_SUPERUSER_USERNAME=superadmin` 重建后验证。最终 dist 树哈希 `3cc744b5…`（89 文件 / 2,750,575 字节；`index.html` SHA `aa8b906e…`）；既有 dist 哈希 `8906e75e…`（备份于 `%TEMP%\m2-dist-preexisting`，不提交）。
- 数据：M1 临时库只读复制（M1 DB SHA 不变 `76903f0d…`），库复制到临时 `m2-library`；重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行。索引 11 行 / 3,911 字符；2 条作业仍 `COMPLETED/B/INDEXED`。
- 结果：**通过（59/59 断言）**。真实登录 `superadmin`/`admin`/`must_change_password=false`；查询 `管道材料` 5 条（S08）、`公称直径` 6 条（S12）、`ZZZ不存在的检索词` 0 条空态；本地命中区/计数/页码/链接/空态均符合。点击打开本地 PDF：新标签 URL 含 `#page=4`、无下载；浏览器响应 200/`application/pdf`/`inline`/`no-store`；同 context 原始请求 S08 114,268 字节 SHA `c1e75b03…`、S12 156,766 字节 SHA `968c4749…`，与冻结原件一致。查看器渲染以本地临时截图（含正文、不提交）确认 4/5 页。
- 边界：uvicorn 进程出站用黑洞代理隔离，外部站点返回 0 项（`sites_ok=6/6` 为应用口径，不评估外部可达性/正确性）；浏览器仅阻断 1 个 Google Fonts 请求（回退字体）；未验证 Docker、HTTPS/反代/子路径、目标部署、Win、通知、历史回填等。健康 `version=unknown`、`schema_version=101`。
- 产物：`m2/m2-web-report.md`、`m2/m2-build-result.json`、`m2/m2-web-result.json`、`m2/m2-log-excerpt.txt`、`m2/m2-web-e2e.py.txt`、`m2/screenshots/`（登录页；本地命中区/空态截图预先仅隐藏 `.agg-local-snippet`）。
- 版本：M2 规格 v1.0→v1.1；方案 v1.23→v1.24（§5.9）；任务包 v1.1→v1.2；契约 v0.6 不变。

## M3 · FTS 评估

- 范围：开发机评估轮（不改生产代码/schema/契约/依赖）；临时根 `C:\Temp\pilotstd-m3-fts-20261228\`；30 样本合并库（真实 B，逐样本子进程，真实 RapidOCR）。
- 语料：**与已知基线逐项一致**——30 jobs/630 页、28 COMPLETED + 2 PARTIAL、619 页/514,226 字符、`HAS_TEXT=385`/`OCR_REQUIRED=237`/OCR 尝试 237 成功 234 失败 3/空白豁免 8、失败页 S25 p5 + S28 p2/p4（`OCR_EMPTY_UNEXPECTED`）、config `dfeda4fb…`、`file_index=30`（文件名 seed：16 解析/14 无标准号）；墙钟 21m51s（最大 S14 490.17s）；`integrity_check=ok`。
- 方法：37 条固定查询（7 类；12 条短词回退；3 条负例经 LIKE-exhaustive 验证 0 命中）× 四臂（`LIKE-prod` 生产 160 行窗口 / `LIKE-exhaustive` 无窗口 / `FTS-all` / `FTS-prodlike`）× 30x 10 次、10x 5 次、50x 3 次；FTS5 external-content `trigram case_sensitive 0 remove_diacritics 0`；同 `file_index`/评分/排序/limit=20；短词整条回退 LIKE。合成 10x/50x：300/1,500 文档、6,190/30,950 文本行、硬链接、计数核对通过（仅趋势，不代表真实库）。
- 结果：**FTS-all 与 LIKE-exhaustive 三规模 37/37 集合一致、Top-20 顺序一致；FTS-prodlike 与 LIKE-prod Top-20 37/37 一致**。**窗口截断为主发现**：30x 2/37 查询丢失 213/1,131 页（18.83%）；10x 10/37 丢失 8,330/11,310（73.65%）；50x 28/37 丢失 51,470/56,550（91.02%），Top-20 平均重叠 0.3081；FTS-prodlike 窗口页数与 LIKE-prod 相同，FTS 不修复该问题。时延 e2e p50/p95：30x 3.144/22.048→1.316/22.219ms；10x 89.388/113.424→10.780/111.912ms；50x 426.552/445.929→39.171/444.534ms；FTS 路径 50x 422.0→26.6ms，但 12/37 短词回退仍走 LIKE（~431–457ms，主导 p95）。FTS rebuild 0.194/3.34/19.06s；DB 体积 1.77×/1.94×/1.95×（50x +81.75MB）。哨兵 48/48：操作符/引号/通配符转义/回退/缺失/非 ACTIVE/无元数据/同页多版本两臂一致；唯一语义差异为 Unicode casefold（4 例）；`remove_diacritics=0`。
- 结论：**当前 30 样本规模下不直接采用 FTS**；FTS 不解决主瓶颈窗口截断，短词仍慢、体积约 +95%、当前 LIKE 已很快；若未来规模/时延成为现实问题，**值得另立实现评估**（须连同窗口/去重/排序、短词策略、索引回填/维护/体积、Unicode casefold 策略、真实库/查询日志）。详见 `m3/m3-fts-report.md` §8。
- 产物：`m3/m3-fts-report.md`、`m3/m3-fts-result.json`、`m3/m3-corpus-manifest.json`、`m3/m3-queries.json`、`m3/m3-sentinel-result.json`、`m3/m3-run.log.txt`、`m3/scripts/`；临时 DB/库/原始日志保留于 `C:\Temp\pilotstd-m3-fts-20261228\`（不提交）。
- 版本：M3 规格 v1.0→v1.1；方案 v1.24→v1.25（§5.10）；任务包保持 v1.2（M4 后升 v1.3）；契约 v0.6 不变（不写 FTS）。

## M4 · 队列可靠性设计与实现

- 范围：开发机实现 + 临时实例验证；授权生产代码仅 `pilotstd/archive_pdf/`（新增 `b_retry`/`b_lease`/`b_attempt`/`b_notify`，修改 `b_repository`/`b_channel`/`b_queue`/`b_worker`）与 `pilotstd/ui/main_window/`（`_window_lifecycle`、`parts/_network_ops`、`parts/_actions_ops`）；**无 schema/迁移/表/列/接口/事件/配置键变更**；临时根 `C:\Temp\pilotstd-m4-20261228\`；不写真实库/配置/生产；未 push/合并。
- 实现：`FAILED/RETRYABLE` 自动重试最多 3 次（总尝试 4 次；`attempt_count=1/2/3` 分别等待 30/60/120s）；`PARTIAL`/`PERMANENT`/耗尽不重试；`attempt_count>=4` 的 FAILED 连 `index_pdf/start_run` 也拒绝复活；worker 认领写 lease（1800s）、600s 心跳续期（仅当前 `PROCESSING` attempt、owner 匹配）；启动回收过期 lease（旧 attempt `FAILED/NA/FAILED`+`lease_expired/RETRYABLE`；job 重置 `PENDING` 并计一次重试，已用>=4 则最终 `FAILED` 并通知）；无 lease 的历史 `PROCESSING` 不接管；`finalize_run` fencing 旧尝试（`AttemptFencedError`）；`PARTIAL`/最终 `FAILED` 复用既有 `archive_failed`（载荷 `count`/`error`/`standard_number`；`error="job=...; state=...; reason=...; at=..."`；PARTIAL 标题“归档失败”为已知折中）；Win `_quit_app`/备份恢复前停止 B worker（`stop_queue_worker` 幂等等 5s）。
- 测试：新增 21 单测（重试/耗尽/通知、lease/心跳/回收/fencing、通知载荷/构建器、Win 宿主接线含真实 worker 线程停止）；新增 GUI 真实窗口关闭测试；`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` = **125 passed**；GUI 选中 **10 passed**；ruff 相关文件通过；`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG：`state.py:66`、`root_relocation.py:404`）。
- 真实临时实例：**17/17 断言**（真实 `Database` + 真实 `start_queue_worker` 线程 + 真实 `index_pdf`；仅 OCR 失败/慢返回故障注入）——自动重试 10:00:00 失败→29s 无新尝试→attempt2 10:00:30→attempt3 10:01:30→attempt4 10:03:30 最终 `FAILED`；仅 1 条 `archive_failed`；耗尽后无第 5 次、直接 `index_pdf` reused；启动回收过期 attempt→job PENDING count=2→worker attempt2 `COMPLETED/B/INDEXED`；无 lease 历史 `PROCESSING` 保持；旧 attempt 伪收口抛 `AttemptFencedError` 且未覆盖；真实心跳 lease 前移、停止后不变；源 SHA 不变。
- 残余：`stop_queue_worker` 5s 超时后 mid-OCR attempt 留 `PROCESSING`（待 lease 1800s 过期由下次启动回收）；无运行期周期回收/多 worker 协调/强制中断 OCR；无 lease 历史 `PROCESSING` 不自动接管；通知复用 `archive_failed`（PARTIAL 标题“归档失败”、Web 铃铛可见性受既有通知/渠道约束、默认 `notification.enabled=false`、无 outbox/去重/补发、直接 `index_pdf`/CLI 不通知、未真实配置外部渠道投递）；Win 关闭用 pytest-qt 真实窗口+单测验证，未另用 CUA 桌面复跑；重试用逻辑时钟、心跳真实墙钟但缩短 TTL（3s/0.15s）；未做管理页面/人工重试 API/观测面板/schema 新列/生产部署；既有同页多 `index_version` 旧版本返回未修。
- 产物：`m4/m4-queue-reliability-report.md`、`m4/m4-queue-reliability-result.json`、`m4/m4-run.log.txt`、`m4/scripts/m4-real-validate.py.txt`；临时 DB/夹具/原始日志保留于 `C:\Temp\pilotstd-m4-20261228\`（不提交）。
- 版本：M4 规格 v1.0→v1.1；方案 v1.25→v1.26（§5.11）；任务包 v1.2→v1.3；契约 v0.6→v0.7（§10）。

## 后续 · Win 聚合搜索本地正文命中与打开本地 PDF（2026-12-28，v1.27）

- M1 记录的 Win 缺口已按待排期记录完成；不新增快捷键（用户确认）；真实入口本地命中 5/6/0 条 + 默认查看器打开 S08/S12；证据见 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`；方案 v1.27 §5.12。

