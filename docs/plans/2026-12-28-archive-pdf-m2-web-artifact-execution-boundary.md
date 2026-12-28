# EXECUTION_BOUNDARY · M2 Web 构建产物验证

- 版本：v1.1（2026-12-28 完成；v1.0 为执行前定稿）
- 状态：**已完成（M2 通过，按修正后的生产构建口径）**；证据目录 `docs/audits/evidence/2026-12-27-archive-pdf-mainline/m2/`
- 基线：`a3fec5e3`（M1 里程碑；`feat/archive-pdf-model`）；执行时主线任务包 v1.1、方案 v1.23、契约 v0.6（完成后任务包 v1.2、方案 v1.24）
- 目标：在 Windows 开发机隔离实例中，对当前 HEAD 的 Web 源码执行 **type-check / lint / test / build** 四件套并记录 `web/dist` 哈希；以本机 `uvicorn` 启动真实 `docker.app:app` 并挂载构建产物；用 **Playwright 真实 Chromium 登录**后验证聚合搜索“本地正文命中”与本地 PDF 打开路由。
- 性质：**开发机构建产物验证**；**不是 Docker 容器验证，也不是目标 Web 部署验证**。不改生产代码/schema/契约/真实配置；不写真实库/生产；不 push/合并；发现生产 bug 走刹车。
- 数据来源：复用 M1 临时实例已归档并索引的 S08（HG/T 20646.4-1999，5 页）与 S12（GB/T 9019-2015，6 页）；M2 **不重新 OCR**、不修改冻结样本。

## 1. 范围与隔离

- **Web 四件套位置**：`D:\PilotStd-wt\archive-pdf-model\web`（含 `node_modules`；源码 HEAD `a3fec5e3`，工作树仅 `docs/plans` 有本事项改动，`web/src` 无改动）。
  - 命令：`pnpm --config.verify-deps-before-run=false run type-check`、`... run lint`、`... run test`、`... run build`；记录退出码、耗时、输出摘要（vitest 计数、dist 资产）。
  - 构建前先记录现有 `web/dist` 树哈希并备份到 `%TEMP%\m2-dist-preexisting`（仅作对比，不提交）；构建后记录新哈希，`web/dist` 为未跟踪产物，不提交。`web/pnpm-workspace.yaml` 不存在，不依赖/不提交（执行中确认：调研期间一次未带 flag 的 pnpm 调用曾临时生成，已删除）。
  - **构建期 env（执行中发现并修正）**：生产构建必须按 CI Docker 构建作业口径注入 `VITE_SUPERUSER_USERNAME=superadmin`（`.github/workflows/ci.yml:1513-1522`；`web/.env.example` 同值），并加 `CI=1` 避免 visualizer 副作用；无该 env 的构建在 PROD 下触发 G-028 守卫抛错白屏（`web/src/main.ts:114-118`）。以 CI 等价 env 的最终构建作为挂载产物；两次构建均记录哈希，不改源码。
