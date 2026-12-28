# M2 · Web 构建产物验证报告

- 日期：2026-12-28；基线 `a3fec5e3`（M1 里程碑）；主线任务包 v1.1→v1.2；方案 v1.23→v1.24；M2 规格 v1.0→v1.1
- 环境：开发机隔离临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（detached `a3fec5e3`）；本机 `uvicorn docker.app:app --host 127.0.0.1 --port 18765`；真实 `web/dist`；Playwright 1.62.0 + Chromium `channel="chromium"`（headless，`151.0.7922.34`）。
- 性质：**开发机构建产物验证**；**不是 Docker 容器验证，也不是目标 Web 部署验证**。不改生产代码/schema/契约/真实配置；不写真实库/生产；未 push/合并。

## 1. 结论

**M2 通过**（按修正后的生产构建口径）：

- Web 四件套全部通过：type-check、lint（0 error / 393 既有警告）、test（180 文件 / 1547 例全通过）、build；记录 `web/dist` 树哈希。
- **关键发现（已在执行中修正）**：构建前既有的 `web/dist` 与本次“不带 VITE 环境变量”的构建完全相同（`8906e7…`），但该产物在 **PROD 模式**下会被 G-028 启动守卫生效并抛错（`VITE_SUPERUSER_USERNAME 环境变量未设置，无法启动生产环境`），真实浏览器打开 `/login` 时页面白屏、不挂载。CI 的 Docker 构建作业显式注入 `VITE_SUPERUSER_USERNAME=superadmin` 后构建（`.github/workflows/ci.yml:1513-1522`），`web/.env.example` 也给出该值。按该 CI 口径重建后（`CI=1 VITE_SUPERUSER_USERNAME=superadmin`）产物正常启动；**最终验证使用的产物为 `3cc744b5…`，不是既有 dist**。
- 真实浏览器（Playwright Chromium）经真实 `/login` 表单登录成功（`superadmin` / `admin` / `must_change_password=false`）；经侧边栏进入 `/aggregate`；三个查询的聚合接口均 200，本地正文命中分别为 **5 / 6 / 0** 条，命中区、计数、页码、空态与链接均符合预期。
- 点击两条本地命中“打开本地 PDF”：浏览器新标签打开 `…/api/query/local-pdf/{lineage_id}#page=4`（无下载事件）；浏览器侧响应 200 / `application/pdf` / `inline` / `no-store`；同一会话上下文取原始字节：S08 114,268 字节、SHA `c1e75b03…`，S12 156,766 字节、SHA `968c4749…`，与冻结原件及 `current_sha256` 一致，均以 `%PDF-` 开头。
- 自动化断言 **59/59 通过**；运行后临时库的 `archive_pdf_job`（2 条 COMPLETED/B/INDEXED）、文本索引（11 行 / 3,911 字符）、`file_index`（2）均未被破坏；M1 源 DB/库 SHA 不变；主工作树 `data/` 与主工作区 `data/` 未被写入；端口已释放；`git diff a3fec5e3 -- pilotstd docker web scripts` 为空。

## 2. Web 构建与 dist 哈希

- 环境：Node `v24.15.0`、pnpm `11.9.0`；源码 HEAD `a3fec5e3`，`web/src` 无改动。
- 哈希口径（`sha256-tree-v1`）：`web/dist` 下全部普通文件按 POSIX 相对路径字典序，对每个文件累加 `sha256(relpath UTF-8 + NUL + sha256(file_bytes))`；不含 mtime/权限。
- 既有 dist 先备份到 `%TEMP%\m2-dist-preexisting`（仅临时对比，不提交）。

