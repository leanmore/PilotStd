# PilotStd 归档 PDF 双层化与检索 · 方案讨论稿（v1.31）

- 日期：2026-12-30（Asia/Shanghai；本轮回写 v1.31；v1.30 为 2026-12-30 第一轮后续，v1.29 为 2026-12-29 收口）
- 状态：**B 第一切片 + 检索入口 + 异步队列 + 完整归档入队链 + 全量 30 样本评估已完成；主线 M1（Win 真实入口，方案 A）、M2（Web 构建产物）、M3（FTS 评估）、M4（队列可靠性设计与实现）通过/完成；后续 Win 聚合搜索本地正文命中与打开本地 PDF 的残余清单 23 项（P1×4、P2×10、P3×9）已于 2026-12-29 全部闭环（证据归档、清单 v1.2 回写），未 push/合并/部署；A 仍为 PoC/条件准入；其余待确认项见 §11**
- 维护约定：本文是当前唯一方案稿；**每次讨论形成结论后回写本文件**，不把结论留在对话里。
- **实施边界（v1.28）**：v1.28 仅回写用户 2026-12-29 修正的 Win 残余合并门禁——全部 23 项（P1×4、P2×10、P3×9）均为合并前置条件，不再区分阻塞/非阻塞；实施类须完成归档，决策类（P2-02、P3-02 等）落纸闭环，**P2-06 历史文件全量回填必须实施完成**；全部闭环并回写清单后方可合并。本版不改生产代码/schema/契约；后续按清单 v1.1 执行，未 push/合并。A 仍为 PoC/条件准入，§9 的只读统计仍为历史背景。
- **实施边界（v1.29）**：v1.29 回写 2026-12-29 收口——23/23 项已闭环（实施类完成并归档、决策类 D-01..D-05 落纸、P2-06 历史回填已实施并验证）；**未 push/合并/部署、未写真实库/配置/生产**；逐项核对见 closure report，决策见决策记录，清单回写 v1.2。A 仍为 PoC/条件准入；§9 的第 0 步与生产回填仍未执行。本版仅文档回写，不改生产代码。
- **实施边界（v1.31）**：v1.31 回写用户 2026-12-30 第二轮——新增本地 PDF 检索运行期埋点与只读 `archive-pdf-search-metrics` CLI（代码 `c193b9ad`；无 schema/迁移/配置键/API 响应字段）；两项遗留项完成定性与处置方案（UIA `0x8001010d`、Web 极端 timeout 超 10s 预算，均未以代码消除）；无障碍“保持现状”；查看器按主流可打开口径；**仍暂缓合并、未 push/发布/部署/写生产；主工作区 `D:\PilotStd` 本轮未写入**。FTS 仍未实施；生产真实库回填未执行。
- 修订记录：
  - v1.0：最初顶层方案（2026-12-27 上午）。
  - v1.1：并入用户“当前版” + 本轮评审待确认项（2026-12-27 中午）。
  - v1.2：回写本轮 5 条一致性结论（状态闭环、加密/权限矩阵、页级文字层判定、检索拆分、第 0 步与质量/执行原则）；P0 数据前提尚未执行。
  - v1.3：澄清“实际标准库 / 实际 DB 与数据目录”的操作性定义；明确 PyMuPDF 不是必须、仅 PoC 候选。
  - v1.4：澄清“实际文件”与 PDF 来源形态——电子版原生 PDF 与纸质发行版扫描 PDF 都是实际归档文件；本文的“实际库”仅指第一版目标归档库/在用数据目录，不是文件真伪判断。
  - v1.5：纠正“实际”用词；新增**环境与路径原则**：开发机 / Web(Docker) / Win 便携版目录与 DB 各不相同，禁止硬编码路径；第 0 步改为按环境确认运行时配置/挂载；本机 1834/307/25 仅为开发机候选目录样例，不代表 Web/生产。
  - v1.19：B 通道第一实现切片落地：配置快照/guard/只读抽取/OCR/文本索引/状态收口；测试 72 passed；冻结 A_POC + guard 真实只读试跑（见 §5.4）；契约 v0.4；A 技术验证（morph+subset 等）保持 v1.18 结论，未改 A 生产状态。
  - v1.20：本地正文检索入口（Web `/aggregate` 独立命中区 + 本地 PDF 打开路由）与归档后异步队列（PENDING 作业 + worker + 归档钩子）第一版落地；契约 v0.5；测试/真实验证见 §5.5。
  - v1.21：补完整“真实 `archive_standards` 扫描/搬移 → 归档钩子自动入队 → worker 真实 OCR/索引 → 本地检索/聚合接口/本地 PDF 打开”端到端验证；4/4 COMPLETED/B/INDEXED，`file_index` 元数据 join 实测通过；新增 1 条自动化回归测试；无生产代码/契约/迁移变化。
  - v1.22：B 全量 30 样本/630 页页型豁免评估：实际 B 28 COMPLETED + 2 PARTIAL、索引 619 页/514,226 字符；候选 179 页若豁免会移除 154,890 字符（30.12%）且候选页全部 OCR 成功；结论为**不采纳页型豁免**、维持现行 B；FORM 0 页未验证；新增证据契约测试 4 例；无生产代码/schema 变更；契约 v0.6、执行边界 v1.2、B 任务包 v0.2。
  - v1.23：主线 M1（方案 A）Win 真实入口验证通过：临时 worktree + CUA 实操 `main.py`，导入 S08/S12→扫描 2/2→直接归档→入队 2→worker→2/2 `COMPLETED/B/INDEXED`、11 索引行/3,911 字符；Win 本地正文命中/打开 PDF 缺口与无快捷键绑定已确认并记入待排期；关闭不停止 B worker 并入 M4；M1 规格 v1.1、任务包 v1.1；无生产代码变更。
  - v1.24：主线 M2 Web 构建产物验证通过：四件套通过（180 文件/1547 例；lint 0 errors）；发现既有 dist/无 env 构建在 PROD 下因缺 `VITE_SUPERUSER_USERNAME` 白屏，按 CI 口径（`superadmin`）重建后临时实例挂载；真实 Chromium 登录→`/aggregate` 本地命中 5/6/0→打开本地 PDF（新标签、S08/S12 原始字节 SHA 一致）；59/59 断言；M2 规格 v1.1、任务包 v1.2；无生产代码变更。
  - v1.25：主线 M3 FTS 评估完成：30 样本合并库（真实 B，与基线逐项一致：28 COMPLETED + 2 PARTIAL、619 页/514,226 字符）；37 条查询 × 四臂（LIKE-prod/exhaustive、FTS-all/prodlike）× 30x/10x/50x；FTS-all 与 LIKE-exhaustive 集合/排序完全一致；**主发现为 160 行窗口截断（50x 丢失 91.02% 候选页、Top-20 平均重叠 0.308）且 FTS 同窗口不修复**；FTS 长词时延加速显著（50x FTS 路径 p50 422→26.6ms），但 12/37 短词仍回退 LIKE、DB 体积约 +95%；结论为**当前规模不直接采用 FTS，若规模/时延成为现实问题另立实现评估（须连同窗口/去重/排序/短词/索引生命周期）**；48/48 哨兵语义用例；无生产代码/schema/契约/依赖变更；M3 规格 v1.1、方案 v1.25；任务包保持 v1.2（M4 后升 v1.3）。
  - v1.26：主线 M4 队列可靠性落地（提交 `eca0bd19`）：`FAILED/RETRYABLE` 自动重试最多 3 次（总尝试 4 次、30/60/120s）；worker 认领写 lease（1800s）、600s 心跳续期；启动回收过期 lease（旧 attempt `lease_expired`→job `PENDING` 或最终 FAILED）；`finalize_run` fencing 旧尝试；`PARTIAL`/最终 `FAILED` 复用 `archive_failed`（PARTIAL 标题“归档失败”为已知折中）；Win 关闭/恢复前停止 B worker；无 schema/迁移/接口/事件/配置键变更；新增 21 个单测 + GUI 关闭测试；真实临时实例 17/17 断言；契约 v0.7、任务包 v1.3、M4 规格 v1.1；剩余限制见 §5.11 与 M4 报告 §8。
  - v1.27：后续 Win 聚合搜索本地正文命中与打开本地 PDF 完成（提交 `921a1b5c`）（用户 2026-12-28 选择推进；**不新增快捷键**）：新增第三页签“本地正文命中”/`LocalPdfHitsPanel`/`LocalPdfSearchWorker`，复用 `search_local_pdf_text`+`search_settings`，与外部聚合互不阻塞；覆盖提示常驻；打开经 ACTIVE/允许根/PDF/存在校验后交系统默认查看器（页码仅展示、不保证跳页）；新增 8 个 GUI 测试（真实 DB+`index_pdf`）与相关回归 69 passed；真实 Win 入口 CUA：`管道材料` 5 条、`公称直径` 6 条、空词 0 条，SumatraPDF 打开 HGT/GBT 两份 PDF（进程命令行核对），库/DB 未变；无 schema/接口/配置键/契约变化；证据 `docs/audits/evidence/2026-12-28-win-aggregate-local-hits/`；残余见 §5.12 与报告 §4。
  - v1.28：用户 2026-12-29 修正合并门禁：Win 残余清单全部 23 项（P1×4、P2×10、P3×9）均为合并前置条件，不再区分阻塞/非阻塞；实施类完成归档、决策类（P2-02、P3-02 等）落纸、P2-06 历史全量回填必须实施；全部达到完成标准、归档并回写清单后方可合并；清单升级 v1.1；本版仅文档回写、不改生产代码。
  - v1.29：2026-12-29 Win 残余 23 项全部闭环并回写清单 v1.2（实现 `bc9d8a42`、修复 `04308ba1`、测试 `a256acd4`）：`b_search` 去窗口/全量候选/每页最新版本/取消超时、`b_coverage`+`b_backfill`+`archive-pdf-backfill` CLI、API `local_pdf_state`/`local_pdf_coverage`、Win/Web 两主标签与本地状态/重试/覆盖率/刷新、worker 语言上下文、`BaseTable` Tab、P3-04 atexit、spec 补 prompts+checksum 清单；P2-06 临时历史库 30/30 全量回填（28 COMPLETED+2 PARTIAL、619 行/514,226 字符）；Win 真实入口/状态矩阵/三语主题/Web 真实浏览器 653 断言/bench/打包 exe 与 DB 矩阵验证；决策 D-01..D-05；未 push/合并/部署；证据 `docs/audits/evidence/2026-12-29-win-local-hits-closure/`、closure report 与决策记录；契约 v0.8（§11）。
  - v1.30：2026-12-30 用户回复确认 23/23 闭环与三项补充说明处置口径；四项“现在启动”（打包 exe GUI CUA、SumatraPDF/Edge 窗口、屏幕阅读器真实测试、Web 语言下拉与 `<html lang>` 修复）完成/补测；两项调研后确定：生产真实库回填**主动启动（不自动）**、单字高频 FTS 触发阈值（≥25,000 文本行/≥20,000,000 字符或真实单字 p95 >1s 连续 2 个 7 天窗口 / >1.5s / 频率条件）；证据 `win-final/17-*..21b-*`、`2026-12-30-screen-reader/`、`2026-12-30-web-locale-live/`、research 文档；未 push/合并/部署/生产回填；仍待 Firefox/Acrobat 等查看器与 NVDA/JAWS。
  - v1.31：2026-12-30 第二轮：用户同意补 FTS 运行期埋点（不记录查询原文；Win/Web 来源；独立 JSONL）；无障碍保持现状；查看器改为“主流查看器可正常打开即通过”；两项遗留项完成定性/影响范围/处置方案（UIA 间歇工具/环境交互输出；Web 10s 为协作式 SQL 阶段预算、极慢单行可超调）。运行期埋点/`archive-pdf-search-metrics` 已实施（`c193b9ad`；13 字段；24 项核心测试 + 2 项来源集成测试；定向套件 310 passed；证据 `2026-12-30-fts-telemetry/`）；UIA/timeout 分析与证据 `2026-12-30-legacy-items/`、`2026-12-30-archive-pdf-legacy-items-analysis.md`；D-06..D-10；FTS 未实施；合并仍暂缓；主工作区本轮未写入。

## 0.0 项目方最新决策（2026-12-27，v1.18；覆盖此前相关风险提示）

- **字体授权正式关闭**：项目为个人开发者非商用项目、未来不考虑商用；SimHei 个人非商用使用无需正式授权，**不更换字体、不作为 gate/风险项**，后续不再投入。
- **选择框验收标准（自定，无需外部签字）**：以**中位/均值 IoU ≥0.7**为目标；逐行例外记录在案，不要求 100% 逐行≥0.7；任何后续方案不得降低 fit/copy/search/视觉。当前 morph_095：中位 0.938 / 均值 0.897，144/149≥0.7，5 例外（4 竖排 0.51–0.53、S04 大标题 0.62）已记录；路径一为排版候选，路径二（insert_htmlbox+CSS）未启动（仅当要求逐行全≥0.7或专项时再评估）。
- **morph + subset_fonts 兼容性验证通过**（v1.18）：8 转换样本/50 页，IoU 同 morph_095，fit=0、copy/search 149/149、600 DPI 视觉 0、前缀/截断通过；增长 +9.75–10.15MB → +0.13–0.57MB；见 `morph-subset-report.md`。
- **B 第一实现切片落地（v1.19）**：`pilotstd/archive_pdf/b_{config,guard,extract,classify,repository,channel}.py`；原文件只读、guard 路由、正文/OCR/空白判定、文本索引与状态收口已实现；`tests/unit/archive_pdf` **72 passed**；冻结 A_POC 12 + guard 5 真实只读试跑见 §5.4；仍不接检索/异步队列/历史回填/生产，不新增迁移。封面 OCR、渲染权限（仅提取禁渲染）与页型豁免边界见 §5.3。
- **检索入口 + 异步队列第一版（v1.20）**：现有 Web 全局聚合搜索 `/aggregate` 增加 `local_pdf_hits` 与“本地正文命中”区、打开本地 PDF 路由；归档完成后以 PENDING 作业入队，Web/Win 启动后 worker 异步 OCR/索引；详见 §5.5/任务包；未新增迁移/真实库/配置/生产。
- **完整归档→入队→worker 端到端验证（v1.21）**：真实 `StandardManager.scan_directory` + `archive_standards` 搬移 4 份冻结样本（S01/S08/S12/GS-01）→ 钩子自动入队 4 个 PENDING（attempt=0）→ 真实 worker 72.03s 完成 4/4 COMPLETED/B/INDEXED；本地检索/`/aggregate` 返回带标准号/名称/状态的真实命中，4 个本地 PDF 路由 200/内联/字节一致；详见 §5.6 与 `archive-e2e-*` 证据。无生产代码/契约/迁移变化。
- **B 全量 30 样本页型豁免评估（v1.22）**：真实 B 在 30 样本/630 页上 28 COMPLETED + 2 PARTIAL，索引 619 页/514,226 字符；候选 179 页（DRAWING 174、TABLE 4、OTHER 1、FORM 0）全部 OCR 成功、全部索引；若豁免将移除 154,890 字符（30.12%）且不消除 3 个 SCAN 页失败。结论：维持现行 B，不实施页型豁免；详见 §5.7 与 `b-full-30-*` 证据。
- **主线 M1 Win 真实入口验证（v1.23，方案 A）**：临时 worktree 真实 GUI 通过导入 S08/S12→扫描→直接归档→自动入队 2→worker→2/2 `COMPLETED/B/INDEXED`；索引 11 行/3,911 字符；详见 §5.8 与 `m1-*` 证据。Win 本地正文命中/打开 PDF 缺口另立待排期（不计 M1 失败）；关闭不停止 B worker 并入 M4。
- **路径**：B 先落地（任务包已开）；A 保持 PoC/条件准入，生产 writer 仍未定；不写真实库/DB/配置。
- 本节生效后，v1.16/v1.17 中“SimHei 授权仍为硬前提/待确认”等表述由本决策关闭。

## 0. 已对齐结论（2026-12-27 回写）

1. **范围**：第一版仅标准库 PDF（`standards` + `file_index`）；排除 `doc_index`、公告附件、法规库、合规审查制度/快照。历史文件先只做元数据扫描登记，不批量入队 A/B；历史全文回填另案。
2. **后置处理**：归档成功并完成登记后异步入队，不阻塞归档主流程；归档接口不等待、不因后置处理失败回滚归档。
3. **A/B 双通道**：加密/受保护、带签名（含 DocMDP 认证签名）**一律不进 A**；只有未加密、未签名且通过 A 预检的 PDF 才能走 A。
4. **A 硬门槛**：原字节必须作为新文件前缀保留；记录真正全文件 SHA-256 + 原始字节数；写好后校验“前 N 字节哈希 == 原始 SHA-256”；**N 必须等于该文件 original_size（每文件数据，不是可配置阈值；不允许用全局固定 N 或采样前缀）**；按 original_size 截断可恢复原文件；任一项不满足不替换、降级 B。
5. **B 通道**：原文件完全不动；只读抽取/OCR 文字并建文本索引；适用于签名、可读受保护、A 预检/校验失败降级的文件。
6. **双身份与血缘**：原始身份用于追溯/校验/恢复；当前身份用于索引/对账/访问；血缘统一记录，不只加在单张表；去重/对账同时覆盖两套身份。
7. **两个独立维度（已闭环）**：
   - 最终状态：`已完成 / 部分完成 / 跳过 / 失败`
   - 结果类型：`无需改写 / A / B`
   - 文本索引状态：`未索引 / 已索引 / 失败 / 无需索引`
   - 对应关系：`无需改写` → 最终状态=已完成、结果类型=无需改写，索引成功则=已索引；A/B 部分页成功 → 最终状态=部分完成，记录成功页/失败页；跳过 → 最终状态=跳过，索引通常=无需索引/未索引，记录原因。
   - 状态流转已补“无需改写”路径（见 §7）。
