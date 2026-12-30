# Web 端到端验证 · 2026-12-29 Win 本地 PDF 命中残余清单 Web 对等项 + P1-02/P2-06/P2-07/P3-01 归档证据

- 日期：2026-12-29（21:02–21:40 +08:00）
- 对象：`bc9d8a42`（`feat/archive-pdf-model`，任务指定的最终实现提交）的 **干净导出**；工作树 `D:\PilotStd-wt\archive-pdf-model` 仅新增未提交 docs/evidence（本目录）。
- **HEAD 进度说明**：执行期间上游 HEAD 前进到 `a256acd4`（含 `04308ba1`、`a256acd4`，均为 bc9d8a42 之后由其他任务/lead 提交）。`git diff bc9d8a42..a256acd4 -- web/ docker/` **为空**；`pilotstd/archive_pdf/b_search.py` 仅一次换行格式化（无语义变化）；其余改动为 Win UI（`pilotstd/ui/**`）、迁移校验（`_migration_checksum.py`/`migration_checksums.json`）、`desktop/PilotStd.spec` 与测试。本证据严格绑定 `bc9d8a42` 导出（未重新构建/重跑 `a256acd4`）；若需把归档口径改为绑定 `a256acd4`，Web/API 代码路径相同，但应由 lead 决定是否重跑。
- 执行者：web-e2e（受 lead 委派）；本任务**未改生产代码/Win/后端/真实配置**，**未 commit/push**。
- 结论：**PASS**——5 组真实浏览器运行（真实 `uvicorn` + `web/dist` + Playwright Chromium，真实 `/login` 表单、不 mock 业务 API）共 **653 条断言全部通过**：main **422/422**、error 态 **70/70**、disabled 态 **62/62**、timeout 态 **65/65**、缺失 PDF/越界路径/边界 **34/34**。
- 汇总 JSON：[`web-e2e-result.json`](web-e2e-result.json)（自包含断言清单、计数、响应状态、哈希、限制、观察、缺陷）；原始运行结果在 [`raw/`](raw/)。

## 1. 环境与构建

| 项 | 值 |
|---|---|
| 隔离根 | `C:\Temp\pilotstd-web-closure-20261229`（`app/` = `git archive bc9d8a42` 导出；`varB/` `varC/` `varT/` 变体） |
| 导出 | `git archive --format=zip bc9d8a42` → 展开；zip SHA-256 `ac37c7fc…c864e`；3,338 文件（不含 `web/node_modules`，构建时 junction 到工作树） |
| 构建命令 | `CI=1 VITE_SUPERUSER_USERNAME=superadmin npm run build`（`web/` 下；Node v24.15.0 / npm 11.12.1；退出码 0，19.1s） |
| `web/dist` | **89 文件 / 2,759,527 字节**；`index.html` SHA-256 `5b7e4f37…98bcd0`；`index.html` 引用 10 个资产全部存在；打包产物含全部新 IA/本地状态/三语字面量（19 个 marker 全命中）→ `data/build-result.json` |
| dist 树哈希（`sha256-tree-v1`） | **`52e7184518d83e6a79b1a905b66d77518a72fc33f813c6209918917fe9fb8cbf`**（digest 变体；hex 变体 `46e6662a…b5cdb3`；算法与两变体见 `data/build-result.json`） |
| Python / 浏览器 | `D:\PilotStd\.venv\Scripts\python.exe` 3.14.2；Playwright **1.62.0**；Chromium **151.0.7922.34**（`channel="chromium"`，headless，内置 PDF viewer） |
| 服务 | `python -m uvicorn docker.app:app --host 127.0.0.1 --port <18766|18767|18768|18769>`（cwd 为各实例 `app/`）；`/api/health` 200：`status=ok`、`version=unknown`（开发态未设 `APP_VERSION`）、`schema_version=101`、`database/monitor_service/parser=true`、`checks` 全 ok、`capability_book valid`（`data/health-*.json`） |
| 隔离 | 各实例 env：`SUPERUSER=superadmin`、`SUPERUSER_PASSWORD`/`JWT_SECRET` 为**本任务临时随机值**（仅存 `%TEMP%` 的 `logs\.session-secret.json`，不入证据）、`STANDARD_ROOT=<实例库根>`、`HTTP_PROXY/HTTPS_PROXY/ALL_PROXY=http://127.0.0.1:9`、`NO_PROXY=127.0.0.1,localhost,::1`；浏览器 route 仅放行本实例，阻断外部字体等（实际阻断 `fonts.googleapis.com`） |

### 1.1 数据源（P2-06 回填产物）