| 步骤 | 命令（`web/` 下，均带 `--config.verify-deps-before-run=false`） | 退出码 | 耗时 | 结果 |
|---|---|---:|---:|---|
| type-check | `pnpm run type-check` | 0 | 10.8s | `vue-tsc -p tsconfig.app.json --noEmit` 无错误 |
| lint | `pnpm run lint` | 0 | 13.0s | 393 problems（**0 errors**, 393 warnings，既有告警） |
| test | `pnpm run test` | 0 | 137.9s | **Test Files 180 passed (180)；Tests 1547 passed (1547)**；Duration 134.68s |
| build（尝试 1，无 VITE env） | `pnpm run build` | 0 | 17.3s | built in 5.04s；dist `8906e75e…`，89 文件 / 2,750,732 字节；**与既有 dist 完全相同**；PROD 下白屏（见 §1） |
| build（最终，CI 等价 env） | `CI=1 VITE_SUPERUSER_USERNAME=superadmin pnpm run build` | 0 | 14.2s | built in 1.80s；dist **`3cc744b585780684eeee35cedf9a7542902d64d8805113b865c7f4d15adaad4b`**，89 文件 / 2,750,575 字节；用于挂载与验证 |

- 既有（构建前）dist：`8906e75ee81dc97b9b306ef15b3d478ac0186a8622b47a90cd819e22d5a1b9c3`，89 文件 / 2,750,732 字节，`index.html` SHA `9e15ce40db5fbfb50b100d9770d1ac02617584b97bcec6fccca6de28485bcc25`。
- 最终 dist：`3cc744b585780684eeee35cedf9a7542902d64d8805113b865c7f4d15adaad4b`，89 文件 / 2,750,575 字节，`index.html` SHA `aa8b906ed0f7b57ae6f44cee7c90c8661abc5d53820bcf5fc370f60f8a6c45b5`；`index.html` 引用 `/assets/index-C1wvFpXd.js` 等 8 个资产，全部存在于 dist。
- 复制到临时 worktree 后树哈希与主工作树构建产物一致（`3cc744b5…`，89 文件 / 2,750,575 字节）。
- 说明：`web/pnpm-workspace.yaml` 在本次运行前后均不存在，不依赖；首次非 CI 构建生成被忽略的 `web/stats.html`，已删除。`web/dist` 为未跟踪构建产物，不提交；主工作树 `web/dist` 现为最终 env 构建，旧产物备份在 `%TEMP%\m2-dist-preexisting`。
- **建议（不在本任务改代码）**：`docs/onboarding/07-dev-workflow.md` 的本地四件套命令未注明生产构建需 `VITE_SUPERUSER_USERNAME`；建议后续补文档或构建脚本，避免本地 `pnpm run build` 产物在 PROD 下白屏。

## 3. 隔离实例与数据