- **隔离实例**：临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（`git worktree add --detach <path> a3fec5e3`）；`data/`、`logs/`、`m2-library/`、`web/dist/` 均在临时 worktree 内；不启动真实仓库 `D:\PilotStd-wt\archive-pdf-model` 的 `data/`（含真实候选 DB）或 `D:\PilotStd` 下的任何数据。
- **构建产物挂载**：把四件套刚构建的 `web/dist` 复制到临时 worktree 的 `web/dist`，核对两侧树哈希一致；`docker/app.py` 的 `DIST` 相对临时 worktree 解析。旧 `web/dist` 与新构建的对比结果如实记录（相同或不同均记录）。
- **数据准备（只读复制 M1）**：用 SQLite backup API 从 `C:\Temp\pilotstd-m1-win-20261228\data\pilotstd.db` 复制到 `<m2wt>/data/pilotstd.db`；复制 `m1-library` 到 `<m2wt>/m2-library`；把复制库中 `file_index.file_path`、`archive_pdf_lineage.current_path` 的旧前缀 `C:\Temp\pilotstd-m1-win-20261228\m1-library` 替换为 `<m2wt>\m2-library`；`archive_pdf_lineage.original_path_at_ingest` 保留 M1 历史来源（2 行，不参与存在性/路径校验；执行中口径）。核对 `PRAGMA integrity_check=ok`、`file_index=2`、`lineage=2 ACTIVE`、`archive_pdf_text_index=11` 行、`archive_pdf_job=2 COMPLETED/B/INDEXED`；记录 M1 临时 DB/库文件 SHA 前后不变（证明只读复制）。不复制 `.fernet_key`/真实配置/`.env`。
- **临时配置**：`<m2wt>/data/config.json` 仅设 `storage.root_dir=<m2wt>/m2-library`、`network.probe_targets=["127.0.0.1:9"]`、`notification.enabled=false`（其余默认，保持 `query.aggregate.enabled=true`）。进程级 env 仅：`SUPERUSER=superadmin`（与 CI 构建的 `VITE_SUPERUSER_USERNAME` 一致、非 `admin`）、`SUPERUSER_PASSWORD=<临时值>`、`JWT_SECRET=<临时值>`、`PYTHONIOENCODING=utf-8`、`STANDARD_ROOT=<m2wt>/m2-library`；仅 uvicorn 进程加黑洞代理 `HTTP(S)_PROXY/ALL_PROXY=http://127.0.0.1:9`、`NO_PROXY=127.0.0.1,localhost,::1` 隔离外部站点出站（查询适配器不读 `network.proxy`）；不读取真实 `.env`。
- **服务入口**：`<venv>\python.exe -m uvicorn docker.app:app --host 127.0.0.1 --port 18765`，cwd 为临时 worktree；日志落 `<m2wt>/logs`。启动后先 `GET /api/health` 取 `version`/`schema_version`。
- **允许新增**：本规格、证据（报告/脱敏 JSON/日志摘录/必要截图）、plans 版本回写、架构/实施日志/测试基线同步；**禁止修改** `pilotstd/`、`docker/`、`web/src/`、`scripts/`、真实 DB/配置。
- **预期不验证（如实标注为未验证）**：Docker 容器、HTTPS/反代/子路径部署、目标部署实例、真实外部站点可达性与结果正确性、Win 端、通知渠道与通知铃铛、历史库回填、Win 本地命中缺口（已另记录）。

## 2. 执行步骤

1. **预检**：确认 HEAD=`a3fec5e3`、`web/src` 无未提交改动、无占用 18765 端口的进程、临时 worktree 路径不存在、临时 M1 实例文件存在；记录 M1 源 DB/library SHA 基线。
2. **四件套**：依次执行 type-check、lint、test、build；每步落盘输出并记录退出码/耗时/摘要；构建前记录旧 dist 哈希并备份；构建后计算新 dist 树哈希、文件数/字节数、`index.html` SHA 与引用资产；若 `test` 因 `npx` 取包异常，改用 `pnpm exec vitest run` 并在报告注明（同一测试套件）。
3. **建临时 worktree + 挂载产物**：`git worktree add --detach` 到 `a3fec5e3`；复制新 `web/dist`；核对树哈希。
4. **准备隔离数据**：复制 DB/库、重写路径、执行完整性/计数核对；写临时 `data/config.json`；核对目标 PDF SHA 与冻结原件一致。
5. **启动真实服务**：后台启动 uvicorn；轮询 `/api/health` 至 200；核对响应 `version`、`schema_version`；确认 `/` 返回 index.html 且 `/assets/...` 字节哈希与 dist 一致（证明真实应用挂载了本次构建产物）。
6. **Playwright 真实浏览器验证**（Python Playwright 1.62 + 已安装 Chromium，headless；`locale=zh-CN`；不 mock 任何 API、不绕过登录）：
   - 启动用 `chromium.launch(headless=True, channel="chromium")`（实测默认 headless 对 PDF 链接会下载；channel=chromium 才新标签打开）；浏览器 `context.route` 仅放行本实例 origin，阻断 Google Fonts 等外部资源（放行 chrome-extension 等 PDF viewer 内部资源），记录阻断情况。
   - 打开 `/login`，在真实表单输入临时超级用户与密码并提交；确认离开 `/login`、`/api/auth/me` 返回 `username`/`role`、浏览器持有会话 Cookie；截图登录页（如保留）。
   - 通过侧边栏/直接 URL 进入 `/aggregate`；在搜索框输入 **`管道材料`**（命中 S08，预期 5 条本地命中）并点击“搜索”；捕获 `GET /api/query/aggregate` 响应（状态、`local_pdf_hits` 数量、`stats.local_pdf_hits`、外部站点摘要、`reason`）；等待本地命中区可见，读取 DOM（分区标题、计数、首卡标题/页码/片段长度、打开链接 href 与 `#page=N`）。
   - 点击首条“打开本地 PDF”；记录浏览器行为（新标签/下载）、新标签 URL（含 `#page=N`）与浏览器侧响应状态/`content-type`/`content-disposition`（inline）/`cache-control`（no-store）。浏览器侧 `response.body()` 对 PDF 为 viewer 包装，**不作为字节校验**；用同一浏览器上下文 `context.request.get(href 去掉 #fragment)` 取原始字节/头，与库中 `current_sha256`、冻结原件 SHA（S08 `c1e75b03...`）比对并记录；不把链接替换成非浏览器请求（点击仍为真实操作）。
   - 再搜索 **`公称直径`**（命中 S12，预期 6 条）并同样核对/打开首条本地 PDF（S12 `968c4749...`）。
   - 补充空态：搜索一个不存在的词（预期 0 条本地命中），确认“本地正文未命中”/“共 0 条”展示（若外部站点耗时过长可记录等待时长；不影响本地命中验收）。
   - 外部站点可能因开发机网络不可达而失败或耗时；**不以外部站点成功为 M2 验收条件**，但必须记录 `sites_ok/sites_total/reason`，并确认外部失败/空结果不阻塞本地命中展示（页面行为）。