- 源：`C:\Temp\pilotstd-p2-06-backfill-20261229\{data\pilotstd.db,library\,config\config.json,.fernet_key}`（**只读**）。
- 源 DB SHA-256 `d84f04ed…857da9`：运行前后一致；源 library 30 文件 / 60,241,000 字节，清单哈希 `c41b5bc4…fae7c6`：运行前后一致（`data/post-run-check.json`）。
- 实例 A 数据库 = SQLite backup API 只读复制（SHA `c3c56f21…1505b9`）；config 仅改 `storage.root_dir`（→ 回填 library）、`network.probe_targets=["127.0.0.1:9"]`、`notification.enabled=false`，其余保留；`.fernet_key` 复制。
- 初始统计（`data/data-source-manifest.json`）：`file_index` 30（30 active PDF）、`archive_pdf_lineage` 30 ACTIVE、文本索引 **619 行 / 514,226 字符**、`archive_pdf_job` **COMPLETED 28 + PARTIAL 2**（B/INDEXED 28、B/PARTIALLY_INDEXED 2）；`integrity_check=ok`、外键违规 0；用户 0（启动后创建临时 `superadmin` 1 个）。
- 运行后：A 的业务表（file_index/lineage/text/job）与初始一致（`A_functional_tables_unchanged=true`）；仅新增临时用户与临时偏好；`integrity_check=ok`。

### 1.2 四个隔离实例

| 实例 | 端口 | 角色 | 变化（仅临时副本/临时配置） |
|---|---|---|---|
| A | 18766 | 主验证：回填 DB 副本 + 回填 library 原件（`STANDARD_ROOT`） | 无（只读业务使用） |
| varB | 18767 | 缺失 PDF / 过期链接 / 刷新更新 / 越界路径 | DB+library **副本**；`吊车` 的 PDF 在测试中从副本移除；`SHS 1011-2004` 血缘 `current_path` 改指向库外副本 `varB\outside\outside-probe.pdf`（存在） |
| varC | 18768 | error / disabled 真实态 | DB 副本；临时 config `archive_pdf.search.enabled="maybe"`（error）→ 重启后 `false`（disabled） |
| varT | 18769 | 真实 timeout 态 | DB 副本（~3.15 GB）：5 行**不命中**「管道材料」的文本前置 600 MB ASCII 填充；真实 SQLite LIKE 扫描超过 10 s → `SearchTimeoutError` |

## 2. 基准数据：独立计算的本地命中（真实 `search_local_pdf_text`）

只读 `ReadOnlyDatabase` 打开实例 DB，用最终代码 `search_local_pdf_text(limit=20, snippet_chars=120, timeout_seconds=10)` 计算（`data/ground-truth.json`，只记计数/lineage/页号/元数据/片段长度，不落正文）：

| 查询 | `query_kind` | 命中 | 说明 |
|---|---|---:|---|
| `管道材料` | keyword | **5** | 单文档 HG/T 20646.4-1999，页 4,5,3,1,2；片段长度 121,122,121,39,112 |
| `压力容器` | keyword | **12** | 多文档：GB/T 9019-2015 6 页 + 01R405-压力表安装图集.PDF 5 页（标准号为空，标题回退文件名）+ SHS 1011-2004 1 页 |
| `GB/T 9019` | number | **6** | GB/T 9019-2015 页 3,4,5,6,1,2 |
| `ZZZ不存在的检索词` | keyword | **0** | 空态 |
| `吊车`（varB 专用） | keyword | **1** | 20吨至500吨各型汽车式吊车起重性能表.pdf 第 11 页；用于缺失文件场景 |

## 3. 逐项验证结果

### 3.1 导航与信息架构（P3-02 Web）

- 登录：`/login` 真实表单 → `POST /api/login` 200、`ok=true`、`role=admin`、`must_change_password=false`；离开登录页；会话 Cookie `pilotstd_token` + `csrf_token` 已设（仅记录名称/属性）；`/api/auth/me` 200 且身份一致；侧边栏 14 项，点击「聚合搜索」→ `/aggregate`。
- **两主标签**：`[role=tab]` 恰好 2 个，顺序「外部查询结果」「本地查询结果」；本地标签在有命中时带角标（如 `本地查询结果 5`），0 命中无角标。`/api/query/aggregate` 返回 `local_pdf_hits` 数组（含空数组）时才出现本地标签与刷新入口（旧后端兼容由 Vitest 覆盖）。
- **站点信息为二级信息**：`.agg-sites-title` =「站点信息」仅在外部面板内出现一次，**不在** tablist/主标签中（`site_info_not_a_main_tab` 断言）；摘要 `6 / 6 站点成功`（number 查询 3/3）常驻；失败明细可展开（本次外部被黑洞代理隔离，app 口径全部 `ok=true`，无失败明细可展开）。外部视图切换为「合并列表 / 按站点分组」。
  - ⚠️ **与任务书措辞差异（如实记录）**：Win 最终实现是「外部主标签内二级页签 结果列表 / 站点信息」；**Web 最终实现按 2026-12-29 决策文档为「外部结果内二级小标签 + 摘要 + 可展开信息」**，没有「结果列表/站点信息」二级页签，也没有把站点信息做成与结果同级的主标签。按 Web 设计判定 **PASS**；Win 的二级页签布局不在本 Web 证据范围。
