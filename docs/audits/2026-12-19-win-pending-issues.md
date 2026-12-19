# Win 真机维度 — 待处理问题汇总（2026-12-19）

> 范围：Win 真机核心子集 + GUI 主线（v0.275.10 补点 + v0.275.11 复验）+ v0.275.12 ARCH-01 真机闭环
> + **v0.275.13 阶段 B 修复与阶段 C 真机验收 → v0.275.15 B1d 收口**。
> **状态（2026-12-19 最新）：v0.275.13 阶段 C 初次 24/25，B1d 最小修经 v0.275.14（DWM 隐藏边残差
> 1–2px）→ v0.275.15 加安全余量，真机 B1d ✅、B1a/b/c 设置弹窗与启动冒烟 ✅ → 阶段 C 本批关闭
> （25/25）。** 详细审计见 `docs/audits/2026-12-19-win-stagec-v027513.md` 与收口页
> `docs/audits/2026-12-19-win-stagec-b1d-close.md`；历史审计见 `docs/audits/2026-12-18-win-real.md`。
> 未部署生产。
> 全量 UI 走查矩阵见 `docs/audits/2026-12-19-win-ui-full-walkthrough.md`。

## 0. v0.275.13→v0.275.15 阶段 B/C 收口（2026-12-19 最新，优先于下文历史记录）

- **版本**：v0.275.13 Release 已公开可见；asset `PilotStd-v0.275.13-win64.zip` 217,258,474 字节，
  digest `sha256:43f384bf9a2b87cdd2a8114d8df99dab2612205e69fea20fa3285b6e3bc91ee2`；zip 解压 exe
  SHA-256 `b407dd96…53db2`。隔离根 `C:\Temp\PilotStd-win-stageC-20261219`（解压后仅 exe，首启才生成
  config/data/logs/标准库）；`--selfcheck` exit 0、15/15、`frozen=true`；默认 zh_CN 起步。
  B1d 后续：v0.275.14（PR #249，asset 217,263,168 字节 digest `sha256:c0c82844…5473`）真机仍有
  DWM 隐藏边 1–2px 残差，**未关闭**；最终 **v0.275.15**（PR #250，Release id489008337，asset
  `PilotStd-v0.275.15-win64.zip` 217,263,446 字节 digest `sha256:b4e69b6c…37b3`；exe 218,040,922
  字节 SHA-256 `b68f0584…d9aac`）`--selfcheck` exit0/15/15/frozen=true。
- **阶段 C 实测关闭项（24/25 叶子项）**：UNREC-01（A1a/b/c）、SCAN-01（A2a/b/c）、GUI-02
  （A3 真机无 `{}`，en/zh_TW 回归单测）、GUI-03（A4a 新下载行替换旧查询行且只归档新件正确
  file_index；A4b 全失败旧行也清空且归档禁用）、AUTO-01（A5a 采标已归档不再列需人工，未查到
  仍在清单，found2/organize_moved2 一致；A5b 等价单测）、主线回归 A6（查询→进入下载→
  下载 1/1→归档，规范 `.pdf` 名、file_index 同路径、hash 同 ARCH-01 真机件）、LANG-01/02/03
  （B2/B3/B4：英文重启标题直接英文、三语实时切换、繁體聚合搜尋/線上、English 1252×789
  11 列头像素量测无截断重叠、拖宽列不缩回、中文默认列宽未变）、WR-01-I1（C1 归档原文三分类器
  均 outbound_blocked/不可重试/中文防火墙提示；401/403/timeout 旧分类保持；主机未复现按等效）、
  NORM-01（C2 diff 仅注释、AST 相等；缺名称提示→是→QueryWorker 真跑且流程继续）。
  **ARCH-01/GUI-01 已关闭不受影响；GUI-04 能力边界冻结不重开；右键/托盘人工验证与托盘气泡未验证不重复。**