8. **加密/权限矩阵（已补）**：见 §5.1；“可打开”不等于允许提取/渲染，解密成功也不等于权限允许；权限位检查作为独立验收点。
9. **已有文字层（已补）**：逐页按有效文字数量/覆盖率判定，不是“能抽到任何字符就算有”；混合页只处理不足页；判定与被跳过页面都记录（见 §3/§4）。
10. **检索（已拆分表述）**：复用现有界面/入口（不新增独立页面，具体入口后续确认）；**新增本地正文检索能力**（本地文本索引、查询接口、结果合并排序）；外部站点结果与本地全文的合并/排序/去重待设计；结果标识“正文命中”并展示片段；点击打开本地当前 PDF，不是外部链接；第一版正文只覆盖新处理文件，历史未索引时 UI 要说明，避免“搜不到=没有”。
11. **第 0 步数据前提（已补，尚未执行）**：确认实际库/DB → 备份 → dry-run → 回滚方案 → 确认后再执行；当前配置指向占位小文件、当前 DB 可能有临时测试数据；不得把设计讨论当授权；历史只元数据登记，不入 A/B（见 §9）。
12. **质量与执行原则（已补为共同约束）**：同文件加锁、幂等、支持重试；重复归档/重新下载不得覆盖已处理好的双层文件；本地 OCR 默认、不默认上云；双层化完成不等于 OCR 准确率达标，实际版式需小样本验证；长文档限资源、不阻塞主流程；归档异步入队/API 不等待不回滚（见 §10）。
13. **任务清单（已定分层）**：按依赖顺序 + 验收标准整理；每条写清输入/输出、依赖、验收方式、失败回滚、是否涉及实际数据；分层见 §12（具体卡片待 P0-2 冻结后整理）。

14. **“实际库 / 实际 DB”的操作性定义（2026-12-27 澄清）**：
    - **实际标准库** = 第一版要纳入归档管理、用户实际长期保存/使用的标准库目录；不是测试夹具、临时目录、演示数据或另一软件的旧库备份。
    - **实际 DB / 数据目录** = 第一版实际读写、保存 `standards` / `file_index` 等登记与对账数据的库/目录。
    - “实际”不是按文件数量定义，也不是由 `开发机另一候选目录（非当前配置）` 这个名字自动决定；它是**用户确认/指定的第一版目标**。现有证据只能说明：当前配置指向 `开发机当前配置的库根（占位目录）`（8 个占位小文件）；`开发机另一候选目录（非当前配置）` 有 1834 个实际 PDF（307 签名、25 加密），是我判断的候选目标库，但当前 config/DB 没有指向它，可能是旧库/备份/另一套数据，不能擅自当成已确认。
    - 同理，当前 `开发机项目 data 下的 DB（测试数据）` 是 pytest 临时根测试数据，便携版 DB 没有标准记录；如果并不存在可指认的“当前实际 DB”，P0 可以按用户确认新建一个独立的、可回滚的数据目录/DB 来承接，而不是覆盖现有测试库。需要确认的是**第一版的目标与授权**，不是“实际”的哲学定义。
15. **PyMuPDF 不是必须的（2026-12-27 澄清）**：它只是 A 通道“前缀保留的增量写入”的已知 PoC 候选；不是 OCR 或 B 通道的前提，也不要求进入生产依赖。现有依赖不具备 A 写入能力；不用 PyMuPDF 的出路是：另找许可兼容的增量写入器 / 自研增量写入器 / A 空集→B（原文件不动，仅文本索引）。若选 A，必须在 PoC 后确定一个满足字节前缀门槛的写入器；PyMuPDF 不进入生产依赖树。

16. **电子版原生 PDF 与纸质扫描 PDF 都是实际归档文件（2026-12-27 v1.4 澄清）**：处理路径按“是否加密/签名、是否有有效文字层”决定，不按“电子版还是扫描版”判真伪。原生 PDF 可能已有文字层 → 无需改写但仍建索引；扫描 PDF 通常无文字层 → A（未加密/未签名且预检通过）或 B（签名/受保护/无法安全增量）。如同一标准同时存在电子版与扫描版且内容字节不同，它们是不同来源/版本，应分别登记身份/血缘，不得把其中一份当唯一“实际文件”；是否选哪份为权威版本属于来源/版本策略，不是“真伪”判断。

17. **环境/路径不硬编码（2026-12-27 v1.5）**：开发机、Web/Docker、Win 便携版各有自己的库根/数据目录/DB，不能假设同一路径或共享磁盘；不得把任何绝对路径写死到代码、默认值、迁移、测试或方案目标。本机 1834/307/25 只是开发机某候选目录的只读样例，不代表 Web/生产；Web 需按自身配置/挂载重新盘点。第 0 步按环境确认运行时配置/挂载，不是“改成某个硬编码路径”。

18. **权限默认口径（已确认）**：`不允许提取、允许渲染` 默认**跳过**，不做 OCR、不绕过提取限制；只有明确合规许可时按特例处理并记录依据/审批。跳过原因记录 `permission_extract_denied`（原因码命名实现时定）。其余权限矩阵按 §5.1。
19. **状态组合边界（已确认/调整）**：
    - PDF 处理完成（含无需改写/A/B）但文本索引失败 → **最终状态=部分完成**，索引状态=失败；若 PDF 本身已处理成功，重试只重试索引，不重复改写 PDF。
    - 跳过/失败：最终状态=跳过/失败；**结果类型不塞入“跳过/失败”**，记 `无/不适用`；用跳过原因 / 失败类型（可重试/永久失败）+ 尝试次数区分与重试；展示层可派生显示“跳过/失败”。
    - A 通道：**所有目标页成功才原子替换**；部分页失败 → 保留原文件不动，最终=部分完成、结果类型=A，记录成功/失败页、可重试；**不用部分文字层先替换**。
20. **文字层阈值（初步思路，待校准）**：同意先定初步参考阈值、样本运行后微调，配置化不写死。初步建议（未实测，仅起点）：去空白/页码/重复页眉页脚后，有效字符≥50 或有效文本覆盖率≥1% 视为已有文字层；封面/图纸/表格/表单等低文字页做豁免或单独规则（如有效字符≥10 记已有文字层、不强制 OCR）；每条豁免/跳过记录原因，不静默。实际阈值/覆盖率算法/豁免页型样本校准后再冻结。
21. **检索方向（已确认方向，入口待定）**：复用现有入口不新增独立页面；本地与外部结果分开标记；基本去重（如规范化的站点+标准号/URL；本地同文件唯一），本地结果不覆盖/不隐藏外部来源；片段与“正文命中”标识；点击打开本地当前 PDF；历史未索引给简单提示；权限按现有体系。具体入口（Web/Win/本地归档检索框）及排序/展示细节仍待定，见 §11。
22. **A 写入器与历史覆盖（已确认）**：PoC 之后按许可/能力选生产写入器；PyMuPDF 仅 PoC，不进生产依赖；无可用写入器则 A 空集→B；第一版不批量回填历史文件，历史全文检索另立项；已知后果：现有历史签名文件（开发机样例中 307 个）不会在第一版建索引，UI 要提示历史未索引。

23. **阶段定位与开工方向（2026-12-27 v1.8，方向已定）**：
    - 流程按：**方案基线 → 编码（先 PoC/骨架）→ 开发机验证 → 提交入主线 → Web/Win 验证**。
    - **方案已足够开工**：核心契约（A/B 分流、A 硬门槛、权限默认、双身份/血缘、状态三维度、无改写仍索引、历史不回填、检索方向）已定；不再等所有小开放项都在纸面定完。
    - 剩余小项不是“边写边随意定”，而是**在对应任务开工前/验证中定**：阈值样本校准（PoC/验证）、B 部分索引状态（状态/数据模型设计时）、检索入口选型（检索接入开工前，第一版先做一个）、A 写入器（PoC 后）、A 重试细节（A 实现时）。
    - **实例盘点 / P0 数据确认属于“开发机验证阶段”**（代码写完、准备验证时按实例配置只读确认），不是方案/编码前置；不得在开发机验证前写真实配置/库，也不得把开发机观察当 Web 目标。
    - **编码顺序（v1.9 调整）**：先立**数据模型/身份/状态/血缘契约与骨架**（接口和字段定义，不要求完整实现）；再**并行**做 A 写入机制 PoC 与文字层阈值原型；B/index 与生产实现随后；不在 PoC/许可未定前铺开 A 生产实现。

24. **编码顺序纠正（已确认，v1.9）**：数据模型/身份/状态/血缘契约是公共底座，**先于** A PoC 与阈值原型；先出接口/字段定义/状态映射/血缘键契约（骨架，不要求完整实现），再并行 A PoC + 阈值原型；A PoC/阈值的结果按该契约落实验记录/结构，不先攒临时格式再返工。
25. **A PoC 与签名边界（已确认，v1.9）**：
    - **签名/受保护 PDF 在分流中已固定走 B，A 通道不适用于它们；A PoC 不得改写带签名样本**，也不把“改写签名样本后签名是否有效”作为 A PoC 验证项（任何追加/改写都可能使签名失效，这是 PDF 签名机制本身的约束；A 对签名文件为空集，不需要等 PoC 才知道）。
    - 需要增加的是**签名拦截验收**：签名样本（含 DocMDP 认证签名）必须被识别并路由 B，A 尝试数必须为 0；签名有效性（证书链/吊销等）若业务需要，另做只读检测，不在 A PoC 范围，也不宣称已验证签名有效。
    - 文字层验收除“可搜索”外，必须覆盖：**中文复制不乱码、复制文本与 OCR 注入一致、选中区域与文字位置对得上（坐标/Y 轴翻转正确）、不可见文字层不改变页面视觉、中文字体正确嵌入/显示**；只测“能搜到”不算通过。
26. **阈值配置来源（已确认，v1.9）**：文字层阈值/豁免规则属于**当前实例配置的一部分，唯一权威来源是实例配置（经校验的配置/服务）**；代码内不提供静默兜底默认值；缺配置/配置无效 → 显式报错（如 `config_missing`/`config_invalid`），不静默使用某组默认值。初始化模板/文档可作为配置来源说明，但运行时不得回退到代码常量；每次处理记录所用配置版本/阈值，便于追溯与重算。初步阈值（≥50 有效字符 / ≥1% 覆盖率 / 低文字量页豁免）仅作为配置初值建议，需样本校准后写入实例配置。
27. **A PoC 通过标准、终止条件与样本量级（待冻结，建议如下，v1.9）**：
    - **范围**：仅未加密、未签名、可安全增量的真实 PDF 副本；签名/加密样本仅用于分流拦截测试，不得改写；样本来自开发机/验证实例配置解析到的库的**只读副本**（不写归档原件），不硬编码路径；若当前开发机没有足够样本，可由用户提供/另行准备小样本集，并标注环境来源。
    - **建议样本量级**：A PoC 最少 **10–20 个真实 PDF（≥30 页）**，覆盖纯扫描、混合页、带表格/公章/多栏等；阈值原型 **30 个 PDF（≥100 页）**，额外覆盖封面、图纸、表格/表单等低文字量页；样本不足则只能标“未验证”，不能算通过。
    - **A PoC 通过标准（建议冻结）**：① 前缀/截断恢复硬门槛 100% 通过（新文件前 N 字节 SHA == 原始 SHA；按 original_size 截断后原文件 SHA 一致）；② 页数一致、文件可正常打开；③ 同 DPI 渲染前后，每页视觉像素差异 **≤0.5%** 且无可见新增文字；④ 目标页能搜索、中文复制不乱码、复制文本与注入 OCR 一致、选中位置对齐；⑤ 字体嵌入正确；⑥ 签名拦截 100%（签名样本绝不进 A）。任一硬门槛/视觉/中文验收不通过 → **A 置空、全量降级 B**，不在同一轮反复调参重试；如要重启 A，另立任务重新评估。
    - **终止条件**：PoC 只按预先定义的样本集与标准评估一次（可先做 1 次小样本工程验证，不反复扫参数）；不通过即终止 A 通道；通过也只代表机制可行，**生产写入器许可/选型仍是单独 gate**（PyMuPDF 不进生产依赖）。

28. **N 不可配置化（v1.10 评审补充纠偏）**：A 硬门槛里的“前 N 字节”中的 **N 必须等于该文件记录的 `original_size`（原始字节数）**，是每文件的数据，不是实例配置阈值。理由：N < original_size 会漏验原始字节；N > original_size 会把追加内容算入或无法匹配原始 SHA；任何“全局 N”都会破坏硬门槛。原始大小随文件记录在血缘中；校验必须覆盖整个原始文件（`sha256(new[:original_size]) == original_sha256`）并按该大小截断恢复。**可配置项**是验证 DPI、视觉像素差异阈值（如 0.5%）、样本量、文字层阈值/豁免策略等；这些走实例配置且记录版本。不要将 original_size/N 放入阈值配置。

29. **数据模型契约五点已确认并落盘（v1.18）**：稳定血缘键（`original_sha256+original_size`，路径仅 locator）、三维度合法组合表、处理幂等键/批次/attempt、每次处理实际阈值快照、空值/缺省语义；首版契约草案见 `docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md`。契约草案中给出：`PARTIALLY_INDEXED` 新增索引状态（用于部分成功）、`SKIPPED` 规范为 `NA + NOT_NEEDED`、`result_type` 未终态可 NULL/终态用 NA、`job_key` + attempt 幂等、A 替换 CAS/恢复、页级判定表；待确认小项见契约 §5。**契约/迁移尚未实施。**
30. **PyMuPDF 中文文字层验收注意（已补）**：PyMuPDF `insert_text` 不显式指定非保留中文字体时可能静默回落 Base-14 Helvetica，中文变占位符且搜索/复制失效；内置 CJK 字体可搜但不嵌入；嵌入 TTF 体积会增大。PoC 验收必须显式验证“中文复制不乱码、与注入 OCR 一致、选中位置对齐、字体嵌入/显示正确”，不能只以“能搜到”判通过（已属 §0-25 验收项）。

31. **契约两个小项确认（v1.18）**：接受新增 `PARTIALLY_INDEXED`；接受 `SKIPPED` 规范为 `NA + NOT_NEEDED`（`NOT_INDEXED` 表示应建未建，两者不混用；UI 可派生显示未索引）。契约 v0.2 已定。
32. **三条 schema 建议纳入（v1.18）**：
    - `lineage_id`/`job_id`/`attempt_id` 明确用 **ULID**（26 位 Crockford Base32、时间前缀可排序；生成器 `pilotstd/archive_pdf/ids.py`）；
    - `job_key` 在 **DB 层建唯一索引/唯一约束**（最终兜底；应用重复插入捕获后复用已有 job）；
    - 补**状态迁移白名单**（`PENDING→PROCESSING`；`PROCESSING→COMPLETED/PARTIAL/SKIPPED/FAILED`；`FAILED(RETRYABLE)→PROCESSING`、`PARTIAL→PROCESSING` 重试；`COMPLETED/SKIPPED` 不自动重试；attempt 创建 `PROCESSING`→终态，旧 attempt 不复活；非法迁移拒绝 + 告警/审计）。
33. **旧混合指纹长度纠错（v1.18）**：`hash_file_content()` 输出实际是 **64 位 hex**（代码注释中“128”是错的；已实测 README 哈希长度 64）；契约已改为 64 hex，`original_legacy_file_hash`/`current_legacy_file_hash` 按 64 位校验；仍不是标准 SHA-256（>1MB 采样）。

34. **A PoC + 阈值原型样本集冻结（v1.18）**：
    - 证据：`docs/audits/evidence/2026-12-27-archive-pdf-poc/`（README、`sample-manifest.json`、`guard-manifest.json`、`samples.sha256`、`guard-samples.sha256`）；`sample-manifest.json` SHA-256 `113e7775bd17fd8cc5e11eab67a2b071dc4d11f9b52197893fa142f37601bbaa`；`guard-manifest.json` SHA-256 `e5cd8e7141deb3d943476a2d3cfd6005e532e9f8b20e1bec38dfaf905a26654f`。
    - 样本来自**开发机候选库**的只读复制（不代表 Web/目标库）；副本：`C:\Temp\archive-pdf-poc-20261227\samples`（guard 在 `...\guard`）；源归档件未改；副本二进制不提交仓库。
    - 30 PDF/630 页（唯一 SHA、全部未加密/未签名）；A_POC 12 PDF/89 页（6 纯扫描、4 混合、2 原生文本；53 低文字页）；阈值组覆盖图纸 S13–S15（23/90/61 页）、表格 S16–S18、低文字量课件 S21–S23；252 个低文字页（<50 字符）。
    - 已冻结，不中途换样；样本不足/失效则停止重冻结；guard 样本只做拦截验收，A 尝试数=0。