- 外部/本地互不影响：外部 `items=0` 但本地有命中时，外部面板显示摘要 + 站点信息 + 提示「外部站点未找到匹配的标准，本地查询结果有 N 条命中」+「本地查询结果」切换按钮，**不**显示全局空态；两边都 0 才显示 `AggregateEmptyState`「未找到匹配的标准」。默认主标签为外部；本地命中不进入 `.agg-item`、不参与外部排序/高亮。
- 无裸 i18n key（`aggregate_search.*` 正则 0 命中）、无 `VITE_SUPERUSER_USERNAME` 守卫白屏。

### 3.2 查询与本地命中（A，zh-CN；`raw/main-result.json`）

四组查询 API 均 200、`enabled=true`、`local_pdf_state={status:"ok",error:""}`、外部 `items=0`、`reason=not_found_any`、`sites_ok/sites_total` 为 6/6（keyword）与 3/3（`GB/T 9019`，number 候选仅 3 站）；`stats.local_pdf_hits` 与 `local_pdf_hits` 长度、独立基准**逐项一致（顺序/lineage/标准号/名称/状态/页号/文件名/片段长度）**；命中对象键恰为 `lineage_id, standard_number, standard_name, status, page_no, snippet, file_name`（**无路径字段**）。

| 查询 | API 200 | 本地命中 / stats / DOM 卡 | 计数文案 | 状态列 zh-CN | 本地页签 | 空态 | 外部摘要 |
|---|---:|---:|---|---|---|---|---|
| `管道材料` | ✓ | 5 / 5 / 5 | 共 5 条 | 现行 | 第 4,5,3,1,2 页 | —（非空） | 0 条；6/6 |
| `压力容器` | ✓ | 12 / 12 / 12 | 共 12 条 | 现行 | 12 条（含标准号空值→标题=文件名，`agg-local-file` 不重复） | — | 0 条；6/6 |
| `GB/T 9019` | ✓ | 6 / 6 / 6 | 共 6 条 | 现行 | 第 3,4,5,6,1,2 页 | — | 0 条；3/3 |
| `ZZZ不存在的检索词` | ✓ | 0 / 0 / 0 | 共 0 条 | — | — | **本地正文未命中** | 0 条；6/6；外部空态「未找到匹配的标准」 |

- 覆盖范围提示与覆盖率摘要（每份响应/每个本地标签，含 0 命中与非 ok 态）：`stats.local_pdf_coverage` 恰为
  `{total_active_pdfs:30, indexed_active_pdfs:30, unindexed_active_pdfs:0, indexed_pages:619, indexed_chars:514226, jobs:{pending:0,processing:0,completed:28,partial:2,skipped:0,failed:0}}`；
  DOM 文案 `已索引 30/30 份 PDF（619 页） · B 作业：完成 28、部分 2、跳过 0、失败 0、待处理 0、处理中 0`。30 份历史回填 PDF 在 Web 本地命中区可见（5/12/6 条），覆盖率与 B 作业摘要与 API/DB 一致。
- 卡片：`target="_blank"`、`rel="noopener"`、href `/api/query/local-pdf/{lineage}#page=N`；片段以纯文本插值（仅记长度，未落正文）。
- 截图：`01-login.png`（填写前）、`02-aggregate-external-tab.png`（外部标签；无片段可见）、`03-aggregate-local-hits-zh-CN-masked.png`、`04a-aggregate-empty-external.png`、`04b-aggregate-local-empty-masked.png`。

### 3.3 刷新本地结果（P2-09，A；`raw/main-result.json` `refresh`）