7. **证据与复核**：产出 `m2-web-report.md`、`m2-web-result.json`（脱敏：**不记录片段文本/PDF 字节/密码/密钥**，片段只记长度；不记录桌面账号；服务器日志只取脱敏摘录）、`m2-build-result.json`（四件套与 dist 哈希）、`m2-log-excerpt.txt`、必要截图（若截图出现本地命中片段，先隐藏 `.agg-local-snippet` 元素再截，并在报告注明；否则不提交截图）。核对运行后 DB 的 `archive_pdf_job`/`text_index`/`file_index` 未被破坏、目标 PDF SHA 不变、M1 临时 DB SHA 不变；停止 uvicorn（记录退出方式）并确认端口释放。
8. **版本/文档**：M2 规格 v1.0→v1.1；方案 v1.23→v1.24（§5.9 + 修订记录/§11/§13）；主线任务包 v1.1→v1.2（里程碑记录）；证据 README 更新 M2；`docs/onboarding/27-implementation-log.md`、`docs/testing/testing-baseline.md`、`docs/architecture/modules/ui.md`（如涉及）同步；契约 v0.6 本事项不改语义（不改）。跑 `tests/unit/archive_pdf`、`tests/test_query_aggregate_local.py` 与 `check_all.sh --fast --guards --ci`；确认生产代码零改动；提交 M2 里程碑并同步主工作区 `docs/plans`；不 push/合并。

## 3. 证据字段

- `m2-build-result.json`：`baseline`、`node`/`pnpm`、`commands[]`（`name`/`cmd`/`exit_code`/`duration_s`/`summary`）、`pre_build_dist_hash`、`post_build_dist_hash`、`dist_files`/`dist_bytes`、`index_sha256`、`index_assets`、`preexisting_same_as_built`、`web_src_dirty`、`notes`。
- `m2-web-result.json`：`baseline`、`scope`、`build`（引用/摘要）、`instance`（temp_worktree/head/port/entrypoint/env 非敏感项/data_dir/library_root/logs/health/static_asset_check）、`data`（M1 源 DB SHA、复制 DB SHA、库文件 SHA 与冻结 SHA、路径重写、integrity、计数）、`browser`（引擎/版本/headless/locale）、`login`、`queries[]`（`query`/`request`/`response` 摘要/`dom`/`hits[]` 仅 lineage/标准号/页码/snippet_length 等非正文信息）、`pdf_opens[]`（状态/头/字节数/SHA/期望 SHA/是否一致/弹窗或下载行为）、`assertions[]`（`name`/`ok`/`detail`）、`post_checks`、`limitations`。
- `m2-web-report.md`：结论、环境/隔离、四件套与 dist 哈希、服务与静态产物、数据来源、真实浏览器步骤/结果、本地 PDF 路由、边界与未验证项、证据清单。
- `m2-log-excerpt.txt`：脱敏关键行（启动/健康/登录成功/查询/本地 PDF；不含密码/Cookie/正文）。

## 4. 失败/停止条件

- 无法隔离数据目录（例如服务会读写真实仓库 `data/`、真实 `.env`、真实库/配置）→ 立即停止；
- Web 四件套出现源码/测试/类型/lint/build 失败（非环境问题）→ 停下定位；M2 不改生产代码；
- 环境缺失：`pnpm`/`node_modules`/Playwright/Chromium/uvicorn 不可用或端口无法绑定 → 暂停、记录、按任务包停止条件汇报；
- uvicorn 无法启动/健康检查失败/静态产物未挂载/登录无法完成/本地命中不出现/本地 PDF 路由失败且为生产代码问题时 → 停下定位；不绕过、不 mock、不改生产代码；
- 外部站点全部失败/超时**不是**停止条件（记录即可，前提是聚合接口 200 且本地命中正常展示）；
- 任何触碰真实库/真实配置/生产的行为 → 停止；
- 环境级失败：暂停、记录、汇报；不把开发机构建产物验证说成 Docker 或目标 Web 部署验证。