35. **任务包就绪（v1.18）**：
    - `docs/plans/2026-12-27-archive-pdf-a-poc-task-package.md`：样本/步骤/验收/终止条件（前缀+截断、视觉≤0.5%、中文复制/选中/字体、签名拦截；一次评估，失败 A 空集→B）；
    - `docs/plans/2026-12-27-archive-pdf-threshold-prototype-task-package.md`：30 PDF/630 页、逐页阈值/覆盖率/豁免统计与校准建议；
    - **两任务包尚未执行**；PyMuPDF 仅 PoC 临时使用，不进生产依赖。

36. **执行提醒采纳（v1.14，启动执行）**：
    - PyMuPDF 仅在仓外独立 venv（`C:\Temp\archive-pdf-poc-20261227\venv`）安装；不碰项目环境/requirements/spec；临时目录在仓库外，不入 git。
    - A PoC 视觉验证按 **600 DPI** 渲染差分（阈值仍 ≤0.5%，记录渲染器/DPI/参数）；对齐精度/中文复制/选中位置/字体嵌入同时验收。
    - guard 组按“**检测即拦截**”：预检识别签名/加密并路由 B/跳过，A 尝试数=0；且 **guard 副本执行前后 SHA-256 完全不变**（比单看 A 尝试数更硬）。
    - 执行顺序：样本+guard SHA 复核 → 临时 venv+PyMuPDF 检查 → 并行 A PoC 与阈值原型；不写真实库/DB/配置。

37. **PoC 执行结果（v1.15，2026-12-27）**：
    - 证据：`docs/audits/evidence/2026-12-27-archive-pdf-poc/a-poc-result.json`（最终）、`a-poc-result.run1.json`（诊断）、`a-poc-report.md`、`threshold-result.json`、`threshold-report.md`、`scripts/`、`ocr_lines.json`、`ocr_pages.json`。
    - **A PoC run1（诊断）FAIL**：S01–S04 仅因脚本自设 IoU≥0.5 失败（搜索框与 OCR 行框起点对齐但选择框较小）；S05 600 DPI 单张渲染超限；S06 竖排文字 12 行 fit/copy/search 失败；S07/S09 目标页 OCR 无行。S08/S10 PASS；guard 5/5 PASS。
    - **修复后 run2：OVERALL PASS**（同冻结样本/阈值；仅修实现与明确选择位置判据）：8 PASS（S01–S06、S08、S10）、2 NOOP 原生文本（S11/S12）、2 NOOP_OCR_EMPTY（S07/S09，3 个目标页 OCR 无文字行）。8 个转换样本前缀/截断 100% 通过；600 DPI 视觉 max diff=0.0（S05 8 页 600 DPI 分块）；copy/search 全部匹配、无 U+FFFD、SimHei 嵌入、fit_fail=0；guard 3 签名+2 加密全部 B/跳过、A attempts=0、SHA 前后不变；源副本未改。
    - 残余（生产必须吸收）：选择框小于 OCR 行框（IoU 0.303–0.765；位置起点/中心对齐）；空 OCR 页未加字层需定义；SimHei 全嵌入使输出增约 9.75–10.11MB（无 subset）；超大页需 600 DPI 分块；竖排需旋转 270°；PyMuPDF 增量必须 `encryption=PDF_ENCRYPT_KEEP`。
    - **阈值原型**：30 PDF/630 页；初始 ≥50 有效字符或 ≥1% 覆盖率 + 页型豁免 → HAS_TEXT 391 / EXEMPT 184 / OCR_REQUIRED 55；低文字页 272（清洗口径；manifest 原 252）；SCAN 53 全 OCR；DRAWING 174 全豁免；TABLE 19 中 4 豁免；OTHER（课件）26 低文字页因覆盖率≥1%→HAS_TEXT（待评审）；EXEMPT 中 2 页 ≥10 字符（S16 p2/p4）；
    - 结论：PoC 仅证明机制在冻结样本/实现范围内可行；**A 未启用、生产写入器许可/选型是单独 gate；PyMuPDF 不进生产依赖；未写真实库/DB/配置；未 push/合并**。

38. **空页规则 / EXEMPT_BLANK 已验证（v1.18）**：3 个 A_POC 空 OCR 页（S07 p2/p4、S09 p2）200 DPI 渲染均纯白（非白像素 0.0）；阈值 v2 识别 8 个空白页为 `BLANK/EXEMPT_BLANK`。规则：无文字层+渲染成功+有效字符<10+低 DPI 非白像素≤0.001+OCR 0 行 → EXEMPT(blank_page)；**非空白页 OCR 0 行不得自动豁免**，记 `OCR_EMPTY_UNEXPECTED`（失败/待复核）；空白页不计入可搜索目标分子/分母。契约 v0.3 已补；DB `page_kind` CHECK 尚无 BLANK（过渡映射 OTHER+EXEMPT+blank_page；下次迁移补）。
39. **选择框排版探针（v1.18）**：同一冻结 A_POC 8 转换样本/50 页；baseline_072 avg IoU 0.383/中位 0.38；**fill_width（按行框宽高与有效字数自适应字号）avg 0.564/中位 0.58**，fit_fail=0、copy/search 149/149、600 DPI 全页视觉差异 0.0、148/149 几何对齐（1 个竖排 dx=7.1pt、中心仍在内）；height_090/100 虽 IoU 0.536/0.595 但 fit_fail 5/23、copy/search 145/149、144/149 → 不可接受；autofit_max 严重失败。**当前最优 fill_width 仍不到 0.7 整行覆盖**；产品需最终确认部分高亮可接受性；未组合 subset_fonts。
40. **字体子集化完整验证（v1.18）**：同一冻结 A_POC 12 PDF/89 页（8 转换/50 页）；`doc.subset_fonts()` 后增量保存：overall PASS（8 PASS+2 NOOP+2 NOOP_OCR_EMPTY；guard 5/5）；前缀/截断 8/8、页数一致、600 DPI 视觉 0 坏页、copy/search 149/149、选中位置同 baseline、SimHei subset 字体嵌入 true、fit_fail=0；输出增长 **+9.75–10.11MB → +0.13–0.53MB/文件**（合计 96,695,093→20,688,261 bytes）。**字体授权（v1.18 已关闭）**：个人非商用项目，SimHei 不更换、不作为 gate；保留 subset/morph 技术验证（见 v1.18）；PyMuPDF 不进生产。
41. **阈值 v2 结果（v1.18）**：`body_text_line_union_v2`（正文行 bbox 并集、扣重叠；去页码/重复短行/页眉页脚5%）+空白规则：HAS_TEXT 390 / EXEMPT 185 / OCR_REQUIRED 47 / EXEMPT_BLANK 8（v1: 391/184/55/0）；变化 9 页（8 空白 + S18 p2 TABLE）；低文字<50 272 不变；SCAN 45 全 OCR、DRAWING 174 全豁免、TABLE 19 全部低文字豁免（5）、OTHER 26 个低文字页仍 HAS_TEXT（覆盖 1.5–4%，待业务/下一轮决定）；v2 仍为候选，不写生产配置。
42. **整体路径/进展（v1.18）**：**B 通道先落地**（原文件不动、只读文本索引/检索；任务包 `docs/plans/2026-12-27-archive-pdf-b-channel-task-package.md` 已开，实现待做）；**A 保持 PoC/条件准入**，不送生产；生产写入器/字体授权/产品确认并行跟进，不阻塞上述技术验证；A 若任一 gate 不可满足则 A 空集→B。当前未写生产代码/B 生产实现；未改真实库/DB/配置；未 push/合并。
43. **当前状态（v1.16 收口）**：B=默认路径（schema/契约/任务包就绪，实现待做）；A=PoC 机制 PASS + 残余技术验证完成（空页规则、fill_width、subset、阈值v2），生产 gate 未过；实验报告与脚本证据已归档 `docs/audits/evidence/2026-12-27-archive-pdf-poc/`（含 a-poc-report、threshold-v2-report、typography-probe-report、font-subset-report）。下一步：B 实现切片；A 可做 `fill_width+subset` 组合复验、OFL字体替换与生产写入器/授权评估；阈值下一轮评审 OTHER/覆盖率。

44. **路径一 morph 水平缩放验证（v1.18）**：
    - 报告：`docs/audits/evidence/2026-12-27-archive-pdf-poc/morph-probe-report.md`、`morph-probe-result.json`、`morph-visual.json`、`scripts/morph_probe.py.txt`、`scripts/morph_visual.py.txt`。
    - 实现：水平行 `fontsize≈0.95×OCR行高`、基线 `y1+descender×size`、`sx=OCR宽/font.text_length`、`insert_text(..., render_mode=3, morph=(Point(x0,baseline), Matrix(sx,0,0,1,0,0)))`；竖排保留 textbox rotate=270 后备（补重试后 fit=0）；字体 SimHei 全嵌入。
    - 结果（149 搜索命中，8 转换样本）：**morph_095 均值 0.897 / 中位 0.938 / 最小 0.51 / 最大 0.992**；fit_fail=0、copy 149/149、search 149/149、600 DPI 视觉 0 坏页/max 0.0（S05 8 页 600 DPI 分块）；前缀/截断通过。morph_090 均值 .896/中位 .930；morph_100 均值 .888/中位 .921。
    - 残余：**144/149（96.6%）≥0.7**；5 例外= S04 p1「国家标准」大标题 0.62（dy≈33.9pt，字体度量/基线偏移）+ S06 p3/p5/p6/p7 竖排 0.51–0.53（dx≈6–7pt；S06 p7 几何对齐边界、中心在内）。**按中位/均值目标路径一达标；未达到逐行 100%≥0.7**。
    - 按用户顺序：路径一在中位/均值口径达成，**未启动路径二（insert_htmlbox+CSS）**；若产品要求逐行全≥0.7，再进入路径二或专项优化竖排/大标题。A 生产 gate 仍未过（生产 writer/产品对例外接受）；字体授权已关闭；subset+morph 见 v1.18。

45. **morph + subset_fonts 兼容性验证（v1.18，PASS）**：同一冻结 A_POC 8 转换样本/50 页；`doc.subset_fonts()` 后仍用 morph_095；结果与 morph_095 全嵌入一致：**IoU 均值 0.897 / 中位 0.938 / 0.51–0.992**、fit_fail=0、copy/search 149/149、600 DPI 视觉 0 坏页/max 0.0（S05 8 页 600 DPI 分块）、前缀/截断 8/8、SimHei 子集嵌入、选中 144/149≥0.7（5 例外同前）；总输出 96,759,597→20,752,765 bytes，增长 78,784,854→2,778,022 bytes；单文件增长 +9.75–10.15MB→**+0.13–0.57MB**。证据 `morph-subset-result.json`/`morph-subset-report.md`。
46. **字体授权关闭（v1.18，项目方决定）**：个人开发者非商用项目、未来不商用；SimHei 个人非商用使用无需正式授权，**不更换字体、不作为 gate/风险项**，后续不再投入；旧报告中“授权硬前提”以 v1.18 决策注记为准；PyMuPDF/SimHei 仅本地 PoC/生产写作器另行评估。
47. **选择框验收标准（v1.18，自定）**：中位/均值 IoU≥0.7 为产品目标；逐行例外记录、不要求 100%；当前 morph_095 达标（中位 .938/均值 .897；144/149≥0.7；5 例外=4 竖排+1 大标题）；任何后续方案不得降低 fit/copy/search/视觉；路径二不启动，除非要求逐行全≥0.7或专项；无需外部签字。
48. **后续安排（v1.18）**：路径一 morph 为排版候选；B 先落地（任务包已开，待实现）；A 保持 PoC/条件准入（生产 writer 未定）；全量样本验证按合适时机扩展，不在本批急做；竖排/大标题例外先记录，按需专项；仅文档/证据更新，未写生产代码/真实 DB/配置，未 push/合并。

**仍待确认的开放项见 §11；未确认项不视为冻结。**

## 1. 目标

让 PilotStd 标准库的 PDF 具备可搜索、可复制文字的能力；对已签名、受保护的 PDF 保持原文件不被修改，保障完整性与合规性；处理结果可追溯、可重试、可恢复，不阻塞归档主流程。

## 2. 整体思路

- A / B 双通道处理。
- 处理异步执行，不阻塞主归档流程。
- 双身份 + 血缘，支持追溯。
- 检索优先复用现有模块/入口，不刻意新增独立入口；但本地正文检索是新增后端能力（见 §10）。
- 先搭框架、明确边界与运行逻辑，再逐层细化实现。

### 2.1 环境与路径原则（v1.5 新增，重要）

- **开发机、Web/Docker、Win 便携版是不同运行环境**：库根、数据目录、DB 各自独立；Web 端通过 `/app/data` 等挂载/环境配置解析（见 docker-compose），开发机不应假设与 Web 同路径、同磁盘或同 DB。
- **禁止硬编码路径**：任何绝对路径（开发机盘符、用户目录、本机候选库目录、DB 路径）都不得写进代码、默认值、迁移、校验器、测试、方案目标或 P0 验收。实现/运维必须从当前环境的现有配置/服务解析 `library_root`、DB/数据目录。
- **按环境分别盘点**：开发机的观察结果不代表 Web/生产；本机某候选目录的 1834/307/25 只是开发机样例，不能作为 Web 的数量/路径目标，Web 需按自身配置/挂载重新 dry-run。
- **第 0 步不是“把配置改成某一个固定路径”**，而是“在当前环境确认配置/挂载是否指向该环境的目标库；不一致则在该环境内备份后修正配置/挂载，并可回滚”。
- **“环境”按部署实例理解**：开发机、Web 测试实例、Web 生产实例、Win 便携版等都可能各自有独立配置/挂载/DB；不能只按“开发机 vs Web”两类粗分，也不能假设同一类环境的两个实例共用数据。
- **P0 只读记录要带上下文**：实例标识（如 dev / web-test / web-prod / win-portable）、配置来源（配置文件 / 环境变量 / 挂载）、解析到的库根与 DB 标识（用配置键或环境内相对标识，不把绝对路径写成代码/方案目标）、时间；计数只是该实例一次快照，不作为其他实例基线；不输出密钥、凭证或敏感信息。
- **不预设路径 ≠ 忽略现有配置**：运行时仍从现有配置/服务/挂载解析；实现不得新增硬编码默认路径或环境分支写死目录；P0 若发现配置与当前实例目标不一致，在实例内备份后修正配置/挂载并保留回滚，不跨实例复制路径。

## 3. 分流规则

按顺序判断：

1. **是否加密 / 受保护**：按 §5.1 权限矩阵；
   - 不可读/需密码/权限不允许 → 跳过（带原因）；
   - 可读且权限允许提取/渲染 → **B 通道**，不进入 A。
2. **是否带签名**（各类数字签名、认证签名等）：有签名 → **B 通道**。
3. **未加密、未签名**：进入 A 预检（结构可安全增量、写入器支持等）；预检不通过 → B 或跳过。
4. **已有文字层判定（逐页）**：
   - 按有效文字数量/覆盖率判定；不是“有任意字符”就算；
   - 全部页面有效文字充足 → **无需改写**（不改 PDF，但仍抽取已有文字并建索引）；
   - 部分页面充足、部分不足 → 仅对不足页面做后续处理（A 或降级 B），记录不足页与被跳过页；
   - 全部不足 → 进入 A 预检/B。

四类出口：**无需改写 / A / B / 跳过或失败**。

> 简言之：加密、签名文件一律不进 A；已有足够文字层的文件不改写但必须建索引。

## 4. A 通道：增量双层化

### 4.1 适用对象

未加密、未签名、结构上允许安全增量修改，且缺有效文字层的 PDF（混合页只处理不足页）。

### 4.2 做法

- 不改变原有页面内容；为不足文字的页面追加不可见文字层；
- 在临时副本上生成双层 PDF；
- 验证通过后原子替换原文件；**替换前原文件始终保持不动**；
- 替换后同步更新当前标识、相关索引、血缘；异常时保留可恢复状态（处理中/可恢复）。

### 4.3 校验要点

- 原字节前缀保持不变：**N = 该文件记录的 original_size（原始字节数），不是配置阈值；禁止用全局 N 或只校验采样前缀**。校验 `sha256(new_file[:original_size]) == 原始 SHA-256`；按 original_size 截断可恢复出与原始文件完全一致的 PDF；
- 页数一致；
- 原有页面视觉不变（新增文字层不可见）；
- 最终文件可正常打开；
- 最终文件能抽出文字、具备可搜索能力。

### 4.4 异常与结果

- 任一校验不通过 → 丢弃临时副本；原文件不变；降级 B 或标记失败；
- 全部目标页成功并通过校验 → 最终状态=已完成，结果类型=A；
- 部分页面成功、部分页面失败 → **部分完成**，结果类型=A；**保留原文件不动**，记录成功页/失败页、可重试；**不用部分文字层先替换当前文件**（全部目标页成功才替换）；
- 失败 → 失败；原文件不变。

> 待细化：部分完成后重试与 A 硬门槛的关系；替换后 DB 更新失败的恢复；见 §11。

## 5. B 通道：只读索引，不改原文件

### 5.1 加密/权限矩阵（本轮已补）