在 `压力容器`（12 条）本地标签点击「刷新本地结果」：
- 恰好新增 **1** 个 `GET /api/query/aggregate?query=压力容器…`（200，`stats.local_pdf_hits=12`，state ok）；重跑聚合接口（当前后端无本地独立检索端点，同时刷新外部）。
- 进行中观测：刷新按钮 `disabled=true`、`app-btn--loading`、`aria-busy=true`；搜索输入与搜索按钮均禁用；**旧 12 张卡与「共 12 条」保留**、本地标签保持选中、不卸载本地区、无整页骨架屏（`skeleton_present=false`）。
- 完成后：按钮恢复可用、输入/搜索恢复；仍在本地标签；卡片 12 张/「共 12 条」/覆盖率与新响应一致；两次聚合 `elapsed_ms` 5116→5115。
- 数据变化后的真实更新（varB，`raw/missing-result.json` `refresh_after_removal`）：`吊车` 1 条命中时移除副本 PDF → 刷新进行中旧 1 张卡保留（loading/disabled）→ 完成后响应 0 条，DOM 更新为 0 卡 +「本地正文未命中」（非错误），页签保持本地。
- 截图：`05-local-refresh-loading.png`（loading + 旧结果保留）、`22-refresh-after-removal-loading-masked.png`、`19-refresh-after-removal-updated-empty-masked.png`。

### 3.4 本地检索非 ok 真实态（P3-07/P2-08；varC/varT；`raw/states-*-result.json`）

仅改临时根 config，不改生产代码；每个请求外部仍 `items=0 / 6/6 / not_found_any`、外部空态正常（外部照常）。

| 态 | 触发（临时 config/DB） | API `stats.local_pdf_state` | 本地 UI | 重试 | 断言 |
|---|---|---|---|---|---:|
| **error** | `archive_pdf.search.enabled="maybe"`（非法布尔 → `search_settings` 抛错 → `error=local_search_settings_invalid`；日志 `local pdf search settings invalid`） | `{status:"error", error:"local_search_settings_invalid"}`，hits=0 | 错误框「本地正文检索失败」；**不显示**「本地正文未命中」；0 卡；覆盖率/范围提示仍在；`data-state="error"` | 「重试本地检索」真实可点：恰好 1 个新聚合请求（200），按钮 loading+disabled+aria-busy，旧错误提示保留、不卸载本地区；完成后仍 error、按钮恢复；`12b-…after-retry` | 70/70 |
| **disabled** | `archive_pdf.search.enabled=false`（重启同一实例） | `{status:"disabled", error:""}`，hits=0 | 「本地正文检索未启用」；**无**重试按钮；**不显示**「本地正文未命中」；0 卡；覆盖率仍在；`data-state="disabled"`；刷新入口仍在 | 无（按设计） | 62/62 |
| **timeout** | varT 慢查询副本：5×600 MB 非命中文本行，真实 `search_local_pdf_text` 超过 10 s → `SearchTimeoutError`（日志 `local pdf search timed out after 10.0s`） | `{status:"timeout", error:"local_search_timeout"}`，hits=0 | 「本地正文检索超时，请缩小检索范围或稍后重试」；无「未命中」；覆盖率原文（30/30、619 页，含 28/2 作业）；`data-state="timeout"` | 「重试本地检索」→ 新请求 200、loading/disabled、旧提示保留、再次 timeout、按钮恢复 | 65/65 |

- 三语覆盖 error/disabled/timeout：en「Local full-text search failed / Retry local search」「Local full-text search is disabled」「Local full-text search timed out; narrow the query or try again later」，zh-TW「本地正文檢索失敗 / 重試本機檢索」「本地正文檢索未啟用」「本地正文檢索逾時，請縮小檢索範圍或稍後重試」；en 下不出现简体「现行」等；无裸 key。截图：`11`–`17`、`24`–`27`。
- `unavailable`（DB 未就绪）与未知非 ok 状态回退未在真实浏览器触发；由后端单测 + Vitest（`AggregateLocalPdfHits.state.test.ts`、`AggregateSearchView.localState.test.ts`）覆盖，本次未重跑 Vitest（web-parity 已跑四件套）。

### 3.5 本地 PDF 打开（P1-02 / P2-07 / P3-06；A + varB）