- **B1d / SET-01 主窗口 restore clamp — ✅ 已修并真机关闭（v0.275.15）**：初次失败为
  clamp 只约束 client geometry 未计外框；PR #249 增加 `clamp_window_geometry_to_frame` + show 后
  0ms QTimer 重新按 `frameGeometry` 边距 clamp、外框超可用区时降 min。v0.275.14 真机注入
  `{x:3000,y:-500,width:1300,height:900}` 后 CUA `x294,y0,w1627,h1022` 仍因 Win32 DWM 隐藏边
  右/下多1–2px；PR #250 加 `_FRAME_SAFETY_INSET=2` 逻辑px 安全余量，测试断言收紧为
  `avail.adjusted(1,1,-1,-1).contains(frame)`（先红4 failed→后绿4 passed；相关10 passed）。
  **最终 v0.275.15 真机注入后重启 CUA 外框 `{x:292,y:2,w:1627,h:1017}`：right=1919≤1920、
  bottom=1019≤1020，标题栏可见，B1d ✅；SET-01 关闭。** B1a/b/c 设置弹窗与启动冒烟在 v0.275.15
  再次通过（SettingsDialog 三语 8 页、OK/Cancel、bounds x717 y216 752×564；English 配置启动首屏
  title/menus/toolbar/Online 保持）；其余 24 项按用户授权不重测。证据
  `docs/audits/evidence/2026-12-19-win-stagec-027515/v027515-b1d-final-verification.json`、
  `v027515-B1d-final-injected-bounds-pass.png`、收口页 `2026-12-19-win-stagec-b1d-close.md`。
- **OBS 仅登记，本批不修**：OBS-01 English 1252 宽工具条 Aggregate Search/Pause/Cancel 进 `>>`
  溢出（最大化 1920 宽后三按钮英文可见，无语言残留）；OBS-02 导入下载/自动重试期间状态栏
  短暂/持续“下载中...”待定性；OBS-03 NORM-01 点“是”后 QueryWorker 与规范化预览并发完成，
  是否应等查询完成待定性。均见收口页 §4 与 `ISSUE_LEDGER.md`。
- **下一步**：阶段 C（最终 v0.275.15）**25/25 ✅ → 本批收口关闭**；OBS-01/02/03 仅台账待排/待定性，
  本批不修；其他历史待处理项（v0.275.12 及之前）见下文，已由 v0.275.13+关闭者以上述为准。

## A. 历史新发现/待处理（截至 v0.275.12；当前状态见 §0）