| 情况 | 行为 |
|---|---|
| 允许提取文字，允许渲染 | B：优先抽已有文字；无文字层页做 OCR |
| 允许提取文字，不允许渲染（仅提取、无打印/高质量打印位） | B：只索引已有文字；不做空白检测/OCR；无文字层页记 `RENDER_PERMISSION_DENIED`；全被拒 → `SKIPPED/render_permission_denied`，部分有文字 → `PARTIAL`；不绕过限制（v1.19） |
| 不允许提取，允许渲染 | **默认跳过**：不做 OCR、不绕过提取限制（原因：permission_extract_denied）；只有明确合规许可才按特例处理并记录依据/审批 |
| 两者都不允许 | 跳过（权限限制） |
| 需要密码、无法打开 | 跳过（不可读） |

- “可打开” ≠ “允许提取/渲染”；解密成功也不代表权限允许；PDF 权限位无独立“屏幕渲染”位，渲染许可按打印/高质量打印位保守判断；
- 权限位检查作为独立验收点列入后续任务。

### 5.2 适用对象与做法

- 适用：带签名的 PDF；加密但可读、权限允许提取/渲染的 PDF；A 预检/校验不通过而降级的 PDF。
- 原文件完全不做修改；提取已有文字，无文字层且允许渲染时 OCR；写入文本索引；权限不允许渲染则跳过，不绕过权限限制。
- 提取与索引全部成功 → 已完成，结果类型=B；部分成功 → 部分完成；失败 → 失败；原文件不变。

> v1.19 已定：B 部分成功 → `PARTIAL/B/PARTIALLY_INDEXED`，失败页原因在页级 `error_code`/attempt `error_detail`（job/attempt 的 failure 字段必须 NULL）；允许提取但禁止渲染且无文字层的页 → 记 `RENDER_PERMISSION_DENIED`，不做空白检测/OCR；全部目标页仅因此被拒 → `SKIPPED/NA/NOT_NEEDED`（`skip_reason=render_permission_denied`），部分有文字页 → `PARTIAL`；提取权限被拒 → 无 attempt 的 `SKIPPED`（`extract_permission_denied`）。

### 5.3 B 通道第一实现切片（v1.19，2026-12-27）

- **已实现（未接检索/调度/生产）**：`pilotstd/archive_pdf/b_config.py`（14 个必填阈值/资源参数、规范化快照、`index_version` 绑定配置前缀）、`b_guard.py`（签名/加密/提取/渲染许可只读检测）、`b_extract.py`（PDFium 文本行→页码/重复行/页眉页脚清理→正文行并集覆盖率；低文字页空白检测；RapidOCR/ONNX 适配；逐页判定）、`b_classify.py`（逐页→合法终态/失败分类）、`b_repository.py`（血缘/作业/尝试/页结果/文本索引事务）、`b_channel.py`（`index_pdf` 编排/结果摘要/收口失败回退）。
- **guard 实际口径**：签名 → 允许只读 B；加密需空用户口令 + 提取权限，否则 `SKIPPED` 且无 attempt；允许提取但未置打印/高质量打印位 → 只索引已有文字层，不做空白检测/OCR，低文字页记 `RENDER_PERMISSION_DENIED`。签名/加密标记当前不落 DB 列（只回传摘要 + 跳过原因），后续迁移可补。
- **页级实际口径**：空白页 → `OTHER+EXEMPT+blank_page`（过渡映射，`BLANK` 页型待迁移）；`HAS_TEXT` 页落原始文本行（清理值只用于判定/统计）；**首页低文字非空白页仍标 `COVER` 但 OCR/入索引**（不沿用 A 的封面豁免，避免扫描封面的标准名称/编号从搜索丢失；封面 OCR 0 行同样 `OCR_EMPTY_UNEXPECTED`）；本切片不做 `DRAWING/TABLE/FORM/OTHER` 页型豁免（人工标签不可泛化），这些低文字页会进入 OCR；OCR 行按 `min_ocr_score` 过滤；非空白 OCR 0 行失败；`ocr_max_pages` 后记 `OCR_PAGE_LIMIT_EXCEEDED`。
- **状态/重试**：全豁免 → `SKIPPED/NA/NOT_NEEDED`（全空白 `blank_document`，否则 `no_indexable_pages`）；全目标成功 → `COMPLETED/B/INDEXED`；部分成功 → `PARTIAL/B/PARTIALLY_INDEXED`；全失败 → `FAILED/NA/FAILED`（`ocr_empty_unexpected`/`ocr_engine_error`/`ocr_dependency_missing`/`pdfium_dependency_missing`/`extraction_error`/`index_persist_error` 可重试；`ocr_page_limit_exceeded`/`pdf_parse_error`/`render_permission_denied` 永久）；`COMPLETED/SKIPPED/PROCESSING/FAILED(PERMANENT)` 幂等复用，`PARTIAL`/可重试 `FAILED` 重试只加 attempt；收口单事务写页结果+索引+attempt/job，收口失败回退记可重试失败。进行中 lease 过期接管未实现。
- **验证（本地）**：`tests/unit/archive_pdf` **72 passed**（原 10 + 新 62）；迁移相关回归 **213 passed**；`check_all.sh --fast --guards --ci` exit 0；冻结 A_POC 12 + guard 5 真实只读试跑结果见 §5.4/证据目录（临时库、真实 RapidOCR、源 SHA 复核）。
- **未做/边界**：检索入口合并/排序/高亮/FTS、队列自动重试/管理页面、进行中 lease 恢复、历史回填、A 生产写入器/生产化、真实库/配置/生产部署；不写真实 DB，不 push/合并；A 仍为 PoC/条件准入，B 为默认落地路径。契约 v0.4 §7 为落库口径来源；检索/队列 v0.5 §8（见 §5.5）。
- **语义边界**：本切片进入 B 的已索引文档统一 `result_type=B`（含原生文本/仅已有文字层文档）；是否对“无需改写”原生文本改记 `NOOP` 待状态语义评审。源文件只读由只读字节实现、单测与试跑前后 SHA 复核保证；运行中外部修改未做二次 SHA 校验（下次运行由 `current_path` 冲突拒绝）。

### 5.4 B 第一实现切片真实只读试跑（2026-12-27）

- **样本与配置**：冻结 A_POC 12 样本（89 页）+ guard 5（3 签名/2 加密，252 页）；样本/guard 为 `C:\Temp\archive-pdf-poc-20261227` 的临时副本（非当前标准库）；临时库 `C:\Temp\archive-pdf-b-slice-20261227\b-slice.db`；真实 RapidOCR/ONNX；配置快照哈希 `dfeda4fb8c2fe7dc...`、`index_version=b-text-v1:dfeda4fb8c2fe7dc`、`ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`min_ocr_score=0.5`（其余阈值与阈值 v2 同口径）；未写真实库/配置/生产。
- **A_POC 12**：**12/12 COMPLETED/B/INDEXED**；89 页中索引 86、OCR 53、空白豁免 3、失败 0；索引文本 64,231 字符；耗时 371.2s；12/12 源 SHA 前后一致。S01–S06 纯扫描 48 页全部 OCR/入索引（含 6 个扫描封面，按 §5.3 封面不豁免）；S07/S09 的 3 个空白页 `EXEMPT/blank_page`；S08/S10/S11 已有文字层直接索引；S12（原生文本样本）6 页中 1 页 HAS_TEXT、5 页因 B 的 PDFium 正文行统计低于阈值而 OCR（全部成功）。
- **guard 5**：**5/5 COMPLETED/B/INDEXED**；252 页中索引 240、空白豁免 12、OCR 11、失败 0；索引文本 272,601 字符；耗时 50.7s；5/5 源 SHA 前后一致。GS-01/02/03 均检出签名（`signature_detected=true`、`render_allowed=true`；23 页，索引 19/20/18，空白豁免 4/3/5，OCR 0）；GE-01/02 均检出加密（`encryption_detected=true`；权限值 4294967236/4294965956，空用户口令可读且允许提取/渲染；173/10 页全部索引，GE-01 OCR 11、GE-02 OCR 0）。
- **合计**：17/17 COMPLETED；341 页中索引 326、OCR 64、空白豁免 15、失败 0；索引文本 336,832 字符；总耗时 422.1s；全部源 SHA 不变；无 A 结果（全部 `result_type=B`）。
- **与阈值 v2/A_POC 的差异**：B 索引全部非空白页：在 A_POC 上比“v2 OCR 42 + 封面豁免 6”多 OCR 了 6 个扫描封面，并多 OCR 了 S12 的 5 个低文字页（B 用 PDFium 文本行统计；S12 页面有效字符 3–27、覆盖率 0.01%–0.68%），因此 OCR 53 而非 48；这些差异是 B 的搜索优先口径，不改 A PoC 结论。真实样本未覆盖“需口令/禁提取/仅提取禁渲染/部分失败”，这些由单测夹具覆盖。
- **证据**：`docs/audits/evidence/2026-12-27-archive-pdf-poc/b-channel-slice-result.json`、`b-channel-slice-report.md`、`b-channel-slice-run.log.txt`、`scripts/run_b_slice.py.txt`。试跑只读临时副本；未把样本 PDF 复制进仓库；日志/报告不含 OCR 正文。

### 5.5 本地正文检索入口 + 归档后异步队列（v1.20，2026-12-27）

- **检索入口（第一版只做 Web `/aggregate`）**：`pilotstd/archive_pdf/b_search.py` 只查当前身份/本机存在文件，按空白拆词（≤8）全分词 `LIKE` 命中并转义 `%/_`，同页多 `index_version` 取最新，`LEFT JOIN file_index` 得元数据（缺则 UI 回退 `file_name`）；返回页级 `lineage_id/standard_number/standard_name/status/page_no/snippet/file_name`，默认最多 20 条、片段约 120 字符，不含路径/PDF 字节/整页正文；第一版不做 FTS/中文分词。
- **API/打开路由**：`GET /api/query/aggregate` 新增 `local_pdf_hits[]` 与 `stats.local_pdf_hits`（外部 `items/sites/reason` 语义不变）；`GET /api/query/local-pdf/{lineage_id}` 只按 lineage 取当前路径，复核允许库根/ACTIVE/存在 PDF 后内联返回（`no-store`），越界/缺失/非 ACTIVE 统一 404；文件响应豁免清单已同步 `scripts/check_response_model_coverage.py`、`docs/governance/gates.md`/`README.md`。
- **Web**：新增 `AggregateLocalPdfHits.vue`，在外部合并/分组结果之后、空状态之前展示；常驻覆盖范围提示“本地正文检索覆盖已处理文件；历史文件未索引”；外部与本地都无命中才显示空状态；`snippet` 仅插值；打开链接使用同源 `/api/query/local-pdf/{encodeURIComponent(lineage_id)}#page=N`；旧后端无字段时隐藏；三语 key 同步。（**v1.20 历史口径；v1.29 已改为两主标签 + “已处理及已回填”新提示，见 §5.12。**）
- **异步队列（不新增表/迁移）**：`archive_pdf_job` 的 PENDING 行即队列项；`_archive_pdf_hook.py` 在 `register_moved_standards`（moved>0 路径，含 notify=False）把 `outcome∈{moved,word_mirrored}` 且 `.pdf` 的目标入队（只做字节哈希+血缘/PENDING 作业，不 OCR、不建 attempt；钩子异常只告警）。入队幂等；关闭 `archive_pdf.queue.enabled` 则不入队。
- **worker**：`b_queue.drain_pending_jobs` 按 job 快照还原并校验配置哈希后调用 `index_pdf`（PENDING→PROCESSING 单事务认领，多 worker/重复扫描安全）；`b_worker.start_queue_worker` 为进程内单例守护线程，Web 在 Docker lifespan 启动/关闭停止，Win 在 manager 就绪后启动；CLI 仅入队待下次 Web/Win 启动消费。源缺失 → `SKIPPED/source_unavailable`，血缘冲突 → `SKIPPED/lineage_conflict`，未预期异常保留 PENDING。
- **配置**：`FACTORY_DEFAULTS` 新增 `archive_pdf.b.*` 14 键 + `archive_pdf.queue.*` 4 键 + `archive_pdf.search.*` 3 键；`b_settings.py` 统一读取/校验/组装，`CONFIG_DEFAULTS` 与 `FACTORY_DEFAULTS` 同键同值；`BChannelConfig` 仍无默认值。默认值：`ocr_dpi=200`、`ocr_max_side=2400`、`ocr_max_pages=200`、`queue.enabled/worker_enabled=true`、`poll=5s`、`batch=10`、`search.enabled=true`、`limit=20`、`snippet=120`。
- **验证（本地）**：`tests/unit/archive_pdf` **94 passed**（原 10 + 新 84；本轮新增 settings/search/queue 22）；`tests/test_query_aggregate_local.py` **5 passed**；`tests/unit/manager/organize/test_organize_handler.py` 新增归档钩子 1 例；Web 新增 17 例，全量 vitest **1547 passed**、type-check/lint/build 通过；迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**。
- **真实路径验证**：临时库 + 冻结副本，S01/S08/S12/GS-01 入队 4 个 PENDING，worker 真实 RapidOCR 消费；**4/4 COMPLETED/B/INDEXED**、失败 0、源 SHA 不变；41 页中索引 37、OCR 12、空白豁免 4，耗时 78.5s。查询：`企业安全文化` 5 命中（S01）、`热轧带肋钢筋` 5（GS-01）、`公称直径` 13（S12+GS-01）、不存在词 0；本地 PDF 路由 200、`inline; filename="S01.pdf"`、`no-store`、字节与源一致。证据：`retrieval-queue-result.json`、`retrieval-queue-report.md`、`retrieval-queue-run.log.txt`、`scripts/run_retrieval_queue_validation.py.txt`。
- **验证边界**：本验证直接调用 `enqueue_archived_paths`，未走完整 `archive_standards` 文件搬移（归档钩子调用由单测覆盖）；临时库未写 `file_index` 元数据（命中标准号/名称/状态为空，元数据 join 由单测覆盖）；未覆盖 Win 聚合入口/FTS/合并排序/队列自动重试/PROCESSING lease。**v1.21 已补完整 `archive_standards`→入队→worker 端到端验证与 `file_index` 元数据 join 实测，见 §5.6。**
- **本切片未做**：FTS/中文分词、本地与外部合并排序/高亮、Win 聚合搜索/本地检索框、队列自动重试/管理页面、PROCESSING/lease 接管、历史回填、A 生产写入器、真实库/配置/生产部署；不新增迁移、不写真实 DB，不 push/合并。契约 v0.5 §8、任务包 `2026-12-27-archive-pdf-retrieval-queue-task-package.md`。

### 5.6 完整归档 → 自动入队 → worker 端到端验证（v1.21，2026-12-27）

- **方法**：临时实例（`%TEMP%/archive-pdf-archive-e2e-20261227`）通过 `host_paths.configure_static` 隔离 config/data/logs/library；真实 `StandardManager` 对复制进临时 inbox 的 4 份冻结样本（S01/S08/S12/GS-01）走真实 `scan_directory` → `archive_standards(notify=False, context=系统上下文)`；归档完成后检查 PENDING 入队，再启动真实 `b_worker.start_queue_worker`（默认配置/RapidOCR，poll 0.5s）消费，最后由真实临时库验证本地检索、`/aggregate` 与本地 PDF 路由。未改产品代码、未写真实库/配置/生产。
- **归档与入队**：扫描识别 4 份；**moved=4 / failed=0**（0.08s）；源文件从 inbox 搬入临时库，`file_index` 实际写入 4 行元数据（`AQ 9004-2025`、`GB 1499.2-2024`、`GB/T 9019-2015`、`HG/T 20646.4-1999`，状态均为“现行”）；钩子自动创建 **4 个 PENDING 作业、0 attempt、0 文本索引行**（入队不 OCR）；4 个 lineage 均为 ACTIVE。
- **worker 消费**：**4/4 COMPLETED/B/INDEXED**、失败 0、每作业 attempt=1；41 页中索引 37、OCR 12、空白豁免 4、索引字符 24,854；worker 耗时 **72.03s**（端到端 73.89s）；配置快照 `dfeda4fb8c2fe7dc...`；归档目标 SHA 与冻结原件一致，冻结原件 SHA/大小不变。
- **本地检索（真实 `file_index` join）**：`企业安全文化` 5 命中（AQ 9004-2025）、`热轧带肋钢筋` 5（GB 1499.2-2024）、`公称直径` 13（GB/T 9019-2015 + GB 1499.2-2024）、`管道材料` 5（HG/T 20646.4-1999）、不存在词 0；命中均带标准号/名称/“现行”，片段含查询词，且响应不含路径字段（证据不落正文片段）。
- **聚合接口与打开路由**：`GET /api/query/aggregate`（外部站点用空替身、不发网络）返回 HTTP 200、`items=[]`、`local_pdf_hits=5`、`stats.local_pdf_hits=5`，首条为 AQ 9004-2025 / 企业安全文化建设指南 / 现行；4 个 lineage 的 `GET /api/query/local-pdf/{id}` 均 200、`application/pdf`、`inline`、`Cache-Control: no-store`，返回字节与归档目标一致（1,765,706 / 2,646,483 / 156,766 / 114,268 bytes）。
- **自动化回归**：新增 `tests/unit/archive_pdf/test_archive_pdf_archive_e2e.py`：真实 `OrganizerService` 搬移文字层 PDF → 真实 `archive_standards` 钩子入队 PENDING → `drain_pending_jobs` → 本地命中带标准号/名称/状态；1 passed；`tests/unit/archive_pdf` 合计 **95 passed**。所选检索/归档回归 **174 passed**、迁移相关回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅剩 2 条既有 LANG 警告）。
- **边界**：仍为临时实例；未覆盖目标部署实例/Win 真实入口/Web 构建产物；`/aggregate` 的外部站点用空替身（验证附加本地命中的契约，不验证外部网络）；本次走 `notify=False` 批量归档路径（与默认路径共用同一钩子调用点，通知发送不在本验证范围）；未覆盖 FTS、合并排序/高亮、队列自动重试、PROCESSING lease。
- **证据**：`docs/audits/evidence/2026-12-27-archive-pdf-poc/archive-e2e-result.json`、`archive-e2e-report.md`、`archive-e2e-run.log.txt`、`scripts/run_archive_queue_e2e_validation.py.txt`。