| 来源 | 新标签 URL（真实点击 `target=_blank`） | 浏览器响应 | 原始字节（同 context.request，同 Cookie） | PDF 页数（pypdf） | Chromium 查看器 | 哈希/魔数 | 截图 |
|---|---|---|---|---|---|---:|---|---|
| `管道材料` 首卡 HG/T 20646.4-1999 | `…/api/query/local-pdf/01MB0TXQJ26N4J2CV77AS5XN7P#page=4` | 200；`application/pdf`；`inline; filename*=utf-8''…`；`no-store`；`content-length: 114268` | 200；同头；**114,268 字节**；`%PDF-` | **5** | 扩展 frame `chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html`；`pdf-viewer` 存在；**pageSelector=4 / pagelength=5**；canvas 5 个 | SHA `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc` = 源 PDF = DB `current_sha256` | `06-pdf-viewer-toolbar-hgt-4of5.png` |
| `压力容器` 首卡 GB/T 9019-2015 | `…/api/query/local-pdf/01MB0TXSXM53CGGJWFJ593NX62#page=4` | 200；`application/pdf`；inline；`no-store`；`content-length: 156766` | 200；**156,766 字节**；`%PDF-` | **6** | 同 viewer；**pageSelector=4 / pagelength=6**；canvas 6 个 | SHA `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91` = 源 PDF | `07-pdf-viewer-toolbar-gbt-4of6.png` |
| varB `吊车`（移除前） | `…/api/query/local-pdf/01MB0VXTZJDP66MWN254Q69XWD#page=11` | 200 | 200；**2,244,829 字节**；`%PDF-`；SHA `6199d0c0…5c2a97` = 源 | **15** | **pageSelector=11 / pagelength=15**；canvas 15 个 | 一致 | `23-pdf-viewer-toolbar-diaoche-11of15.png` |

- 无下载事件（`downloads=[]`）；`#page=N` 合法（4≤5、4≤6、11≤15）且查看器实际停在 N 页（pageSelector=N；缩略图/当前页内容在临时诊断截图中可见——**未入证据**）。
- **P1-02 Web 渲染结论**：headless `channel="chromium"` 可真实渲染 PDF（内置 viewer 扩展 + canvas 全部页），`#page=N` 生效。证据截图**只裁查看器顶部 56 px 工具栏**（lineage id、页码 N/总页数、缩放、工具栏），**不含文档正文**；完整页面正文截图仅在临时根做过诊断，已删除，从未进入证据。
- 说明：`#page=N` 为 Chromium 内置查看器 best-effort 行为，不承诺所有浏览器/查看器；Firefox/WebKit/Edge/移动端未验证。

### 3.6 缺失 PDF、过期链接、越界路径（varB；`raw/missing-result.json`）

- **移除前**：`吊车` 命中 1 条且可打开（见 3.5）。
- **缺失**：从 **varB library 副本** 移除 `20吨至500吨各型汽车式吊车起重性能表.pdf`（源回填 library 未动、SHA 不变）→ 点击**已渲染的过期链接**：新标签打开 `…/api/query/local-pdf/01MB0VZT…#page=11`，浏览器响应 **404**、`application/json`、47 字节、`{"error":"本地 PDF 不存在或不可访问"}`；原始 GET 同 404/JSON，无 `%PDF-` 字节；主页面不崩溃（仍显示 1 卡、可继续操作）；截图 `18-missing-pdf-open-404-popup.png`。
- **搜索时缺失**：重新检索 `吊车` → 200、`local_pdf_hits=0`、state ok、DOM「本地正文未命中」（`search_local_pdf_text` 在 `_doc_info` 过滤掉本机不存在的文件；"搜索仍命中但点击失败"只发生在文件在搜索后被移除的竞态，已用过期链接覆盖）。
- **刷新更新**：见 3.3（1 卡 → 0 卡 + 未命中）。覆盖率仍 30/30 / 619 页——**覆盖率是 DB 口径、不检查文件存在性**（`b_coverage.py` 文档口径），记录为观察而非缺陷。
- **越界路径**：`SHS 1011-2004` 血缘 `current_path` 指向库根外但存在的 `varB\outside\outside-probe.pdf`（并同步 `file_index.file_path`）。`压力容器` 仍 12 命中（含该卡 `file_name=outside-probe.pdf`、页 5）；点击打开 → 新标签 **404 JSON** 同上（`content-type: application/json`、47 字节、无 PDF 字节）；原始 GET 404；截图 `20-traversal-open-404-popup.png`。路由按 `get_allowed_roots` realpath 前缀校验拒绝。
- **边界**：不存在 lineage（26 位 `0…0`）→ 404 `{"error":"本地归档记录不存在"}`；25 位 id → 404 同；未登录 GET 有效 lineage → **401**（鉴权中间件；本次未记录/未使用 Cookie 值）。

### 3.7 三语与主题