| 编号 | 类别 | 事实摘要 | 证据/位置 |
|---|---|---|---|
| **GUI-01** | ✅ 已修并复验（关闭） | PR #242 最小修：`_core_init_query.py` 传入 `on_download_cb=lambda: core.download.on_download()`；新增 GUI 回归测试。v0.275.11 实测 `进入下载` → 表切 `待下载` → 14.1s 下载 1/1 成功 → 归档 2 moved/1 skipped。 | `gui-027511-query-download-ready.png`、`gui-027511-enter-download-clicked.png`、`gui-027511-download-complete-dialog.png`；审计页 §3.6 |
| **GUI-02** | 需修，文案 | “从文件导入下载”完成弹窗显示 `下载总数: {} 个: 1` / `下载成功: {} 个: 1` / `下载失败: {} 个: 0` 未格式化占位符。 | `_download.py:203-208`、`gui-download-complete-placeholders.png` |
| **GUI-03** | 需修，状态衔接 | 导入下载 GB 2894 后点归档：显示“已归档 1，跳过 2”，却归档旧查询行的 GBT 1.1 占位文件，跳过 GB 2894 下载文件；下载件留在 `app/downloads`。重扫 downloads 再归档才成功（1 moved/0 skipped，file_index=2）。 | `_download.py:164-208`、`gui-archive-wrong-old-rows.png`、`gui-flow-state-after-old-archive.json` |
| **GUI-04** | 能力缺口待确认 | Windows 桌面 GUI 未找到收藏入口；v0.275.11 工具菜单仍无收藏项，`pilotstd/ui` 搜索 `favorite` 0 命中，无法点验收藏。 | `git grep -i favorite -- pilotstd/ui`（0）、`gui-027511-tools-menu.png`；审计页 GUI-04 |
| **WR-01-I1** | 小改进项（待排） | WR-01 已定论为环境出站被拒（WinError 10013），**不是产品缺陷**；用户侧放行 exe 出站是用户动作。建议将来把 WinError 10013 归类为原因码并提示“出站被拦截，检查防火墙”。 | `wr01-summary.json`、`cold-runs.json`、`diag-run4.json`；审计页 WR-01 |
| **LANG-01** | 需修，文案/状态 | English 设置保存并即时生效；重启后菜单/工具栏/状态英文，但主窗口标题仍为 Chinese “PilotStd — 标准文件管理工具”，需再次应用设置才英文。即时切换时“聚合搜索”/“在线”也仍中文。 | `gui-language-english-live.png`、`gui-language-english-restart-icon-lighthouse.png`；审计页 LANG-01 |
| **LANG-02** | 需修，布局 | English 主表列头截断/重叠（`SEQ ORK STATI STD NUMBER`、`JBLISH DAIIMPL DATE` 等）；工具栏英文较长时聚合搜索进入 `>>` 溢出。 | `gui-language-english-live.png`、同上；审计页 LANG-02 |
| **LANG-03** | 需修，翻译缺口 | 中文繁體界面下 `Aggregate Search` 与 `Online` 仍为英文。 | `gui-language-traditional.png`；审计页 LANG-03 |
| **SET-01** | 观察，待确认 | English 设置窗口本次打开 bounds y=-176、高 971（屏幕 1080），顶部内容被裁切；用 UIA `Transform.Move` 移 y=0 后 8 页完整可见并可点击。是否产品布局问题待确认。 | `gui-language-icon-settings-observations.json`；审计页 SET-01 |
| **SCAN-01** | 需修，新暴露 | v0.275.11 清空工作区后重扫，旧批次内容仍命中 `内容重复(本批次)`：同目录只识别新增 1 个，同内容新目录 0/0；换内容不同的新副本才恢复 3/3。 | `gui-027511-scan-duplicate-excerpt.out`、`gui-027511-rescan-duplicate-one.png`、`gui-027511-rescan-duplicate-zero.png`；审计页 SCAN-01 |
| **ARCH-01** | ✅ 已修并真机关闭（v0.275.12） | v0.275.11 曾归档为无前缀/无扩展名 `安全色和安全标志`；根因 router 写裸决策名、mover 误当完整文件名。PR #243 只改 mover 消费端：以 parsed.ext 结尾（忽略大小写）当完整文件名，否则作为 std_name 重建规范名；三条测试先红后绿。v0.275.12 真机扫描→查询→进入下载→下载 1/1→归档 1，得到 `GB 2894-2025 安全色和安全标志.pdf` 且 `file_index.file_path` 同路径。 | `docs/audits/2026-12-19-win-arch01-fix.md`、`docs/audits/evidence/2026-12-19-win-arch01/real-verification.json`；旧审计页 ARCH-01 |
| **ARCH-01-DATA** | 存量，一次性修复待做（另记，未执行） | 只读盘点 4 个已知真实跑测库：`C:\Temp\PilotStd-win-gui-20261219\标准库\GB 国家标准\安全色和安全标志` 缺前缀与扩展名（48,295,473 字节、SHA-256 d605…7746b9 与下载件一致）；对应旧库 `file_index.id=1` 同指该错名，精确路径引用仅此 1 行；其他 3 个库无同类文件。 | `docs/audits/evidence/2026-12-19-win-arch01/inventory-readonly.json` |
| **UNREC-01** | 断，需修，新暴露 | 扫描允许扩展名但不可解析的 2 个文件：日志 `解析失败 no_match`、`扫描完成 0/2 识别成功`，UI 却报“扫描完成 0 个文件、0 无法识别”；工具→未识别文件处理显示“没有需要处理的未识别文件”。未识别文件丢失，收集入口不可用。 | `docs/audits/evidence/2026-12-19-win-full-ui/14-unrecognized-scan-zero.png`、`15-unrecognized-dialog-none.png`、`new-findings-log-excerpt.out`；走查页 UNREC-01 |
| **AUTO-01** | 观察，需确认，新暴露 | 一键处理汇总称“采标(版权受限) 1 / 需自行处理 GB/T 1.1-2020”，但同次日志 `organize_moved=2`、主表与库中已有 GBT 1.1、`file_index=2`；汇总与实际归档矛盾。 | `22-auto-summary.png`、`23-auto-after.png`、`new-findings-log-excerpt.out`；走查页 AUTO-01 |
| **NORM-01** | 观察，待定性，新暴露 | 取消自动运行后的混合状态点击“规范化”，进入查询流程，约 12s 后“查询完成”3 条；未到规范化最终产物；待定性是状态没清还是按钮绑错。 | `new-findings-log-excerpt.out`（10:13:31 段）、`walkthrough-observations.json`；走查页 NORM-01 |

### 未验证清单（单列，不进问题表）

> GUI 未验证原因：CUA `systemInput=false`、`keyboard=['window']`；窗口级右键不能产生 Qt `CustomContextMenu` 所需的系统级 `WM_CONTEXTMENU`，托盘属 explorer 外壳无应用窗口/无障碍树。不记通过、不记不存在。

1. 文件树右键：代码实际只有“导入工作区”1 项；**非 GUI 代码验证通过**（handler 菜单项 → `_run_scan`）。此前“6 项”对应的是工作表右键。
2. 工作表右键 6 项：复制、离线查看、增加文件、增加文件夹、移除所选文件、移除全部文件；**非 GUI 代码验证通过**（菜单清单 + 移除全部文件清表；其余未逐个触发）。
3. 表头右键列显隐：**非 GUI 代码验证通过**（菜单项 + hidden 切换）。
4. 托盘右键“显示/退出”：GUI 未验证，**等用户手动点一次**；代码入口 `_ui_setup_ops.py:45-48` 存在。
5. 待确认二次查询：未验证；本轮无待确认 CSV，仅打开选择器后取消。
6. 设置页字段保存：未验证；8 页只打开，未逐字段改值保存。