### 5.7 B 全量 30 样本 / 页型豁免评估（v1.22，2026-12-27）

- **执行依据与性质**：`EXECUTION_BOUNDARY.md` v1.1（审核通过；完成版 v1.2）。评估轮，不改 B 行为/生产代码/schema/契约语义/配置/归档命名；候选页型豁免只在证据中离线标记，不写 `archive_pdf_page_result`/`archive_pdf_text_index`、不删索引。详细报告 `b-full-30-samples-report.md`。
- **方法**：30 份冻结副本/630 页；参考页型来自阈值 v2 PoC（不是 B 输出、不是生产分类器；FORM=0）；每样本独立子进程 + 独立临时 DB，串行调用现有 `index_pdf`（默认配置 `dfeda4fb8c2fe7dc...`）；单样本超时 1500s、RSS 2GB、总耗时 3600s 告警/7200s 上限；每完成 1 个样本落检查点；不使用 worker/队列（v1.21 已单独验证）。
- **实际结果**：**30/30 评估完成**（0 超时/0 OOM/0 EVAL_ERROR）；B **28 COMPLETED + 2 PARTIAL**，全部 `result_type=B`；28 `INDEXED` + 2 `PARTIALLY_INDEXED`。630 页中 `HAS_TEXT=385`、`OCR_REQUIRED=237`、OCR 尝试 237、成功 234、失败 3、空白豁免 8；索引页 **619**、索引字符 **514,226**。3 个 OCR 失败为 SCAN 页（S25 p5、S28 p2/p4，`OCR_EMPTY_UNEXPECTED`），对应 S25/S28 `PARTIAL/B/PARTIALLY_INDEXED`，job failure 字段为 NULL。逐样本耗时和 1,266.07s、墙钟 21m07s；最大 S14 461.65s；最大 RSS 919.5MB（S04）；源文件 SHA 全部不变。
- **候选豁免（离线假设）**：**179 页** = DRAWING 174（S13 23 / S14 90 / S15 61）+ TABLE 4（S16）+ OTHER 1（S23）+ FORM 0；179 页**全部 OCR 成功、全部索引、无一 0 行**；字符中位 682、最小 112、最大 2,369。若豁免：索引页 619→440、索引字符 514,226→**359,336**（−154,890，−30.12%）、OCR 页 237→58；3 个 SCAN 失败仍在，S25/S28 仍 PARTIAL。DRAWING 174 页 OCR 文本 153,725 字符（占 29.89%，页均 883.5）；TABLE 15/19、OTHER 69/70 已有正文，整类豁免会损失更多。
- **结论**：**不采纳 DRAWING/TABLE/FORM/OTHER 页型豁免，维持现行 B 行为**。候选页均非 OCR 空/失败页，豁免会删除约三成索引字符且不解决 OCR 失败；无生产页型分类器，参考标签为 PoC 口径；FORM=0 样本未验证、不结论。原草案的“图形占比>80%”等不可执行阈值已废弃。若未来重访，需独立任务：可复现分类器 + 标注样本（含 FORM）+ 检索相关性/价值评审 + 损失门槛/回滚。
- **测试/门禁**：新增 `tests/unit/archive_pdf/test_archive_pdf_b_full30_evidence.py` 4 例（30/630 契约、B 现行规则、候选规则复算、汇总一致、无正文键）；`tests/unit/archive_pdf` **99 passed**；`tests/test_query_aggregate_local.py` **5 passed**；所选检索/归档回归 **178 passed**；迁移回归 **141 passed**；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）；无生产代码改动（`git diff --name-only 3c4649b2 -- pilotstd docker web scripts` 为空）。
- **证据**：`b-full-30-samples-result.json`、`b-full-30-samples-report.md`、`b-full-30-progress-checkpoint.json`、`b-full-30-preflight.json`、`b-full-30-run.log.txt`、`scripts/run_b_full30_exemption_eval.py.txt`。
- **边界**：样本非随机、含较多图纸/表格/课件，不能外推全库；参考标签非人工逐页真值；字符数≠检索价值；FORM 无样本；候选为离线假设非实际豁免；未做 FTS/合并排序/Win/Web/真实实例/生产部署。契约 v0.6 仅追加验证记录，数据模型语义未变。

### 5.8 主线 M1 · Win 端真实入口验证（v1.23，2026-12-28，方案 A）

- **范围与依据**：主线任务包 v1.0 + 2026-12-28 用户确认方案 A；开发机隔离临时 worktree `C:\Temp\pilotstd-m1-win-20261228`（detached `e516c7ee`），真实 `main.py` GUI + CUA；**本地检索/打开 PDF 移出 M1，归 M2 Web**。不改生产代码/schema/契约/真实配置。
- **实际链路**：启动自检→窗口→B worker 启动（poll=5s）；CUA 导入 `m1-inbox`（S08/S12 冻结副本）→扫描 2/2→**未查询直接归档**；“保存完成”显示“已归档 2 个文件，跳过 0 个”；入队 `created=2 existing=0 errors=0`；等待终态后关闭，无残留 PENDING/PROCESSING。2/2 `COMPLETED/B/INDEXED`、attempt=1；`archive_pdf_text_index=11`（S12 6 + S08 5）、3,911 字符；`file_index=2`、lineage=2；目标 SHA 与冻结原件一致；冻结原件未变；inbox 清空。CUA 全程使用，未降级 pytest-qt。
- **聚合搜索/快捷键**：工具栏“聚合搜索”按钮与“工具→聚合搜索”菜单可打开窗口；窗口只有“合并结果/站点明细”，**无本地正文命中区、无打开本地 PDF 回调**；全仓无 `QShortcut/QKeySequence/setShortcut`，工具菜单无快捷键标注；输入框 Enter 仅触发外部聚合搜索→`start_search`。**未发现已绑定键盘快捷键**；如产品预期有快捷键需后续确认/补绑。
- **缺口/后续**：Win 本地命中/打开 PDF 缺口记入 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`（待排期，不计 M1 失败）；**Win 关闭流程未停止 B queue worker**并入 M4；M1 已等终态再退出，未产生 PROCESSING 脏数据。退出时 `atexit` LogHandler 销毁 `RuntimeError` 为既有 PyQt 兼容噪声，进程退出码 0、无业务残留。
- **测试/门禁**：本事项无生产代码/测试改动；`tests/unit/archive_pdf` 99 passed、`tests/test_query_aggregate_local.py` 5 passed、`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG 警告）；`git diff --name-only e516c7ee -- pilotstd docker web scripts` 为空（已复核）。
- **证据**：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m1/m1-win-entry-report.md`、`m1-win-entry-result.json`、`m1-log-excerpt.txt`、`screenshots/`；M1 规格 v1.0→v1.1；任务包 v1.0→v1.1；契约不变（v0.6）。

### 5.9 主线 M2 · Web 构建产物验证（v1.24，2026-12-28）

- **范围与依据**：主线任务包 v1.1 + M2 执行规格；开发机隔离临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（detached `a3fec5e3`）＋本机 `uvicorn docker.app:app --host 127.0.0.1 --port 18765` 挂载真实 `web/dist`；Playwright 1.62.0 + Chromium `channel="chromium"`（headless）真实表单登录 → `/aggregate` → 本地正文命中 → 打开本地 PDF。**不是 Docker/目标 Web 部署验证**；不改生产代码/schema/契约/真实配置；M1 数据只读复制，不重新 OCR。
- **Web 四件套与 dist**：type-check 0（10.8s）、lint 0（13.0s；0 errors / 393 既有 warnings）、test 0（137.9s；180 文件 / 1547 例通过）、build 0（尝试 1：17.3s）。**构建期 env 发现**：既有 `web/dist` 与无 env 构建一致（`8906e75e…`，89 文件 / 2,750,732 字节），但 PROD 下因缺少 `VITE_SUPERUSER_USERNAME` 触发 G-028 抛错白屏（`web/src/main.ts:114-118`）；CI Docker 构建作业显式注入 `VITE_SUPERUSER_USERNAME=superadmin`（`.github/workflows/ci.yml:1513-1522`；`.env.example` 同值）。按 CI 口径 `CI=1 VITE_SUPERUSER_USERNAME=superadmin` 重建（14.2s），最终 dist **`3cc744b5…`**（89 文件 / 2,750,575 字节，`index.html` SHA `aa8b906e…`）；复制到临时 worktree 后哈希一致并挂载。建议后续补本地构建文档/脚本（不阻塞 M2）。
- **实例与数据**：临时 worktree/data/logs/library/dist 隔离；临时 `SUPERUSER=superadmin`；仅 uvicorn 进程黑洞代理隔离出站；health 200（`status=ok`、`schema_version=101`、`version=unknown`）；`/` 与 8 个资产字节哈希与 dist 一致（9/9）。M1 DB 用 SQLite backup 只读复制，库复制为 `m2-library`；重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行；`original_path_at_ingest` 保留历史来源；复制后 integrity ok、11 行 / 3,911 字符、2 作业 COMPLETED/B/INDEXED；M1 源 DB SHA 保持 `76903f0d…`。
- **真实浏览器**：Playwright 表单登录 `POST /api/login` 200（`superadmin`/`admin`/`must_change_password=false`）→ 侧边栏进入 `/aggregate`；查询 `管道材料` 5 条（S08，5,103ms）、`公称直径` 6 条（S12，5,099ms）、`ZZZ不存在的检索词` 0 条（空态，5,070ms）；`local_pdf_hits`/`stats.local_pdf_hits`、DOM 标题/计数/卡片/首卡页码/`#page=N`/`target=_blank`/`rel=noopener`/空态断言全部通过。外部站点经黑洞代理隔离（`items=0`、`sites_ok=6/6` 为应用口径，不评估外部可达性/正确性）。
- **本地 PDF 路由**：两条首条命中点击均新标签打开 `…/api/query/local-pdf/{lineage_id}#page=4`、无下载；浏览器侧响应 200/`application/pdf`/`inline`/`no-store`；同一浏览器上下文原始请求 S08 114,268 字节 SHA `c1e75b03…`、S12 156,766 字节 SHA `968c4749…`，与冻结原件一致、`%PDF-`；PDF viewer 扩展 frame 出现；查看器渲染以本地临时截图（含正文，未入证据）确认 4/5 页。
- **断言/后置**：59/59 通过；运行后临时库 2 作业仍 COMPLETED/B/INDEXED、11 行 / 3,911 字符、`file_index=2`、无 PENDING/PROCESSING；目标 SHA 不变；主工作树/主工作区 `data/` 未写入；`git diff a3fec5e3 -- pilotstd docker web scripts` 为空；端口已释放。证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m2/`（报告、build/web JSON、脱敏日志、e2e 脚本、截图）。
- **边界**：未验证 Docker、HTTPS/反代/子路径、目标部署实例、外部站点可达性/正确性、Win、通知、历史回填、FTS、大库性能；临时库未复制 `.fernet_key`（渠道密文解密告警，通知关闭）；`web/dist` 为未跟踪构建产物（主工作树已更新为最终构建；旧 dist 备份在 `%TEMP%`；`web/stats.html` 已删；`web/pnpm-workspace.yaml` 不存在）。M2 规格 v1.0→v1.1；任务包 v1.2；契约 v0.6 不变。

### 5.10 主线 M3 · FTS 评估（v1.25，2026-12-28）

- **范围与依据**：主线任务包 v1.2 + M3 执行规格；开发机评估轮（不改生产代码/schema/契约/依赖，不写 FTS 入契约）；临时根 `C:\Temp\pilotstd-m3-fts-20261228\`；冻结样本只读。
- **30 样本合并库重建**：真实 B（`index_pdf`、真实 RapidOCR、默认配置；逐样本独立子进程+检查点）30/30 完成，**与基线逐项一致**：630 页、28 COMPLETED + 2 PARTIAL、619 页/514,226 字符、`HAS_TEXT=385`/`OCR_REQUIRED=237`/OCR 尝试 237/成功 234/失败 3/空白豁免 8、失败页 S25 p5 + S28 p2/p4（`OCR_EMPTY_UNEXPECTED`）、config `dfeda4fb…`、`file_index=30`（文件名解析 seed：16 解析/14 无标准号）；`integrity_check=ok`；墙钟 21m51s、最大 S14 490.17s；源 SHA 未变。
- **查询/对照臂**：37 条固定查询（中文长词 12 / 中文短词 6 / 多词长 5 / 混合短 3 / ASCII 5 / 通配符转义 3 / 负例 3；12 条短词回退）；`LIKE-prod`（生产函数，160 行窗口）、`LIKE-exhaustive`（无窗口真值）、`FTS-all`、`FTS-prodlike`（FTS+同 160 窗口）；external-content FTS5 `trigram case_sensitive 0 remove_diacritics 0`；两臂共用现有评分/排序/limit=20。
- **一致性/排序**：FTS-all vs LIKE-exhaustive 三规模 37/37 集合一致（0 缺失/0 新增）、Top-20 顺序 37/37 一致；FTS-prodlike vs LIKE-prod Top-20 37/37 一致。
- **窗口截断（主发现）**：LIKE-prod 相对 LIKE-exhaustive：30x 2/37 查询丢失 213/1,131 页（18.83%）、Top-20 一致 35/37；10x 10/37 丢失 8,330/11,310（73.65%）、平均 Top-20 重叠 0.8257；50x 28/37 丢失 51,470/56,550（91.02%）、平均重叠 0.3081、一致 10/37。FTS-prodlike 窗口页数与 LIKE-prod 相同（918/2,980/5,080），**FTS 不修复截断**。
- **时延（e2e p50/p95 ms）**：30x 全部 3.144/22.048 → 1.316/22.219（FTS 路径 2.928/6.810 → 0.833/4.750）；10x 89.388/113.424 → 10.780/111.912（FTS 路径 88.149/100.439 → 6.178/24.169）；50x 426.552/445.929 → 39.171/444.534（FTS 路径 421.997/442.491 → 26.615/70.603）。12/37 短词回退仍走 LIKE（50x 约 431–457ms，主导整体 p95）。
- **索引/体积**：30x rebuild 0.194s、2.95→5.22MB（1.77×）；10x 3.34s、18.18→35.30MB（1.94×）；50x 19.06s、85.88→167.63MB（1.95×，+81.75MB）；dbstat 未启用，按 VACUUM 后文件字节/页数口径。合成 10x/50x：300/1,500 文档、6,190/30,950 文本行、硬链接、计数核对 true；仅测趋势。
- **哨兵**：48/48 通过；引号/操作符/通配符转义/短词回退/8 词/缺失文件/非 ACTIVE/无元数据/同页多 index_version 两臂一致；唯一系统性差异为 FTS Unicode casefold 宽于 LIKE（`Café/CAFÉ/café/RÉSUMÉ` 4 例）；`remove_diacritics=0`。
- **结论**：**当前 30 样本规模下不直接采用 FTS**（LIKE 已很快；FTS 不解决主瓶颈窗口截断；短词仍回退；DB 体积约 +95%）；若未来规模/时延成为现实问题，**值得另立实现评估**——须同时评估窗口/去重/排序、短词策略、索引回填/维护/体积、Unicode casefold 策略与真实库/查询日志。既有同页多 index_version 旧版本返回行为与 FTS 无关，两臂一致，未修改。
- **测试/门禁/证据**：无生产代码/测试改动；`tests/unit/archive_pdf` 99 + `tests/test_query_aggregate_local.py` 5 = 104 passed；`check_all.sh --fast --guards --ci` exit 0（仅 2 条既有 LANG）；证据 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m3/`（报告、result、corpus manifest、queries、sentinel、run log、scripts）；M3 规格 v1.1；任务包保持 v1.2（M4 后升 v1.3）；契约 v0.6 不变。

### 5.11 主线 M4 · 队列可靠性设计与实现（v1.26，2026-12-28）