- 临时 worktree：`C:\Temp\pilotstd-m2-web-20261228`（`git worktree add --detach … a3fec5e3`）；`data/`、`logs/`、`m2-library/`、`web/dist/` 均在临时 worktree 内。
- 启动：`D:\PilotStd\.venv\Scripts\python.exe -m uvicorn docker.app:app --host 127.0.0.1 --port 18765`，cwd 为临时 worktree；lifespan 开启。env：`SUPERUSER=superadmin`（临时）、`SUPERUSER_PASSWORD`（临时、强口令，不入证据）、`JWT_SECRET`（临时，不入证据）、`STANDARD_ROOT=<wt>\m2-library`、`PYTHONIOENCODING=utf-8`；仅 uvicorn 进程加黑洞代理 `HTTP(S)_PROXY/ALL_PROXY=http://127.0.0.1:9`、`NO_PROXY=127.0.0.1,localhost,::1`。不读取真实 `.env`。
- 临时 `data/config.json`：`storage.root_dir=<wt>\m2-library`、`network.probe_targets=["127.0.0.1:9"]`、`notification.enabled=false`；其余默认（`query.aggregate.enabled=true`、`archive_pdf.search.enabled=true`、queue worker 启动但空闲）。
- 健康：`GET /api/health` 200；`status=ok`、`schema_version=101`、`version=unknown`（开发态未设置 `APP_VERSION`）；`services.database/monitor_service/parser=true`；`checks` 磁盘/调度器/`database_rw` 均 ok；`capability_book` valid（20261207.1）。
- 静态挂载：`GET /`、`GET /assets/index-C1wvFpXd.js` 及 index 引用的 8 个资产全部 200，字节 SHA 与临时 worktree `web/dist` 文件逐一相同（9/9）；`/aggregate` 由 SPA 回退返回 `index.html`。
- 数据：用 SQLite backup API 从 `C:\Temp\pilotstd-m1-win-20261228\data\pilotstd.db` 只读复制；`m1-library` 复制为 `m2-library`；重写 `file_index.file_path`（2 行）与 `archive_pdf_lineage.current_path`（2 行）前缀为 M2 临时库根；`archive_pdf_lineage.original_path_at_ingest` 保留 M1 历史来源（2 行，不参与存在性/路径校验）。
- 复制后核对：`PRAGMA integrity_check=ok`、`foreign_key_check=0` 行；`file_index=2`、lineage=2（均 ACTIVE）、`archive_pdf_text_index=11` 行/3,911 字符、`archive_pdf_job=2` 均 `COMPLETED/B/INDEXED`、attempt=1、`archive_pdf_attempt=2`、`archive_pdf_page_result=11`。复制库（改写后）SHA `184f1f3b534641e5b8c14076d2d39173d4d6f3fab7a8970c084e9c6a015e7466`。
- M1 源未被修改：其 DB SHA 前后均 `76903f0d…`，两个 PDF SHA 不变；冻结样本 S08 `c1e75b03…`、S12 `968c4749…` 与目标文件一致。
- 重启说明：首次启动（12:56）挂的是无 env 的旧 dist，登录页白屏；重建后 13:01 重启（同一临时 worktree/DB）。重启时应用日志先报 `scheduler_lock` 唯一约束错误，随即 `调度器互斥锁已接管（前 PID=7792 已退出）`，健康检查 scheduler ok——属同一临时库重启的锁接管噪声，非 M2 验收项。

## 4. 真实浏览器链路

- 浏览器：Playwright Python `1.62.0`；`chromium.launch(headless=True, channel="chromium")`；`locale=zh-CN`；视口 1440×1000。**不 mock 任何业务 API、不绕过登录**。
- 外部资源隔离：浏览器 `context.route` 仅放行 `http://127.0.0.1:18765`，阻断外部 http(s)（实际阻断 1 个 `fonts.googleapis.com` 请求，使用回退字体）；`chrome-extension://` 等浏览器内部资源放行（PDF viewer 需要）。
- 登录：打开 `/login` → 填写真实表单 → 提交 `POST /api/login` 200（`ok=true, username=superadmin, role=admin, must_change_password=false`）；会话 Cookie `pilotstd_token`（HttpOnly）与 `csrf_token` 已设置（不记录值）；自动进入 `/`；侧边栏 14 个导航项，点击“聚合搜索”→ `/aggregate`；`GET /api/auth/me` 200 且身份一致。

### 4.1 检索（真实输入框 + 点击“搜索”）

| 查询 | 聚合接口 | `local_pdf_hits` / `stats.local_pdf_hits` | 外部 `items` | 站点摘要 | 本地命中区 DOM |
|---|---|---:|---:|---|---|
| `管道材料` | 200，5,103 ms | 5 / 5 | 0 | `sites_ok=6/6`、`reason=not_found_any`（外部被黑洞代理隔离，见 §6） | 标题“本地正文命中”，计数“共 5 条”，5 张卡；首卡 `HG/T 20646.4-1999` / 第 4 页 / `现行`；片段长度 121/122/121/39/112（**只记录长度**） |
| `公称直径` | 200，5,099 ms | 6 / 6 | 0 | 同上 | “共 6 条”，6 张卡；首卡 `GB/T 9019-2015` / 第 4 页 / `现行`；片段长度 121/121/121/29/122/121 |
| `ZZZ不存在的检索词` | 200，5,070 ms | 0 / 0 | 0 | 同上 | “本地正文命中 / 共 0 条 / 本地正文未命中”；空态“未找到匹配的标准” |