## 5. 自检清单（执行前）

- [x] 基线 `a3fec5e3`；`web` 源码干净；四件套命令与记录口径已定
- [x] 构建产物哈希口径（相对路径 + 文件 SHA256 的树哈希）与新旧 dist 对比已定
- [x] 临时 worktree/`data`/`logs`/`db`/`library`/临时 config/env 隔离已确认；不触碰真实仓库 `data/`
- [x] M1 数据只读复制与路径重写口径、完整性/计数核对已定
- [x] Playwright 真实登录 + 聚合搜索本地命中 + 本地 PDF 路由步骤与断言已定（不 mock、不绕过）
- [x] 证据脱敏（无片段正文/PDF 字节/密码/密钥/桌面账号）与停止条件已确认
- [x] 版本回写（M2 规格 v1.1、方案 v1.24、任务包 v1.2）与门禁命令已确认

## 6. 执行结果（2026-12-28）

- **通过（59/59 断言）**。Web 四件套：type-check 0（10.8s）、lint 0（13.0s，0 errors/393 warnings）、test 0（137.9s，180 文件/1547 例）、build 0（尝试 1：17.3s；最终 env 构建：14.2s）。
- **执行中修正 1（构建期 env）**：既有 dist 与无 VITE env 构建一致（`8906e75e…`，89 文件/2,750,732 字节），在 PROD 下因缺少 `VITE_SUPERUSER_USERNAME` 抛错白屏（真实浏览器首次访问 `/login` 发现）。按 CI Docker 构建口径 `CI=1 VITE_SUPERUSER_USERNAME=superadmin` 重建，最终 dist **`3cc744b5…`**（89 文件/2,750,575 字节，`index.html` SHA `aa8b906e…`）；复制到临时 worktree 后哈希一致并用于验证。构建期 env 前置条件记入报告；建议后续补本地构建文档（未改生产代码）。
- **执行中修正 2（浏览器/PDF 证据口径）**：`channel="chromium"` 新标签打开；PDF viewer 扩展 frame 出现、无下载事件；浏览器侧响应头 200/`application/pdf`/`inline`/`no-store`；原始字节用同 context 请求：S08 114,268 字节 SHA `c1e75b03…`、S12 156,766 字节 SHA `968c4749…`，`%PDF-` 且与冻结原件一致。查看器渲染仅本地临时截图确认（4/5 页），截图含正文未入证据。
- **实例/数据**：临时 worktree `C:\Temp\pilotstd-m2-web-20261228`（`a3fec5e3`）＋ `uvicorn docker.app:app` 127.0.0.1:18765（临时 `SUPERUSER=superadmin`；仅 uvicorn 进程黑洞代理隔离出站）；health 200（`schema_version=101`、`version=unknown`）；`/` 与 8 个资产字节哈希均与 dist 一致（9/9）；M1 数据只读复制（M1 DB SHA 保持 `76903f0d…`），重写 `file_index.file_path` 2 行与 `archive_pdf_lineage.current_path` 2 行；`original_path_at_ingest` 保留 M1 历史来源。
- **真实浏览器**：`POST /api/login` 200（`superadmin`/`admin`/`must_change_password=false`）→ 侧边栏进入 `/aggregate`；三查询 `local_pdf_hits` = 5（S08，5,103ms）/ 6（S12，5,099ms）/ 0（空态，5,070ms）；外部站点经黑洞代理隔离，`items=0`、`sites_ok=6/6`（应用口径，不视为外部成功证据）；本地命中区/计数/首卡/页码/href/空态断言全通过；两条 PDF 新标签 URL 均以 `#page=4` 结尾。
- **后置核对**：临时库 `archive_pdf_job=2 COMPLETED/B/INDEXED`、text=11 行/3,911 字符、`file_index=2`、无 PENDING/PROCESSING；目标 PDF SHA 不变；主工作树/主工作区 `data/` 未写入；`pilotstd/docker/web/scripts` 零改动；端口已释放。
- **证据**：`docs/audits/evidence/2026-12-27-archive-pdf-mainline/m2/{m2-web-report.md,m2-build-result.json,m2-web-result.json,m2-log-excerpt.txt,m2-web-e2e.py.txt,screenshots/}`；方案 v1.24 §5.9、任务包 v1.2；M2 规格 v1.0→v1.1；契约 v0.6 不变。