代码级证据：`docs/audits/evidence/2026-12-19-win-full-ui/context-menu-code-verification.json`
（**非 GUI 点击**；offscreen handler 直接调用 + `QMenu.exec` 替身，3 passed in 7.79s）。

## B. Win 端公告数据关系（2026-12-19 冻结登记）

> 用户提供，完整台账条目在 `docs/governance/ISSUE_LEDGER.md` 的
> “Win 端公告数据关系（2026-12-19 登记，先冻结，不改代码、不排期）”。

- **设计模型**：采集 `A=announcement.enabled`：本地公告，Win 自抓→解析 HTML/附件→匹配→写本地库
  （announcements / announcement_record / announcement_match / fetch_checkpoint / fetch_failures）。
  使用 `B=query.use_announcement_match`：用 Web 端公告数据；对 Win 是实时 HTTP
  `GET /api/announce/lookup`；不缓存到本机（`_query_via_cache` 无 `cache.put`）。
  两者是功能开关，可同时开；互斥只在“使用”层：一次查询整批只认一个源。
- **四组合**：A关B关 → 无公告数据，走实时站点；A开B关 → 本机公告数据；A关B开 → Web 实时，
  Web 不可达 = 没有公告数据；A开B开 → Web 优先，Web 不可达 → 本机（本地采集照常后台跑）。
- **双开硬规则**：1 按整批选源，不逐条混；2 Web 可达时 Web 未命中 → 实时站点，不读本机；
  3 Web 不可达 → 整批降级本机；4 查询中途 Web 断开 → 整批重试换源或本次报失败（待用户定）；
  5 Web 查询结果不落本地公告表；6 Web 模式下降级引擎不得读本地公告缓存。
- **现状与设计不符（4 处，待修）**：
  1. A/B 被做成互斥：`_settings.py:394-415`、`_settings_io.py:328-336`、`_actions_ops.py:166`、
     `_announce.py:117`。
  2. 混用漏洞：Web 未命中 → 引擎 → `CacheRepository.get` 先查 `standard_info_cache`，
     不命中回退 `announcement_match`（按标准号、不按来源）→ 会把本机公告数据读进来
     （`_single.py:52-66` `_step_cache_lookup`）。
  3. 单端后台抓取不存在（只有手动按钮 `on_check_announcements`）。
  4. `announcement.enabled` 现状只用于提示文案（`_announce.py:134`）和待确认对话框的本地库查询
     （`pending_query_dialog.py:364`），不驱动采集；“启动时检测新公告”找不到执行点。
- **未验证（待核）**：“启动时检测新公告”有无执行点；`announcement.enabled` 在 Web 端是否参与调度；
  matcher 的 `cache_rows` 是否写 `announcement_match`；A 开但从未抓过时引擎是否把空数据当命中。
- **待用户定**：1 双开 Web 未命中 → 实时站点不碰本机（确认）；2 查询中途 Web 断开 → 整批重试
  换本机 / 报失败；3 单端首次无数据 → 自动抓一次再查 / 提示先抓；4 后台抓取频率；
  5 B 开但未配 Web → 报错 / 允许（等于只用本机）。

## C. 不列入待修（已裁定/观察）

- **WR-02**：pending 只在归档成功后核销（`_organize.py:167`），查询/重查不自动核销，按设计如此。
- **WR-03**：离线通知聚合续期 debug 日志为预存观察，本轮只留证。
- **WR-04**：`win32crypt` 可选依赖缺失，DPAPI 回退成功，不是新失败。
- **GUI 已验证**：v0.275.11 主线 查询→进入下载→下载→归档 已通过；v0.275.10 已点扫描 3/3、
  查询成功 2/未收录 1、主题切换/重启保持、图标默认→灯塔即时且重启保持、设置 8 页打开；
  v0.275.11 复验托盘最小化/激活恢复。托盘右键菜单、OS 通知视觉、公告全链路仍未验证。

## D. 当前处置

- 2026-12-19 已先后按授权修 GUI-01（PR #242/v0.275.11）与 ARCH-01（PR #243/v0.275.12）；
  ARCH-01-DATA 存量一次性修复另记、未执行；
- 其余新暴露问题只登记，不修复；公告关系先冻结、不改代码、不排期；
- 待用户决定上述各项优先级/公告 5 个待定项后再逐项分析、处理。