- 三语：以应用**真实持久化偏好**（`PUT /api/user/preferences` `ui.language` + localStorage `pilotstd_locale`）后 reload 生效（`i18n.ts` 启动时读取 savedLocale；`useUserPreferences/store` 从后端水合）。不 mock API。
  - **en**：主标签 `External results` / `Local results 5`；站点信息 `Site info` / `6 / 6 sites succeeded`；本地 `Local results` / `5 hits`；状态列 `Active`（**不出现简体「现行」**）；`Page 4`；`Open local PDF`；`Refresh local results`；覆盖率英文串；空态 `No local full-text matches`、外部空态 `No matching standards`；error/disabled/timeout 文案与按钮（见 3.4）。截图 `08`、`14`、`16`、`26`。
  - **zh-TW**：`外部查詢結果` / `本地查詢結果 5`；`站點資訊` / `6 / 6 站點成功`；`本地查詢結果` / `共 5 條`；状态 `現行`；`第 4 頁`；`開啟本地 PDF`；`重新整理本機結果`；覆盖率繁体；空态 `本地正文未命中`、外部 `未找到符合的標準`；error/disabled/timeout 繁体（见 3.4）。截图 `09`、`15`、`17`、`27`。
  - 无裸 key；`<html lang>` 静态为 `zh-CN`（应用不更新它，不作为语言判定；以页面标题/标签/状态文案与持久化 locale 判定）。
- 主题：经真实设置页 UI（设置 → 界面 → `.theme-option`）经典白 → 暗夜黑（`data-theme="dark"`，body 背景 `rgb(15,23,42)` 对比亮色 `rgb(241,245,249)`；radio `aria-checked` 正确切换；聚合页暗色下查询/覆盖率/命中正常）→ 恢复经典白。截图 `10-aggregate-dark-theme-masked.png`。护眼绿/科技蓝未测。

### 3.8 旧后端兼容 / 边界态

- 旧后端（无 `local_pdf_hits`/`local_pdf_state`/`local_pdf_coverage`）不显示本地标签/刷新、不误标本地能力；`unavailable`/未知状态、`local_pdf_state` 缺失兼容：**本次未用真实旧后端/旧响应验证**，引用 web-parity 的 Vitest 证据（`AggregateSearchView.tabs.test.ts`、`localPdfHits.test.ts`、`localState.test.ts`、`AggregateLocalPdfHits.state.test.ts`）与后端单测。未构造或伪造旧响应。

## 4. 观察与缺陷（未修复，仅报告）

1. **既有 Web 缺陷（非 bc9d8a42 引入，不在本次提交改动内）**：设置 → 界面 → 「界面语言」下拉（管理员）只改变自身显示值；页面仍为中文、localStorage `pilotstd_locale` 仍为 `zh-CN`、后端偏好不变。`SettingsView` 未绑定 `SettingsTabAppearanceMixed` 发出的 `update:selectedLocale`/`localeChange`；且 `i18n.global.locale` 只在启动时由 savedLocale 初始化，`store.locale` 无到 i18n 的 watch，故语言切换需 reload 才生效。证据：`main-result.json → settings_observations.after_select_english = {h1:"设置", saved_locale:"zh-CN", lang_select_text:"English"}`；`git log` 显示两文件最后改动 2026-12-24 / 2026-12-22，`bc9d8a42` 未触及。`web/src/views/SettingsView.vue`、`web/src/components/SettingsTabAppearanceMixed.vue`。
2. **Web IA 与 Win 措辞差异**：见 3.1（Web 为二级内联信息，Win 为二级页签；与 2026-12-29 决策文档一致）。
3. **timeout 预算在超大行上的超调（合成变体观察）**：10 s 超时由 SQLite progress handler 检查；单条 600 MB 行上的 `LIKE` 不可中断，合成变体实际墙钟到 timeout 约 42–47 s（正常 30-PDF 库检索 3–6 ms）。状态/文案/重试语义正确；`pilotstd/archive_pdf/b_search.py`（既有实现，未改）。
4. 覆盖率是 DB 口径不检查物理文件（缺失副本文件后仍 30/30），符合 `b_coverage.py` 文档口径。
5. error/timeout 本地头仍显示「共 0 条」，同时显示错误框；不渲染「未命中」（已断言）。

**未发现 bc9d8a42 新增 Web 功能缺陷**；以上 1 为既有、2 为设计口径、3/4 为观察。

## 5. 限制与未验证项