- **范围与依据**：主线任务包 v1.2 + M4 执行规格 v1.0（已确认策略：自动重试 3 次/间隔 30/60/120s、lease 1800s/续期 600s、启动回收过期 lease、fencing、Win 关闭停 worker、通知默认复用 `archive_failed`、不新增事件/表/接口）；开发机实现 + 临时实例验证；不改 schema/迁移/表/列/接口/配置键；不写真实库/配置/生产；不 push/合并。
- **实现（生产代码）**：新增 `b_retry.py`（策略常量与到期/耗尽纯函数）、`b_lease.py`（owner/TTL context、`AttemptFencedError`、`LeaseHeartbeat`、`recover_expired_leases`、`assert_attempt_active`）、`b_attempt.py`（从 `b_repository` 拆出的 `begin_attempt`，写 lease）、`b_notify.py`（`archive_failed` 载荷与发送）；修改 `b_repository`（耗尽门禁、fencing、调用 `begin_attempt`）、`b_channel`（`AttemptFencedError` 透传）、`b_queue`（重试候选、lease/心跳、fenced 处理、终态通知、summary 增补）、`b_worker`（启动回收、参数透传、幂等停止）；Win `_network_ops` 注入 `notification_mgr.send_event`、`_window_lifecycle._quit_app` 停止 B worker、`_actions_ops` 备份恢复路径停止 B worker。`docker/app.py`、`b_settings.py`、schema/迁移、web/scripts 未改；G-010 有效行数（最终）：`b_channel` 388、`b_repository` 369、`b_queue` 252、`b_worker` 149、`b_retry` 87、`b_lease` 309、`b_attempt` 48、`b_notify` 79（均 <400）。
- **测试**：新增 4 个单测文件 21 例（重试/耗尽/候选/通知、lease/心跳/回收/fencing、通知载荷/构建器、Win 宿主接线含真实 worker 线程停止）；新增 GUI 真实窗口测试 `tests/gui/test_archive_pdf_m4_shutdown.py`；`tests/unit/archive_pdf + tests/test_query_aggregate_local.py` **125 passed**；GUI 选中 **10 passed**；ruff 全部相关文件通过；`check_all.sh --fast --guards --ci` 见提交前门禁（仅 2 条既有 LANG）。
- **真实临时实例**（`C:\Temp\pilotstd-m4-20261228\`；真实 `Database` + 真实 worker 线程 + 真实 `index_pdf`；故障注入仅 OCR 失败/慢返回）：**17/17 断言通过**——自动重试 attempt1 10:00:00 失败→29s 无新尝试/无通知→attempt2 10:00:30→attempt3 10:01:30→attempt4 10:03:30 最终 `FAILED/NA/FAILED`（`ocr_engine_error`），仅 1 条 `archive_failed`（`count=1`、`job/state=FAILED/reason/at`），耗尽后无第 5 次、直接 `index_pdf` 幂等复用；启动回收过期 attempt（旧 `lease_expired/RETRYABLE`、job `PENDING` count=2、无通知→worker attempt2 完成 `COMPLETED/B/INDEXED`）；无 lease 历史 `PROCESSING` 保持不被接管；旧 attempt 伪 `finalize_run` 抛 `AttemptFencedError` 且 job/attempt/文本行/页结果未被覆盖；真实 worker 心跳（TTL=3s、interval=0.15s、慢 OCR）lease 到期前移、停止后不变；源 SHA 未变。
- **已知折中/残余**：`stop_queue_worker` 仅等 5s，超时后 mid-OCR attempt 留 `PROCESSING`，待 lease 1800s 过期由下次启动回收；无运行期周期回收/无多 worker 协调/无强制中断 OCR；通知复用 `archive_failed`（PARTIAL 标题“归档失败”；Web 铃铛可见性受既有通知/渠道约束；默认 `notification.enabled=false`；无 outbox/去重/崩溃补发；直接 `index_pdf`/CLI 不通知；未真实配置外部渠道投递；Win 未另用 CUA 桌面复跑关闭）；重试间隔用逻辑时钟、心跳真实墙钟但缩短 TTL；未做管理页面/人工重试 API/观测面板/schema 新列/生产部署；既有同页多 `index_version` 旧版本返回（M3 哨兵）未修。详见 `m4/m4-queue-reliability-report.md` §8。
- **证据/版本**：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m4/{m4-queue-reliability-report.md,m4-queue-reliability-result.json,m4-run.log.txt,scripts/m4-real-validate.py.txt}`；契约 v0.6→v0.7（§10）；任务包 v1.2→v1.3（M3+M4 合并里程碑）；M4 规格 v1.0→v1.1。

### 5.12 后续项 · Win 聚合搜索本地正文命中与打开本地 PDF（v1.27，2026-12-28；v1.29 收口）