- 命中卡字段与接口一致：标准号、标准名称、状态、页码、文件名、片段长度；`lineage_id` 与页码对应预期（S08 `01MAXF1Q57YBZKV7YV1H95Q4BY`，S12 `01MAXF1Q50VMTQ5AMQX8PP2JH5`）。
- 链接：`target="_blank"`、`rel="noopener"`，首条 href 分别 `/api/query/local-pdf/01MAXF1Q57YBZKV7YV1H95Q4BY#page=4`、`/api/query/local-pdf/01MAXF1Q50VMTQ5AMQX8PP2JH5#page=4`（与首卡页码一致）。
- 本地命中排序/页码与只读 `search_local_pdf_text` 预期一致；外部站点为 0 结果时本地命中区仍正常展示。

### 4.2 本地 PDF 打开

| 来源查询 | 浏览器行为 | 新标签 URL | 下载 | 浏览器侧响应 | 原始请求（同 context.request，同 Cookie） | SHA 比对 |
|---|---|---|---|---|---|---:|
| `管道材料` | 新标签（popup） | `http://127.0.0.1:18765/api/query/local-pdf/01MAXF1Q57YBZKV7YV1H95Q4BY#page=4` | 0 | 200；`application/pdf`；`inline; filename*=utf-8''…`；`cache-control: no-store`；`content-length: 114268` | 200；同头；**114,268 字节**；`%PDF-`；SHA `c1e75b03bde1e30ba3455327688bbecb7238a67d01e844f8a34669f6ec1481dc` | **一致**（S08） |
| `公称直径` | 新标签（popup） | `http://127.0.0.1:18765/api/query/local-pdf/01MAXF1Q50VMTQ5AMQX8PP2JH5#page=4` | 0 | 200；`application/pdf`；`inline; filename*=utf-8''…`；`cache-control: no-store`；`content-length: 156766` | 200；同头；**156,766 字节**；`%PDF-`；SHA `968c4749af82de386278cff23590ecee9b1fcd93e94a154c7838e5f57ae5fe91` | **一致**（S12） |

- 两个新标签均检测到 Chromium PDF viewer 扩展 frame（`chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html`）；`downloads=[]`。
- 说明：浏览器侧 `response.body()` 对 PDF 是 viewer 包装数据，不用于哈希；原始字节/头用**同一浏览器上下文**的 `context.request.get(href 去掉 #fragment)`（自动携带会话 Cookie）获取，属真实 HTTP 路由请求，不替代点击。
- 补充渲染核验（**不入证据**）：本地临时诊断中用同一实例/浏览器打开首条本地 PDF 并截图观察，查看器显示 **4 / 5 页**且正文渲染，与 `#page=4` 一致；该截图含文档正文，已删除，不提交。

## 5. 自动化断言与运行后核对