- 仅 **headless Chromium 151**；未验证 Firefox/WebKit/Edge、移动端、真实键盘/读屏；PDF 渲染仅在 Chromium。
- P1-02 可视化证据为 **56 px 工具栏裁图**（页码/总页数）+ 查看器 DOM 数据（extension frame、pageSelector、pagelength、canvas 数）；**不含正文**；完整正文渲染此前在临时诊断截图中肉眼确认（已删）。
- timeout 仅通过 **合成慢查询 DB 副本** 触发（5×600 MB；~3.15 GB；`indexed_chars` 被填充放大到 3,146,242,226，页面/文件数仍 619/30，覆盖率摘要文本不变）；正常数据下超时路径未自然触发。
- `unavailable`、未知状态回退、旧后端兼容、DB 异常降级：未真实浏览器触发；由后端单测 + Vitest 覆盖。
- 外部站点被黑洞代理隔离：`items=0`、`reason=not_found_any`、app 摘要 6/6 或 3/3 **仅为应用口径**，不评估外部站点可达性/正确性；本地命中与外部互不阻塞已验证。
- 缺失 PDF 的"先命中后打开"仅覆盖竞态（过期链接）；搜索时缺失按设计被排除。
- 语言切换未走管理员设置下拉（既有缺陷）；非管理员路径、其他页面翻译、无刷新即时切换未验证；`<html lang>` 静态。
- 主题仅 light/dark；green/blue 未测。
- 非 Docker/HTTPS/反代/子路径/生产部署；`version=unknown`；`schema_version=101`；不是发布产物验证。
- Win 端由其他执行者负责（本目录不含 Win 证据）；`P3-01` 的"外部摘要口径"仅如实记录 Web 应用口径。
- 临时根 `C:\Temp\pilotstd-web-closure-20261229` 保留（实例 DB 含 3.15 GB varT 副本、临时 config、日志、`logs\.session-secret.json` 临时凭据文件）——**不是证据，勿提交/外传**；临时口令/密钥仅本任务有效。

## 6. 证据清单

| 路径 | 内容 |
|---|---|
| `README.md` | 本报告 |
| `web-e2e-result.json` | 汇总（自包含 653 条断言清单、运行/状态/计数/哈希/观察/缺陷/限制/隐私扫描） |
| `raw/main-result.json` | 主运行（422 断言；IA/4 查询/刷新/PDF 打开/三语/主题/设置观察） |
| `raw/states-error-result.json`、`raw/states-disabled-result.json`、`raw/states-timeout-result.json` | error 70 / disabled 62 / timeout 65 断言（真实态 + 重试 + 三语） |
| `raw/missing-result.json` | 缺失 PDF/过期链接/刷新更新/越界路径/边界 34 断言 |
| `data/build-result.json` | 构建命令/env/耗时/dist 文件清单与树哈希/`index.html` 哈希/产物 marker 校验 |
| `data/data-source-manifest.json` | 回填源与实例 DB/库清单哈希、初始统计、30 PDF 名/大小/SHA、30 血缘元数据 |
| `data/ground-truth.json` | 独立命中计数/元数据/页号/片段长度（无正文） |
| `data/health-{A,varB,varC,varT}.json`、`data/variant-*.json`、`data/timeout-prep.json`、`data/post-run-check.json`、`data/cleanup.json` | 健康、变体来源、慢查询计时、运行后完整性、收尾（实例停止/端口释放/无残留进程） |
| `logs/uvicorn-log-excerpt.txt` | 脱敏日志摘录（启动/登录/聚合/本地 PDF 200/404/timeout/settings invalid/代理隔离；无正文/凭据/桌面用户名） |
| `scripts/*.txt` | 脱敏脚本：`web-e2e-main.py.txt`、`web-e2e-states.py.txt`、`web-e2e-missing.py.txt`、`web-e2e-timeout.py.txt`、`search-truth.py.txt`、`prep-*.py.txt`、`build-manifest.py.txt`、`post-run-check.py.txt`、`consolidate.py.txt`、`start-instance.ps1.txt`、`stop-instance.ps1.txt`（凭据仅从 env/临时文件读，无硬编码） |
| `screenshots/`（清单见 `web-e2e-result.json` 的 `screenshots` 字段） | `01` 登录（填写前）；`02` 外部标签；`03`/`08`/`09`/`10` 本地命中 zh-CN/en/zh-TW/暗色（片段隐藏+mask）；`04a`/`04b` 空态；`05`/`22` 刷新 loading；`06`/`07`/`23` PDF 工具栏裁图（4/5、4/6、11/15）；`11`/`15`/`16` disabled；`12`/`12b`/`13`/`14`/`17` error；`18`/`20` 404 JSON 弹窗；`19` 刷新后空态；`21` 移除前命中（mask）；`24`/`25`/`26`/`27` timeout |

截图遮罩：聚合页命中卡截图前隐藏 `.agg-local-snippet` 并叠加 Playwright `mask`（粉色块覆盖片段区域）；截图仅含标准号/标准名称/状态/页码/文件名等**元数据**与页面文案，不含 OCR 正文。PDF 截图仅 56 px 工具栏。登录页在填写前截图。JSON/日志/脚本不含片段正文、不含临时口令/JWT/Cookie 值/真实桌面账号。

## 7. 复现命令（临时根；不提交）