- **来源与确认**：M1 方案 A 确认的 Win 缺口（原记入 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`，不阻塞 M1、不计 M1 失败）；2026-12-28 用户选择推进本项并确认**不新增快捷键**。桌面端无 Web 路由，打开方式采用系统默认 PDF 查看器。
- **边界**：授权改动仅 `pilotstd/ui/pages/aggregate_local_pdf.py`（新增）、`pilotstd/ui/pages/aggregate_search.py`、`pilotstd/ui/workers/aggregate.py`、三语 `pilotstd/i18n/*.json`；不改 schema/接口/事件/配置键/通知结构/Web/Docker/`archive_pdf` 检索与队列生产逻辑；契约 v0.7 不变；任务包 v1.3 不变（本项为后续单独事项）。
- **实现**：`LocalPdfHitsPanel`（标题/计数、覆盖提示、状态行、6 列表格：标准号/文件、名称、状态、页码、命中片段、文件名；打开按钮/双击）、`LocalPdfSearchWorker`（只读 SQLite、协作式停止、迟到结果丢弃）、`resolve_local_pdf_path`/`open_local_pdf`（DB `file_status=ACTIVE` + `.pdf` + 允许根 + 存在 → `QDesktopServices.openUrl(QUrl.fromLocalFile)`；不接受 UI 传路径、不显示路径）；`AggregateSearchDialog` 新增第三页签并接入开始/停止；三语 24 个新键。`aggregate_search.py` 有效行 396→**399**（G-010 安全）；移除 2 个仅供本文件使用的列常量改用 `render` 常量。
- **行为**：本地检索先于外部服务装配/禁用判断启动，独立 QThread；外部失败/禁用/装配失败不清空本地，本地失败/空/慢不阻断外部；覆盖提示在命中/空/失败/禁用/不可用时均可见；空/错误/禁用/不可用/取消与缺字段回退均实现；打开失败只在本地分区给可见提示；页码仅展示、不保证系统查看器自动跳页。
- **测试/门禁**：新增 `tests/gui/test_aggregate_local_pdf.py` 8 例（真实 `Database`+`index_pdf` 文本索引、路径校验、状态/回退、打开/取消、对话框集成）；相关回归 **69 passed**（基线 61+8）；i18n completeness 8 passed；ruff 通过；`check_all.sh --fast --guards --ci` exit 0；首轮门禁仅 G-012 报新面板 `_search()` 缺注释，补后通过。
- **真实 Win 入口**（`C:\Temp\pilotstd-win-aggregate-20261228`；CUA 真实 `main.py`；复制 M1 库/DB 并重写路径；未写 M1 库/真实库）：三页签存在；`管道材料` 本地 **5 条**、`公称直径` **6 条**、`ZZZ不存在的检索词` **0 条**（“共 0 条/本地正文未命中”/打开按钮禁用）；覆盖提示常驻；外部摘要 21/17/2 条（应用口径）不影响本地；打开后系统默认查看器 SumatraPDF 分别打开 HGT 20646.4-1999 与 GBT 9019-2015（关闭后重开核对进程命令行）；库/DB 未变（2 作业 COMPLETED、11 行/3,911 字符、PDF SHA 与 M1 一致）；两轮退出码 0、无残留进程。
- **残余/限制**：开发机临时实例非打包 exe/目标部署；查看器内部渲染/跳页未验证（CUA 对 SumatraPDF 访问未授权，改用只读进程命令行核对目标文件）；截图片段列已遮挡（正文/片段不入证据）；外部站点结果不评估正确性；日志有既有 `atexit` LogHandler `RuntimeError` 与 CUA 交互期间 `Windows fatal exception: code 0x8001010d`（应用未退出，未定位根因）；不新增快捷键；覆盖提示为静态文案、无索引覆盖率统计；历史文件未索引；未做应用内 PDF 查看器。
- **合并门禁（2026-12-29 用户修正，v1.28）**：本项残余与“补充识别”共 **23 项**（P1×4、P2×10、P3×9）**全部为合并前置条件**，不再区分阻塞/非阻塞；实施类须完成并归档，决策类（P2-02 应用内查看器、P3-02 本地命中是否参与外部合并排序等）结论落纸即闭环，**P2-06 历史文件全量回填必须实施完成**；任何一项未达到完成标准、未归档、未回写清单，均不得合并。清单 v1.1：`docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`；批次 G0/G1/G2/G3 均在合并前执行，批次只决定顺序，不是跳过依据。
- **证据/版本**：`docs/audits/evidence/2026-12-28-win-aggregate-local-hits/{README.md,win-agg-report.md,win-agg-result.json,win-agg-log-excerpt.txt,screenshots/}`；backlog 完成记录；执行规格 `2026-12-28-archive-pdf-win-aggregate-local-hits-execution-boundary.md` v1.0→v1.1；方案 v1.26→v1.27；实施提交 `921a1b5c`。

#### v1.29 收口（2026-12-29）

- **状态**：残余 23 项（P1×4、P2×10、P3×9）**全部闭环**——完成标准核对、证据归档、清单 v1.2 回写，逐项见 closure report §3；`P2-06` 历史文件全量回填**已实施**（不再是开放项）。**未 push、未合并 main、未部署、未写真实库/配置/生产**。
- **提交**：实现 `bc9d8a42`；修复 `04308ba1`；测试 `a256acd4`（P2-09）；文档随 root 收口提交（见 `git log`）。最终 exe 由 packaging 从 `04308ba1` 重建；路径/SHA/DB 矩阵以更新后的 `p1-01-packaging/README.md` 与 closure report §4.6 为准（旧 `bc9d8a42` 构建已 superseded）。
- **检索/回填**：`b_search.py` 去掉 160 行预取窗口，全量流式候选；每页按 `indexed_at DESC, id DESC` 先取最新版本再匹配/评分（P2-10）；`cancel_event`/`timeout_seconds`（SQLite progress handler）+ `SearchCancelledError`/`SearchTimeoutError`；新增 `b_coverage.py`（`local_pdf_coverage`：active PDF 总数/已索引、页/字符、B 作业计数）与 `b_backfill.py` + CLI `archive-pdf-backfill`（只读 PDF、只写五表/状态、dry-run/断点/限速/批次/脱敏报告、幂等；不重试既有失败页）。G-010 最终有效行：`b_search.py` 281、`b_backfill.py` 398、`b_coverage.py` 72、`cli/commands/archive_pdf.py` 161。
- **API**：`GET /api/query/aggregate` 新增 `stats.local_pdf_state`（`ok|disabled|unavailable|timeout|error` + `error`）与 `stats.local_pdf_coverage`（DB 缺失/异常为 `null`）；旧 `stats.local_pdf_hits`/`local_pdf_hits` 保留；本地 10s 超时/异常不阻断外部。
- **Win**：`aggregate_search.py` 两主标签“外部查询结果 / 本地查询结果”，外部内嵌“结果列表 / 站点信息”二级页签（`aggregate_search_tabs.py`）；本地面板（`aggregate_local_pdf.py` + 拆出的 `aggregate_local_pdf_support.py`）含刷新/独立取消/重试/超时与错误分类/tooltip/可访问名称；`workers/aggregate.py` 取消/超时 + `contextvars.copy_context()` 让 worker 内 i18n 与界面语言一致；`BaseTable.setTabKeyNavigation(False)` 使正向 Tab 可达刷新/打开/关闭，方向键仍导航单元格；`_run_main.py` `aboutToQuit` 关闭 LogHandler + `logging.shutdown()` + 移除 `_handlerList` 弱引用（P3-04）。G-010 最终有效行：`aggregate_search.py` **386**、`aggregate_local_pdf.py` **385**、`aggregate_local_pdf_support.py` 94、`aggregate_search_tabs.py` 46、`aggregate_search_semantics.py` 178、`workers/aggregate.py` 126（均 <400）。
- **Web**：`AggregateSearchView.vue` 两主标签；`AggregateExternalResults.vue`（外部结果 + 站点二级）；`AggregateLocalPdfHits.vue`（`local_pdf_state` 五态展示/重试、覆盖率、刷新局部 loading、旧后端隐藏本地）；三语 locale、`stdStatus.ts`、`types/api.ts`；Vitest 184 文件/1580 例、type-check/lint/build 通过。
- **打包/迁移 checksum**：`desktop/PilotStd.spec` 新增 `pilotstd/llm/prompts`（修复打包 `--cli` 缺 prompts 崩溃）与 `pilotstd/core/db/migration_checksums.json`（源码口径清单）；`_migration_checksum.py` 优先读清单（源码/冻结一致），旧 raw / 旧冻结 `co_code` 自愈，四级校验；`tests/test_migration_checksum_guard.py` 增 4 例。DB 矩阵最终结果见 `p1-01-packaging/README.md` §5 与 closure report §4.6（(a)–(e) 全部 PASS；旧冻结 DB 由新 exe 打开自愈；旧跨 Python 版本冻结 DB 仍为边界）。
- **真实验证**：Win CUA `env-backfill30`（两主标签/站点二级；`管道材料` 外部 21 条/5/6 站点、本地 5 条、状态“现行”、覆盖率 30/30 份/619 页、B 作业 28 完成+2 部分；刷新后本地保持 5 条且外部未重跑；SumatraPDF 进程命令行确认打开 HGT 20646.4-1999）、`env-synthetic`（88 字符长文件名+空元数据回退文件名；移走文件后打开失败且不启动查看器）、`env-empty`、`env-disabled`、`env-outside`；en+暗夜黑、zh_TW+护眼绿；5 个源运行环境退出 `atexit=0`，CUA UIA 触发 `0x8001010d` 各 1 条（P1-04 已知环境交互）。Win pytest-qt：P2-07 状态矩阵 9/9、P2-03 三语×四主题×DPI 36/36、a11y 3/3、P2-04 20 状态×3 语=60、P2-05 覆盖率 SQL 对照、P3-08 tooltip、P2-09 刷新 1 例；屏幕阅读器未测试。Web 真实浏览器（Playwright Chromium，临时回填 30 样本库副本）5 组 653/653 断言；真实 Chromium PDF 查看器页 HGT 4/5、GBT 4/6、吊车 11/15；缺文件/越界 404、刷新、三语、主题、禁用/错误/重试。bench：37 查询×30x/10x/50x 候选与 Top-20 均 37/37；p50/p95 30x 15.572/25.021ms、10x 99.164/161.209ms、50x 492.014/769.380ms；旧窗口丢失 18.83%/73.65%/91.02%；50x 短词组 p95 1,083.737ms（>1s 目标、<1.5s 上限）；timeout 10s 开销 +5.10ms（+1.0%）、极小 timeout 45/45、p50 11.894ms/p95 52.960ms；cancel 最大中止 2.212ms；哨兵 48/48（s07/s44 按预期变化）。P2-06：临时历史库 30/30 全量回填（28 COMPLETED+2 PARTIAL、619 行/514,226 字符、失败页 S25 p5/S28 p2/p4、复跑 0 候选/already_indexed=30、源/库 SHA 不变、integrity ok）；真实 `pilotstd.db` 未打开，harness 曾仅更新真实 `data/config.json` mtime 并生成 `.bak`（内容一致、已恢复 mtime/删 `.bak`）。
- **残余边界**：50x 短词组 p95 略超 1s 目标；timeout 仅在 SQL 阶段强制（Python 评分阶段只检查 cancel）；Web 刷新/重试重跑整轮外部（无独立本地端点；Win 仅重跑本地）；回填仅临时 30 样本历史库，**生产/真实用户库回填未执行**；旧跨 Python 版本冻结 DB 需同版本 exe 打开一次自愈或重建；查看器：CUA 对 SumatraPDF/Edge 授权请求 `APP_ACCESS_TIMED_OUT`，以进程命令行 + PDFium 渲染 + Web Chromium 查看器替代，未做应用内查看器/不保证自动跳页；屏幕阅读器未测试；UIA fatal 栈仍在（P1-04）；未做真实生产部署/安装器/签名。
- **证据**：`docs/audits/evidence/2026-12-29-win-local-hits-closure/`（总索引 `README.md`；`win-final/`、`p1-01-packaging/`、`p1-03-p2-10/`、`p2-06-backfill/`、`p2-07-states/`、`p2-03-i18n-a11y/`、`web-parity/`、`web-e2e/`、`p1-04-fatal-exception/`、`p3-04-atexit/`、`p1-02-p3-06-viewer.md` 等）；closure report `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md`；决策记录 `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-decisions.md`；清单 v1.2 `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-residual-checklist.md`。

### 5.13 2026-12-30 补测、屏幕阅读器、Web 语言修复与后续调研（v1.30）

- **用户确认**：2026-12-30 用户回复确认 23/23 闭环与三项补充说明处置口径（打包 exe GUI CUA 未执行=环境/人为因素；SumatraPDF/Edge 授权超时同因；50x 短词组 p95 1,083.7ms 在 1.5s 硬上限内、不阻塞合并、登记已知边界）；确认“现在启动”四项、要求两项调研后确定；P3-02 补充：未来若必须合并展示须带来源标签、不得无标识混排；P2-06 验收口径：空闲时段、断点续跑、自然记录、不另设抽样与阈值。落盘：决策记录 v1.2、清单 v1.2 §七。
- **授权类补测（已完成，限制消除）**：打包 exe GUI 点击级 CUA（审批通过）：启动→聚合→两主标签→`管道材料` 本地 5/`公称直径` 6/空词 0→打开本地 PDF→SumatraPDF 页 1/5→4/5 实际渲染→正常退出（exit 0、atexit 0、fatal 0）；外部本轮 0/6 仅应用口径；证据 `win-final/17-*..21b-*`、`win-cua-report.md` §B.1。SumatraPDF/Edge 实际窗口页 1/5、4/5 截图（`18b/18`、`21b/21`）；`p1-02-p3-06-viewer.md` 更新；仍待 Firefox/Acrobat 等查看器/版本。
- **屏幕阅读器真实测试（已完成）**：Windows Narrator 真实朗读（语音回顾截图/转录 `2026-12-30-screen-reader/`）：主窗口/工具栏“聚合搜索”按钮+描述、对话框/输入框、外部/本地主标签、本地结果表（行 1/共 5、列 1/共 6、列头）、刷新/打开按钮+打开描述；限制：静态计数/覆盖率未通过朗读、NVDA/JAWS/多语言未测、未逐格朗读全部表格/未读片段列。
- **Web 语言下拉即时生效 + `<html lang>` 同步（已修复并验证）**：`SettingsView.vue` 绑定子组件 emit、`TAB_LABEL_MAP`/tabs 改 computed；`stores/app.ts` 以 `store.locale` 为单一入口同步 `i18n.global.locale` 与 `<html lang>`、经既有偏好持久化；`i18n.ts` 增加 `SUPPORTED_LOCALES`/`normalizeLocale`；真实浏览器 133/133（管理员/非管理员/三语/无刷新/持久化/`<html lang>`）；证据 `2026-12-30-web-locale-live/`。
- **调研结论（`docs/plans/2026-12-30-archive-pdf-followup-research.md`）**：
  1. 生产/真实用户库全量回填：仅显式 CLI；Web/Win 启动/调度/B 队列均无自动入口（`b_worker` 只消费 PENDING/重试 job，历史未索引文件无 job）；**主动启动（人工/计划空闲窗口），不部署后自动执行**；执行顺序备份→dry-run→空闲窗口→报告/续跑；自动需另立任务。
  2. 单字高频 FTS 阈值：当前无本地 PDF 查询频率/时延埋点（`win_query_history` 非本地 PDF 检索且无时延；`b_search` 只记异常/超时）；阈值：**ACTIVE 已索引文本行 ≥25,000 或字符 ≥20,000,000（≈50x 的 80%）；或真实单字 p95 >1.0s 持续 2 个连续 7 天窗口 / 任一 >1.5s；或单字 ≥10%/≥50 次/日且命中页大（需先记录）**；达到阈值启动 FTS/索引优化**评估**（非自动切换）；30 样本 619 行未触发，50x 合成 30,950 行已触发。
- **未执行/边界**：生产真实库回填未执行；FTS 仅阈值/评估触发未实施；Firefox/Acrobat 等未测；Narrator 限制；Web 超时预算在合成超慢单行可超调；UIA `0x8001010d` 仍记录；未 push/合并/部署。

### 5.14 2026-12-30 第二轮：FTS 运行期埋点、无障碍/查看器口径、两项遗留项（v1.31）

- **用户指示**：同意补 FTS 运行期埋点（最小维度：词长/单字短词标记、时间戳、耗时、命中页/结果规模、Win/Web 来源；不记录查询原文；落盘与 `win_query_history`、`b_search` 区分；实现自定）；无障碍以 Narrator 核心验证为准、保持现状；查看器“主流查看器可正常打开即通过”、不再逐项测试 Acrobat/Firefox；UIA `0x8001010d` 与 Web 极端 timeout 完成定性与方案；以上处理/更新/归档后再统一考虑合并，此前不合并/发布/影响主分支。决策记录 v1.3（D-06..D-10）、清单 v1.3 §八、收口报告 v1.3 §10。
- **FTS 运行期埋点（已实施，`c193b9ad`）**：新增 `b_search_metrics.py`（JSONL 写入/校验/读回）与 `b_search_thresholds.py`（窗口汇总/来源分项/判定）；`b_search.py` 增加 `source`，Win/Web 调用点分别传 `win`/`web`；默认 `data_dir/metrics/local_pdf_search_metrics.jsonl`（env/CLI 可覆盖）；13 字段只含词长特征/计数/耗时/来源/outcome，**不记录查询原文/词面/片段/路径/用户标识**；同步 best-effort（锁+fsync；失败不影响检索）；无 schema/迁移/配置键/API 字段；测试隔离临时路径。
- **阈值判定**：`archive-pdf-search-metrics` 只读汇总并判定；规模 25,000 行/20,000,000 字符；单字时延 p95>1,000ms 连续两个 7 天窗口（各≥20 样本）或任意>1,500ms；频率占比≥10%（总检索≥20）或≥50 次/日，且成功单字命中页 p95≥1,000 页（样本≥20）、总检索/命中页样本各≥20；时延含全部 outcome、命中页仅 ok；1,000 页为新增操作化门槛；达到阈值只建议 `start_fts_evaluation`（不自动切换）。`--window-days` 非 7 天为探索性。真实 Web/Win 记录、CLI 未触发、合成连续窗口/规模触发、隐私扫描 PASS、DB 只读 SHA 不变；证据 `docs/audits/evidence/2026-12-30-fts-telemetry/`。
- **无障碍（D-07）**：保持现状；Narrator 核心验证满足（`2026-12-30-screen-reader/`）；不再追加 NVDA/JAWS、en/zh_TW、静态计数/覆盖率朗读；原限制改为已接受边界。真实用户/屏幕阅读器明确功能受阻再立专项。
- **查看器（D-08）**：主流查看器可正常打开即通过；既有 Chromium/SumatraPDF/Edge 打开/渲染与 PDFium 回读满足；Firefox/Acrobat 等不再列为待补；不做应用内查看器（D-01）、不保证自动跳页（D-04）；不声称逐一验证所有查看器/版本。
- **UIA `0x8001010d`（D-09）**：定性为外部 UIA 读取 Qt 可访问性树时的间歇性工具/环境交互输出（`RPC_E_CANTCALLOUT_ININPUTSYNCCALL`；Qt/COM 根因未定位）；2026-12-29 空闲/仅枚举 0、读树后 1（退出码 0）；2026-12-30 打包 exe CUA/Narrator 后 app.log/CUA stderr 计数 0；已观察无功能/数据影响，Narrator 核心验证通过。处置：接受并文档化、保留日志不屏蔽、不改 Qt/COM；排障/验收区分；真实功能影响/无外部 UIA 工具出现/频率升高时另立专项（Qt/PyQt6 升级、COM/UIA 预热/可访问性桥接评估）。不阻塞合并；分析 `2026-12-30-archive-pdf-legacy-items-analysis.md` §1、证据 `2026-12-30-legacy-items/`。
- **Web timeout（D-10）**：定性为协作式 SQL 阶段 10s 预算在极端超大单行 LIKE 下不可硬保证（progress handler 检查点之间不可中断；Python 只查 `cancel_event`）；合成 5×600MB 行：进程内 18.68s、浏览器端到端 41.9–47.2s；正常 30-PDF 约 1.7–6.4ms；timeout 状态/重试/外部独立性 65/65 通过；Win/Web 同源（仅 Web 实测合成）。处置：接受为已知边界；不调预算/不改语义；新增 outcome/耗时埋点；真实 timeout/长延迟/代理超时/用户反馈时另立硬化工作包（外部 interrupt 看门狗评估、Python 阶段截止、超长行保护、必要时调用方硬截止；FTS 仅性能优化）。**未实现硬截止**；证据同上；分析 §2。
- **验证**：新增核心测试 24 项（8 埋点 + 10 阈值 + 6 CLI）+ 2 项来源集成；定向套件 **310 passed**（最终提交复跑）；`check_all.sh --fast --guards --ci` 通过；ruff 通过，mypy 仅既有 stub 告警。脚本/日志/隐私扫描见证据目录。
- **未执行/边界**：生产真实库回填未执行；FTS 未实施、真实 7 天数据/生产规模未积累；打包 exe 尚未含新埋点/CLI，合并前要求则重建复验；无自动轮转/清理、无独立 timeout 告警；UIA/timeout 已知边界未代码消除；查看器不再逐项测试；无障碍保持现状；Web `document.title` 静态中文（既有、范围外）；`npm run test:native` 既有失败（非四件套）；**合并仍暂缓、未 push/合并/部署/写生产；主工作区本轮未写入**。

## 6. 三个维度（已闭环）

| 维度 | 取值 |
|---|---|
| 最终状态 | 已完成 / 部分完成 / 跳过 / 失败 |
| 结果类型 | 无需改写 / A / B / 无（不适用） |
| 文本索引状态 | 未索引 / 已索引 / 失败 / 无需索引 |

对应关系：

- 无需改写 → 最终状态=已完成，结果类型=无需改写；索引成功=已索引；
- A/B 部分页成功 → 最终状态=部分完成，记录成功页/失败页；索引状态按实际抽取/索引进度记录；
- PDF 处理成功但文本索引失败 → 最终状态=部分完成，结果类型保持 无需改写/A/B，索引状态=失败；重试仅索引，不重写 PDF；
- 跳过 → 最终状态=跳过，结果类型=无（不适用），索引状态通常=无需索引或未索引，并记录跳过原因；
- 失败 → 最终状态=失败，结果类型=无（不适用），记录原因、可重试/永久失败、尝试次数；
- 结果类型只对已完成/部分完成有意义；跳过/失败的“跳过/失败”通过最终状态与原因/可重试标记表达，不占结果类型枚举。

**无需改写仍要抽取已有文字并建索引**；只有明确排除/跳过的文件才不建索引。

## 7. 状态流转（已补“无需改写”路径）

```
待处理 → 处理中 → 最终进入：
  ├─ 已完成（结果类型：无需改写 / A / B；索引状态按实际）
  ├─ 部分完成（A/B 部分页成功；记录成功页/失败页）
  ├─ 跳过（带原因；索引通常无需索引/未索引）
  └─ 失败（可重试 / 永久失败；记录原因与尝试次数）
```

- 随实际处理进展更新状态；
- 同一文件加锁、幂等、支持重试；
- 异常保留可恢复状态；
- 索引失败：PDF 已完成/无需改写但仍标部分完成，索引状态=失败；重试只重试索引；
- A 部分页失败：保留原文件，部分完成/可重试；全部目标页成功才替换；
- 具体原因码、部分完成后重试、恢复细节见 §11。

## 8. 双身份与血缘

- **原始标识**：原始全文件 SHA-256、原始大小、原始混合指纹；用于追溯、校验、必要时恢复。
- **当前标识**：当前文件哈希、大小；随实际文件更新，用于索引/对账/访问。
- 血缘：当前文件从哪个原始文件来、是否处理过、前后变化；统一记录，不只加在单张表上。
- **A 完成后归档中只有当前双层 PDF**；原始字节作为该文件前缀存在，不再是独立可打开文件；原始标识只用于追溯和校验。
- 去重与对账同时考虑两套身份：避免重新下载原始文件被判为新文件，或把已处理文件覆盖回原样；当前 `file_hash` 始终对应磁盘当前文件。

**已有事实提醒**：现有 `standards.sha256`、`file_index.file_hash`、`doc_index.sha256` 是 `hash_file_content()` 的**混合指纹**（>1MB 采样前 1MB+末 64KB+大小），不是标准全文件 SHA-256；原始身份里的“SHA-256”必须是真正的全文件 SHA-256，不能混用。

## 9. 历史范围与第 0 步数据前提

### 9.1 历史范围（已对齐）

- 第一版主要面向**新归档文件**处理与索引；
- 已有历史文件先做**元数据层面扫描与登记**，不批量入队 A/B；
- 历史文件批量文本索引回填另案考虑与批准；
- 第一版正文检索覆盖以新处理文件为主；历史库全文覆盖后续另行安排。
- **v1.29 更新（2026-12-29）**：只读回填 CLI `archive-pdf-backfill` 已实施（`b_backfill.py` + `pilotstd/cli/commands/archive_pdf.py`），并在**全新临时历史库**完成 30 样本全量验证（P2-06：30/30、28 COMPLETED + 2 PARTIAL、619 行/514,226 字符；复跑 0 候选、源/库 SHA 不变）；**生产/真实用户库回填未执行**。第一版正文检索口径仍为“已处理 + 已回填文件”；未回填历史文件不出现（UI 覆盖提示已改为新口径）。

### 9.2 第 0 步数据前提（已补，尚未执行；回填 CLI 已实施但生产未执行）

进入处理逻辑前必须先确认实际库/实际 DB → 备份 → dry-run → 回滚方案 → 获得确认后再执行修正配置/全量扫描登记。该步骤是写实际数据和配置的操作，**不是设计阶段动作**。

**术语与环境（v1.3–v1.5 澄清）**：本方案不再用“是否真实”作为库或文件的判定口径。第 0 步要确认的是**当前环境的目标标准库与目标 DB/数据目录**。无论电子版原生 PDF 还是纸质扫描 PDF，只要在该环境实际归档，都是归档文件并按分流规则处理。**开发机、Web/Docker、Win 便携版是不同运行环境，路径与 DB 各自独立；禁止硬编码任何绝对路径**；开发机候选目录的具体路径只是本机观察位置（不写入方案、不硬编码），不是方案目标，也不保证在 Web 存在。若当前环境没有可指认的 DB，可在 P0 经确认后新建独立可回滚的数据目录/DB，而不是覆盖测试库。

当前开发机只读观察样例（**仅开发机，不代表 Web/生产；路径不写入方案/不硬编码**；未执行任何修正）：

- 当前开发机运行配置的 `storage.root_dir` 指向一个仅含 8 个 4–51 字节占位小文件的目录（签名 0）；这是配置值解析结果，不是代码常量。
- 开发机另有一个非当前配置的候选目录：**1834 个 PDF**；只读结构扫描检出 **307 个带数字签名结构（16.74%）**、25 个加密（无签名重叠）、0 个解析失败。
  - 签名格式：`adbe.pkcs7.detached` 295 个、`ETSI.CAdES.detached` 12 个；
  - 307 个均 `SigFlags=3` 且带 `/Perms /DocMDP`（文档认证签名）；每个文件 1 个签名；
  - 口径：只检出签名结构，**未校验证书链、有效期、吊销、密码学有效性**；未把图片红章算数字签名。
- 开发机项目 `data` 下的 DB 是 pytest 临时根目录的测试数据；便携版 DB 没有标准记录——都不能代表 Web 端 DB。Web/Docker 使用自身挂载/配置（如 `/app/data`），需在目标环境按运行时配置盘点。
- 该候选目录还含 `标准图集`、`培训课件`、`征求意见稿`、`吊车性能` 等，不保证所有 PDF 都能识别为标准记录；“全量扫描登记”需先 dry-run 统计可解析/未识别/跳过，输出数量以目标环境实际为准。

**结论**：第 0 步须按目标环境确认运行时配置的库根/DB 与执行授权；在此之前不得修改任何环境配置、不得扫描写库、不得把历史文件入队 A/B。这里的确认是“这次 P0 盘点哪个环境、该环境目标库/DB 是什么”，不是让用户判断电子版/扫描版哪个是真文件，也不把本机路径/数量当全局。

**v1.29 补充**：回填工具 `archive-pdf-backfill` 已实施并在临时历史库验证（§5.12 / P2-06），但**它不替代本节第 0 步**：生产/目标实例库的回填仍需授权窗口、备份/回滚与分批实施，**尚未执行**；临时 30 样本库验证不代表真实用户库规模或结果。

## 10. 检索扩展（已按拆分表述回写）

### 10.1 复用现有界面/入口

- 不新增独立页面；具体复用哪个入口（Web 聚合搜索 / Win 聚合搜索 / 本地归档列表检索框）**后续确认**（方向已确认：复用现有入口）。
- 本地结果与外部站点结果**分开标记**；本地结果不覆盖/不隐藏外部来源；外部原有排序/来源信息保留（合并排序细节待定）。
- 基本去重：外部按规范化站点+标准号/URL 去重；本地同一文件唯一；同一标准同时有本地+外部来源时保留来源标识，不简单吞并。
- 结果展示沿用现有方式，增加“本地归档正文命中”标识与命中片段/关键词高亮；点击打开本地当前 PDF（只读），不是外部链接。
- 权限按现有权限体系；无权限用户不返回对应本地结果/片段。

### 10.2 新增本地正文检索能力（新后端能力）

- 需要本地文本索引；
- 需要查询接口；
- 需要外部站点结果与本地归档全文结果的合并、排序、去重设计；
- 点击结果打开**本地当前 PDF**（A 后为双层版；B 后为未修改原文件），不是外部链接；
- 第一版正文只覆盖新处理文件；历史库未做全文索引时，界面要给出说明，避免“搜不到 = 没有”。

**已核查事实**：当前全局聚合搜索（`GET /api/query/aggregate`，见 `docker/api/query_aggregate.py`）是 **24 个外部站点**的检索，不是本地归档 PDF 全文检索；本地归档正文索引目前不存在。

**v1.29 更新（2026-12-29）**：上述“已核查事实”为 2026-12-28 的历史观察。本地归档正文索引现已落地（B 通道 + 回填 CLI）；Win/Web 检索入口均为“外部查询结果 / 本地查询结果”两个独立主标签，站点信息是外部结果内的二级信息，本地命中**不参与**外部合并/排序/高亮（D-02）；“第一版只覆盖新处理文件/历史未索引”已被“已处理及已回填、未回填历史文件不出现”取代（§5.12、契约 v0.8 §11）；生产回填未执行。

## 11. 仍待确认 / 待裁决（v1.29：Win 残余 23 项已闭环；A 条件准入与外部 gate 待定）

已确认并回写：权限默认跳过、状态组合、A 全页成功才替换、阈值思路与配置来源、检索方向、A 写入器/历史范围、数据模型前置、A PoC 签名边界与验收/终止条件（见 §0 及对应章节）；v1.19 新增关闭：B 部分完成=`PARTIAL/B/PARTIALLY_INDEXED`、仅提取禁渲染的处理（只索引已有文字层；全被拒跳过/部分成功部分完成）、B 首切片 guard/页面/索引入口（见 §5.3/契约 v0.4 §7）；v1.20 新增落地：第一版检索入口（Web `/aggregate`）、本地正文命中区/本地 PDF 打开、归档后 PENDING 异步队列+worker（见 §5.5/契约 v0.5 §8）；v1.21 新增验证：真实 `archive_standards` 搬移→自动入队→worker→本地检索/聚合/打开全链路（临时实例，见 §5.6）；v1.22 新增关闭：B 全量 30 样本页型豁免评估完成，**不采纳 DRAWING/TABLE/FORM/OTHER 豁免**、维持现行 B（见 §5.7）；v1.23 新增验证：主线 M1 Win 真实入口（方案 A）通过；Win 本地正文命中/打开 PDF 缺口待排期，关闭不停止 B worker 并入 M4（见 §5.8）；v1.24 新增验证：主线 M2 Web 构建产物验证通过（59/59 断言；构建期 `VITE_SUPERUSER_USERNAME` 发现并按 CI 口径重建；见 §5.9）；v1.25 新增评估：主线 M3 FTS 评估完成（30 样本重建与基线一致；FTS 与 LIKE 集合/排序一致；窗口截断为主瓶颈、FTS 不修复；当前规模不采用、条件成熟另立实现评估；见 §5.10）；v1.26 新增完成：主线 M4 队列可靠性落地（自动重试 30/60/120s、lease 1800/600、启动回收、fencing、`archive_failed` 终态通知、Win 关闭停 worker；17/17 真实验证；无 schema/接口/配置变更；见 §5.11/契约 v0.7 §10）。

- v1.27 新增完成：Win 聚合搜索本地正文命中/打开本地 PDF（第三页签、覆盖提示、独立本地线程、系统默认查看器；不新增快捷键；真实入口 5/6/0 条、打开 HGT/GBT 已核对；无 schema/接口/配置键/契约变化；见 §5.12）；Win 快捷键与本地命中缺口从待排期关闭。
- v1.29 新增闭环：Win 残余 23 项全部闭环（P2-06 历史回填已实施并临时库验证；D-01..D-05 决策落纸；Win/Web 两主标签、本地状态/重试/覆盖率/刷新、i18n/主题/DPI/a11y、打包 prompts+checksum 清单、P1-02/P3-06 查看器替代验证）；证据见 `docs/audits/evidence/2026-12-29-win-local-hits-closure/` 与 closure report；未 push/合并/部署。

剩余开放项：

1. **[阈值/页型评审] 生产阈值与页型豁免的最终校准值**：≥50 有效字符 / ≥1% 覆盖率仍是配置初值；B 全量 30 样本评估已完成（§5.7）：**不采纳 DRAWING/TABLE/FORM/OTHER 页型豁免**，维持现行 B；候选 179 页若豁免会移除 154,890 字符（30.12%）且候选页全部 OCR 成功；FORM=0 未验证。若未来重访，需另立任务（可复现分类器 + 标注样本 + 检索相关性/损失门槛）；配置缺省/无效必须显式报错（已定）。
2. **[B 后续实现] 检索/队列第二版**：FTS/中文分词与大库性能（M3 已完成评估：当前规模不采用；见 §5.10）；Win 聚合搜索/Web 入口已落地（§5.5/§5.12），本地命中与外部**已定不合并、不统一排序、不高亮**（D-02，2026-12-29）；队列自动重试/lease/启动回收/通知已在 M4 落地（§5.11），**剩余**：运行期周期回收、多进程/多 worker 协调、管理页面/人工重试 API/观测面板、通知 outbox/去重/补发；完整归档入队链已在临时实例验证（§5.6），不重复选型。
3. **[B 后续实现] lease 过期接管/崩溃恢复（M4 部分关闭）**：M4 已实现 worker 启动时回收过期 lease（1800s/续期 600s）与 fencing；**仍开放**：无 lease 的历史 `PROCESSING` 不自动接管（需人工清理或另立迁移）；无运行期周期回收；`stop_queue_worker` 5s 超时后 mid-OCR attempt 留 `PROCESSING`，待 lease 过期由下次启动回收；guard 标记（签名/加密/渲染许可）是否落 DB 列与 `BLANK` 页型一起在下次迁移评审。
4. **[开发机验证阶段] 实例盘点/P0 数据确认**：临时实例的完整归档入队链已验证（§5.6）；仍需明确目标部署实例；按该实例运行时配置/挂载只读确认库根/DB；备份/回滚/dry-run/授权窗口；未识别 PDF 处置；历史只元数据登记、不入队 A/B。不是编码前置。**v1.29 补充**：历史回填 CLI 已实施并在全新临时 30 样本库验证（§5.12/P2-06），**生产/真实用户库回填未执行**；生产回填仍需授权窗口、备份/回滚与资源评估。
5. **[A 条件准入] 生产写入器与全量样本**：A 技术验证（morph/subset/空页/阈值 v2）已完成并获认可；生产写入器许可/选型仍未定；全量 30 样本验证按合适时机扩展；竖排/大标题 5 例外先记录、按需专项；路径二（insert_htmlbox）未启动。生产写入器/替换后 DB 失败恢复/部分完成重试仍需在 A 实现前定。
6. **[A 实现阶段] A 部分完成后的重试语义**：失败页重试是否从原文件重新 OCR、尝试次数/锁/幂等、成功页缓存如何保存。
7. **[已完成工具/生产未执行] 历史全文检索回填**：只读回填 CLI `archive-pdf-backfill` 已实施并在临时 30 样本历史库全量验证（v1.29/P2-06：30/30、28 COMPLETED + 2 PARTIAL、619 行/514,226 字符、复跑幂等、源/库 SHA 不变）；**生产/真实用户库全量回填未执行**，需另行授权窗口、备份/回滚与资源评估；回填不改 PDF、不重试既有失败页；未回填历史文件仍不出现在结果中（覆盖提示已改为“已处理及已回填文件；未回填历史不出现”）。
8. **[持续] 任务清单具体卡片**：按数据模型契约 → A PoC/阈值原型并行 → B/index 的顺序整理；后续 B 检索/队列、A 生产化、实例验证分别立卡；每条写清输入/输出/依赖/验收/回滚/数据面。
9. **[已完成/已闭环/Win] 聚合搜索接入本地正文命中与打开 PDF**：2026-12-28 完成（§5.12）；2026-12-29 残余 23 项全部闭环（§5.12 v1.29 收口、closure report、清单 v1.2）。**决策/边界（不再作为未闭环项）**：不新增快捷键（D-03）；不自带/不内嵌查看器、继续交系统默认查看器（D-01）；不做自动跳页保证（D-04；Win tooltip 三语说明，Web `#page=N` best-effort）；外部站点仅应用展示口径、正确性归外部专项（D-05）；本地命中与外部不合并/排序/高亮（D-02）。**已实施并验证**：本地状态/超时/重试/刷新/取消、覆盖率摘要、tooltip/可访问名称、三语×四主题×DPI、Tab 顺序、exe 打包与 DB checksum 矩阵、Web 真实浏览器；**仍为边界**：CUA 对 SumatraPDF/Edge 授权请求 `APP_ACCESS_TIMED_OUT`（以进程命令行 + PDFium 渲染 + Web Chromium 查看器替代，未截取 SumatraPDF 窗口）、屏幕阅读器未测试、UIA `0x8001010d` 环境噪声仍在（P1-04）、未做真实生产部署/签名。
10. **[构建前置/文档建议，仍保留] Web 生产构建必须注入 `VITE_SUPERUSER_USERNAME`**：既有本地 `web/dist` 为无该 env 构建，PROD 下触发 G-028 白屏；CI Docker 构建已注入 `superadmin`（`.github/workflows/ci.yml:1515`），M2 与本次 v1.29 Web 构建/真实浏览器验证均按同口径重建后通过。建议在 `docs/onboarding/07-dev-workflow.md` 或构建脚本中补注/固化（仍为建议，未改该文档/脚本；单独立项/授权）。
11. **[条件立项/检索，仍保留] FTS 与短词/排序整体方案**：M3 评估显示 FTS5 trigram 集合同构、长词加速显著，但当前 30 样本规模不划算；**P1-03 已移除 160 行窗口、改为全量流式候选 + 每页最新版本（v1.29）**，M3 当时的窗口丢失 18.83%/73.65%/91.02% 已修复（候选与 Top-20 均 37/37）；50x 全量 37 条 p95=769.4ms 达标，但短词组 p95=1,083.7ms 略超 1s 目标（<1.5s 上限，q13/q14 单字高命中主导）。FTS 未采用；若真实库规模/时延成为现实问题，或产品要求短词子集也 ≤1s，另立实现评估（须包含短词策略、匹配索引/FTS、回填/维护/体积、Unicode casefold、排序与同页多版本取行；先以真实规模/查询日志验证）。
12. **[合并/发布决策] 本轮 23 项已闭环，但未 push/合并/部署**：合并、发布与生产回填需用户另行确认；发布口径为“聚合搜索当前无快捷键；本地正文检索覆盖已处理及已回填文件、未回填历史文件不出现；打开交系统默认查看器、不保证自动跳页；本地与外部结果独立”（详见决策记录 D-01..D-05 与 closure report §2）。

## 12. 后续迭代任务清单（分层已定；具体卡片待 P0-2 冻结后整理）

> 用户已同意：按依赖顺序 + 验收标准整理，不只列功能名。每条任务写清：**输入 / 输出、依赖、验收方式、失败回滚、是否涉及环境/生产数据**。当前仅列分层，不代表已排期/已执行。

1. **[编码先做] 数据模型/身份/状态/血缘契约与骨架**：按 `docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md` 冻结接口/字段/状态映射/血缘键/幂等键/配置快照/空值语义；含原始/当前身份、双身份去重/对账/扫描；确认后再落迁移与回滚设计。
2. **[并行] A PoC + 文字层阈值原型**：A PoC 仅未加密/未签名样本，按 §0-25/27 验收；阈值原型按 §0-20/26/27 用样本校准；结果按骨架契约落实验记录；不行则 A 空集→B。
3. **[进行中] B 通道 + 文本索引 + 检索接入**：B 第一实现切片（只读抽取/OCR/文本索引/状态收口）已完成，见 §5.3；检索接入第一版（Web `/aggregate`）与异步队列已落地并完成临时实例端到端验证，见 §5.5/§5.6；页型豁免评估已完成且不采纳（§5.7）；队列可靠性（重试/lease/启动回收/fencing/通知/Win 关闭停 worker）已于 M4 落地（§5.11）；运行期周期回收/多 worker/管理页面/查询高亮合并等第二版能力待做。**（v1.29 注：本地命中与外部合并不做（D-02）；Win 入口/本地命中/回填 CLI 已落地并收口；第二版剩余为运行期周期回收/多 worker/管理页面/人工重试 API/观测/通知 outbox 等，见 §11-2/3。）**
4. **[编码/PoC 后] A 生产化**：生产写入器许可/选型单独 gate；写入器、临时副本、校验、原子替换、恢复状态、依赖打包、性能/限资源。
5. **[开发机验证阶段] 实例只读盘点/P0 数据前提**：明确实例；按该实例运行时配置/挂载确认库根/DB；备份、dry-run、回滚演练、元数据扫描登记；历史不入队；输出以该实例实际为准，不硬编码路径/数量。
6. **[验证与上线] 样本验证、失败重试、回滚演练、门禁/文档/发布**；入主线后 Web/Win 分别验证；历史全文检索另立项。**（v1.29 注：只读回填 CLI 已实施并在临时历史库验证；生产回填与发布另需授权/评审。）**
7. **[编码启动时] 任务清单具体卡片**：每条写清输入/输出、依赖、验收方式、失败回滚、数据面；本清单是分层，不代表已排期/已执行。

## 13. 下一步与阶段安排（v1.29 更新）

- **方向：可以进入编码，但先立公共底座，再并行验证。** 不在全部小项纸面收口后才写，也不无边界地边写边定；按以下顺序：
  1. **先出数据模型/身份/状态/血缘契约与骨架**（接口、字段、状态映射、血缘键；不做完整实现）；
  2. **并行**：A 写入机制 PoC（仅未加密/未签名样本；含中文复制/选中/视觉/字体验收；通过标准与终止条件按 §0-27） + 文字层阈值原型（按初始值，真实样本校准，配置来源唯一且无代码兜底）；
  3. 之后做 B 通道/文本索引/检索接入（入口选型在接入前定，第一版只做一个）与 A 生产化（生产写入器许可/选型单独 gate）。
- **A PoC 前置闸门**：先冻结合同/样本集/验收标准；不通过即 A 空集→全量 B；不反复调参重试；不把签名样本拿去改写（签名一律 B）。
- **开发机验证阶段（代码完成后）**：按目标实例自身的运行时配置/挂载只读确认库根/DB、做样本验证/回滚演练；实例盘点不是编码前置；不硬编码路径/数量。
- **入主线后**：Web/Win 分别按各自环境验证；历史回填：只读 CLI 已实施（v1.29），生产回填另需授权/立项；提示已改为“覆盖已处理及已回填文件；未回填历史不出现”。
- **v1.27 实际进度**：schema v101 骨架、阈值 v2/A PoC、morph/subset、B 第一实现切片、检索入口/异步队列、完整归档入队链、B 全量 30 样本评估、队列可靠性（重试/lease/回收/fencing/通知/Win 关闭停 worker）均完成；**主线 M1 Win 真实入口（方案 A）、M2 Web 构建产物、M3 FTS 评估、M4 队列可靠性通过/完成**（§5.8–§5.11）；B 主线 M1–M4 收口，主线总报告见 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/mainline-report.md`；**后续 Win 聚合搜索本地正文命中/打开本地 PDF 已完成**（§5.12，不新增快捷键）。
- **v1.29 实际进度（2026-12-29 收口）**：Win 残余 23 项（P1×4、P2×10、P3×9）**全部闭环**（`bc9d8a42`/`04308ba1`/`a256acd4`）：检索去窗口/最新版本/取消超时、历史回填 CLI（临时 30 样本库 30/30）、覆盖率、API 状态、Win/Web 两主标签与本地状态/重试/覆盖率/刷新、i18n worker 上下文、Tab 顺序、P3-04 atexit、打包 prompts + migration checksum 清单、Win CUA/状态矩阵/三语主题/Web 653 断言/bench/exe+DB 矩阵；**未 push/合并/部署**；逐项见 closure report 与清单 v1.2（§5.12）。
- **下一步建议顺序**：① **合并/发布决策**：23 项已闭环但未 push/合并/部署，合并、发布与生产回填待用户评审后另行决定（发布口径见 §11-12/决策记录）；② 条件立项：FTS 与短词/排序整体方案（§5.10/§11-11；窗口截断已由 P1-03 修复，50x 短词组 p95 略超 1s 为已知边界）；③ 条件立项：队列第二版（运行期周期回收/多 worker/管理页面/人工重试/观测/通知 outbox；§11-2/3）；④ 生产/目标实例历史回填：CLI 已实施且临时库验证，**生产未执行**，需授权窗口/备份/资源评估；⑤ Web 本地构建文档/脚本补注 `VITE_SUPERUSER_USERNAME`（建议，单独立项/授权）；⑥ A 生产写入器许可/选型仍是 A 进入生产的 gate；⑦ 查看器：应用内查看器/自动跳页保证按 D-01/D-04 不实施，产品改判时另立任务。
- **A 并行**：生产写入器许可/选型仍是 A 进入生产的 gate；全量样本按合适时机扩展；竖排/大标题例外先记录；路径二未启动。字体授权已关闭、选择框标准已自定（v1.18）。
- 当前工作树 `D:\PilotStd-wt\archive-pdf-model`（分支 `feat/archive-pdf-model`）；不改真实配置/库/DB；不 push/合并。

## 14. 回写约定

- 每次讨论有结论后：更新本文对应章节 → 把已确认项写入 §0 → 待确认项留在 §11 → 记录日期/依据。
- 不把结论只留在对话里；不在方案阶段把“讨论结论”当“已实施”。
- 本文已纳入 git 跟踪（历史回写见提交记录）；v1.29 回写随 root 文档收口提交（`git log` 见提交）；未 push/合并/部署。