- 断言总数 **59**，通过 **59**，失败 **0**。覆盖：登录与会话（HTTP 200、role/must_change、Cookie、离开登录页）、侧边栏进入聚合页、三组查询的接口状态/本地命中数/`stats.local_pdf_hits`/DOM 卡片数与计数/首卡元数据/href/`target`/`rel`/空态、两次 PDF 打开的浏览器新标签/页码锚点/浏览器响应头/原始请求状态与头/`%PDF-` 魔数/SHA 期望、`/api/auth/me`、页面未出现 `VITE_SUPERUSER_USERNAME` 守卫错误。
- 运行后临时库：`archive_pdf_job` 仍 2 条 `COMPLETED/B/INDEXED`（attempt=1）、无 PENDING/PROCESSING；`file_index=2`、lineage=2 ACTIVE、text=11 行/3,911 字符、attempt=2、page_result=11；临时库用户 1（临时 `superadmin`，仅临时实例）。
- 目标 PDF SHA 不变；M1 源 DB SHA 前后不变（`76903f0d…`）；主工作树 `data/` 的 DB mtime 仍 `2026-12-27 18:30:30`、config mtime 仍 `2026-12-28 12:44:24`（与运行前观察一致，未写入）；主工作区 `D:\PilotStd\data` 的文件 mtime 仍为 12/12、12/23（未写入）。
- `git diff a3fec5e3 -- pilotstd docker web scripts` 为空；`git status` 仅本事项 docs；端口 18765 已释放，uvicorn 进程已停止（job_kill 后对残留 PID 23856 `Stop-Process`）。
- 控制台：3 条 error，含 1 条被阻断的 Google Fonts `ERR_FAILED` 与未登录探测请求的 401；登录后业务 API 均 200，不影响断言。

## 6. 观察、边界与未验证项

- **构建期 env 前置条件**：生产构建必须有 `VITE_SUPERUSER_USERNAME`（CI Docker 作业为 `superadmin`）；缺失时构建成功但 PROD 运行抛错白屏。本次按 CI 口径重建后通过；既有本地 dist 不具备生产能力。此为配置/文档前置条件，不是生产代码缺陷，未改代码；建议后续补本地构建文档/脚本。
- **外部站点**：uvicorn 进程出站经黑洞代理隔离；服务日志可见 `ProxyError(127.0.0.1:9)` / `WinError 10061`。聚合响应 `items=0`、`reason=not_found_any`，但应用仍报 `sites_ok=6/6`（应用自身口径）。**本次不将 `sites_ok=6/6` 当作外部站点成功证据**，也不评估外部站点可达性、结果正确性或失败归因（均不在 M2 验收范围）；外部为 0 结果时本地命中区正常展示已覆盖。
- 未验证：Docker 容器、HTTPS/反代/子路径部署、目标 Web 部署实例、真实外部站点、Win 端、通知渠道/铃铛、历史库回填、FTS、大库性能。
- 临时库未复制 M1 `.fernet_key`：既有加密渠道凭证无法用新 key 解密（启动日志 `_CREDE` 告警），`notification.enabled=false`；不影响本事项。
- `archive_pdf_lineage.original_path_at_ingest` 保留 M1 前缀（仅历史来源，不参与路径校验）；功能路径已指向临时库。
- 健康 `version=unknown`（开发态）、`schema_version=101`；不是发布产物验证。
- 临时实例保留供复核：`C:\Temp\pilotstd-m2-web-20261228`（含临时 DB、`m2-library`、`web/dist`、原始日志；临时超级用户口令为临时值；请勿提交/外传）；旧 dist 备份在 `%TEMP%\m2-dist-preexisting`（临时）。

## 7. 证据清单

- `m2-web-report.md`（本报告）
- `m2-build-result.json`（四件套命令/结果、dist 哈希、构建期 env 发现）
- `m2-web-result.json`（脱敏：实例/数据/登录/查询/DOM/PDF 路由/断言/后置核对/限制；无片段正文、PDF 字节、密码、密钥、Cookie 值）
- `m2-log-excerpt.txt`（脱敏关键日志：启动/健康/登录/聚合/本地 PDF/外部代理隔离）
- `m2-web-e2e.py.txt`（Playwright 脚本归档；通过环境变量读临时口令，无硬编码口令）
- `screenshots/m2-01-login.png`、`screenshots/m2-02-aggregate-local-hits-masked.png`、`screenshots/m2-03-aggregate-empty-masked.png`（本地命中区/空态截图预先仅隐藏 `.agg-local-snippet`，避免正文入证据）
- 版本/文档回写：M2 规格 v1.1、方案 v1.24 §5.9、任务包 v1.2、证据 README、实施日志、测试基线、架构 UI 模块；契约 v0.6 不变。