```powershell
# 1) 干净导出 + 构建（node_modules 可 junction 到工作树）
git -C D:\PilotStd-wt\archive-pdf-model archive --format=zip bc9d8a42 -o C:\Temp\pilotstd-web-closure-20261229\export\bc9d8a42.zip
# 展开到 <root>\app；junction <root>\app\web\node_modules -> 工作树 web\node_modules
cd C:\Temp\pilotstd-web-closure-20261229\app\web
$env:CI='1'; $env:VITE_SUPERUSER_USERNAME='superadmin'; npm run build

# 2) 数据与变体（只读源）
python scripts\prep_data.py            # DB/config/.fernet_key 复制到 app\data + 清单
python scripts\search_truth.py         # 真实 search_local_pdf_text 基准
python scripts\prep_variant.py varB --traversal
python scripts\prep_variant.py varC
# varC 临时 config: archive_pdf.search.enabled="maybe" (error) / false (disabled)
python scripts\prep_timeout.py 600     # varT 合成慢查询（5x600MB 非命中行；~3.15GB；约 90s）

# 3) 启动（临时强口令/JWT 由 env 提供；仅本机 127.0.0.1）
.\scripts\start_instance.ps1 -AppDir <root>\app -Port 18766 -Library C:\Temp\pilotstd-p2-06-backfill-20261229\library -Tag A
.\scripts\start_instance.ps1 -AppDir <root>\varB\app -Port 18767 -Library <root>\varB\library -Tag varB
.\scripts\start_instance.ps1 -AppDir <root>\varC\app -Port 18768 -Library <root>\varC\library -Tag varC
.\scripts\start_instance.ps1 -AppDir <root>\varT\app -Port 18769 -Library <root>\varC\library -Tag varT

# 4) 运行（E2E_PASSWORD 从临时凭据文件读取，不写入脚本/证据）
$env:E2E_BASE='http://127.0.0.1:18766'; $env:E2E_LIBRARY='C:\Temp\pilotstd-p2-06-backfill-20261229\library'
python scripts\web_e2e_main.py    --out <evidence>\raw\main-result.json --shots <evidence>\screenshots
$env:E2E_BASE='http://127.0.0.1:18768'; python scripts\web_e2e_states.py --mode error    --out <evidence>\raw\states-error-result.json --shots <evidence>\screenshots
# 改 varC config enabled=false、重启；再 --mode disabled
$env:E2E_BASE='http://127.0.0.1:18767'; $env:E2E_LIBRARY='<root>\varB\library'; python scripts\web_e2e_missing.py --out <evidence>\raw\missing-result.json --shots <evidence>\screenshots
$env:E2E_BASE='http://127.0.0.1:18769'; python scripts\web_e2e_timeout.py --out <evidence>\raw\states-timeout-result.json --shots <evidence>\screenshots
python scripts\post_run_check.py
python scripts\consolidate.py

# 5) 收尾
.\scripts\stop_instance.ps1 -Tag A; ... -Tag varB; ... -Tag varC; ... -Tag varT
```

## 8. 结论口径

- **Web 对等项**：两主标签、站点信息二级（Web 形态）、本地命中独立分区、状态列本地化、零命中「本地正文未命中」、覆盖范围/覆盖率/B 作业摘要、刷新本地结果（loading/禁用/旧结果保留/完成后更新）、disabled/error/timeout 真实态（含重试与三语）、缺失 PDF 与越界路径 404、PDF 打开与 `#page=N`、三语与主题——均以真实浏览器 + 真实服务端验证，**PASS**。
- **P1-02 / P2-06 / P2-07 / P3-01**：Web PDF 真实渲染 + `#page=N` + SHA/页数/响应头证据齐全（工具栏裁图）；回填 30 份历史 PDF 在 Web 本地命中可见（5/12/6 条 + 覆盖率 30/30、619 页、28/2 作业）；缺失/越界 404 清晰、不崩溃；外部被黑洞隔离时如实记录应用摘要口径，不将其当作外部成功证据。
- 未改生产代码/Win/后端；未 commit/push；临时实例已停止（A/varB/varC/varT，PID 20388/20396/19144/10660）、端口 18766–18769 已释放、无本次残留 Chromium/Playwright 进程（`data/cleanup.json`、`web-e2e-result.json → finished_cleanup`）。
- 证据卫生：`web-e2e-result.json → privacy_scan` 对全部证据文本（含本 README 与结果 JSON）扫描：临时口令/JWT 字面量/形状、Bearer、桌面用户路径/用户名、74 个真实 OCR 片段探针 → **0 命中**（`clean=true`）；`evidence_inventory` 记录除结果 JSON 自身外 62 个证据文件的字节数/SHA-256（29 张截图）。
