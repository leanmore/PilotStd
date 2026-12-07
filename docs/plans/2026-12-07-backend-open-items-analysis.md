# 任务包分析：后端下一批未结事项 #4 / #10 / #11（2026-12-07）

> 依据：`docs/plans/2026-12-07-open-items-ledger.md` §B（#4/#10/#11 及 §F.7）+ 本 lane 只读取证。
> 分支 `feat/open-items-backend`，基线 `origin/main=914b3f4c`（0.272.0）。**不 push / 不写生产库 / 不改 VERSION / 不改 schema。**
> 生产只读取证：`GET http://192.168.1.18:9028/api/health` → `version=914b3f4cf175af362a93d41b7a74f78ba52e2b56`、`schema_version=84`、`status=ok`（2026-12-07T18:20+08）。
> 已查阅：`docs/plans/2026-12-07-open-items-ledger.md`、`docs/onboarding/08-known-boundaries.md`（#13/#14）、
> `docs/reference/download-pipeline.md`（§七/§九/§十）、`docs/reference/adapter-development.md`、`docs/architecture/modules/query.md`（cqis 节）、
> `docs/ops/2026-12-06-nas-recovery-verification.md`（GB/T 713.7 既有只读证据）、`docs/ops/2026-12-05-std-code-normalization-remaining75.md`、
> `docs/plans/2026-12-02-pending-linkage-analysis.md`、`docs/plans/2026-12-01-win-web-alignment-assessment.md`。

## 一、归属（模块 / 目录 / 端点）

| # | 归属 | 关键文件（现态） |
|---|---|---|
| #4 | 数据完整性取证（只读）：`file_index` / 标准库磁盘 / `download_queue` / `announcement_record` | 生产 API `http://192.168.1.18:9028`；NAS 共享盘 `Y:\standards`（= 容器 `/standards`）；既有 SQL 证据在 `docs/ops/2026-12-06-nas-recovery-verification.md:45-51` |
| #10 | 部署路径：容器 API 入口 + Web 反代 base path | `docker/app.py`（`FastAPI(...)` 未设 `root_path`，无前缀中间件）、`docker/middleware.py`、`docker/api/auto.py:32`（`root_path=storage.inbox_dir`）、`web/src/api/http.ts:6`（`baseURL:'/api'` 硬编码）、`web/src/router.ts:1`（`createWebHistory()` 无 base）、`web/vite.config.ts`（无 `base`） |
| #11 | 下载链：适配器 / 能力判定 / 引擎注册 | `pilotstd/download/adapters/`（仅 `openstd_download`）、`pilotstd/download/capability_service.py`、`pilotstd/download/engine.py::_find_adapter`、`pilotstd/manager/facade/_base.py:220`（默认适配器列表）、`pilotstd/query/adapters/cqis.py`（DB50 权威源，列表行已带 `AttachmentUrl`） |

## 二、类别聚合（同类还有多少）

1. **#4 同类**：`GB/T 713.7-2023` 属「`standard_validity` 有行、`file_index` 无行」的索引缺口。既有台账口径为 **1 条真实疑似索引丢失**（`docs/ops/2026-11-30-data-integrity-remediation.md:102`，450 条 checker 误报之外仅此 1 条），本轮不扩大到全库扫描（无写权限、且非本项判据）。
2. **#10 同类**：反代/子路径缺陷是**类问题**——`/api/auto` 只是入口之一。全部 `/api/*` 路由与 SPA 静态资源共用同一 `baseURL`/`base`；修在 Web 客户端与 FastAPI 根路径两层，覆盖全体端点（不只 `/api/auto`）。后端另有一处同类：`storage.inbox_dir` 等**容器内文件系统路径**全部是绝对路径，任何"URL 前缀拼文件路径"的写法都属同类错误，本批用测试钉死。
3. **#11 同类**：查询侧 24 个适配器中声明了「全文/下载」能力的站点有 hbba/ahbz/njbz365/iso_gov/csres/cqis 等（`config/site_capabilities.yaml`），但下载侧此前只有 `openstd_download`（GB）。本批只落地**一个真实可复现出口**（DB50→重庆 cqis 官方 PDF），其余站点属同一能力缺口，登记为后续触发项（不写"暂缓"）。

## 三、改动面与冲突点

| # | 改动面 | 冲突点 / 约束 |
|---|---|---|
| #4 | 仅新增分析/取证文档（`docs/plans/2026-12-07-backend-open-items-analysis.md` + 08 边界回写）；**零代码、零写生产** | 需要 NAS 文件系统只读通道（本轮实测 `Y:` 可读）；不得把"磁盘有文件"写成"索引已修复" |
| #10 | `docker/app.py`、`docker/middleware.py`、`docker/api/auto.py`（注释/显式校验）、`web/src/api/http.ts`、`web/src/router.ts`、`web/vite.config.ts` + 新增测试 + 08/27 文档 | `docker/app.py` 是全局入口，改动必须保持默认部署（根路径 `/`）行为字节级不变；`web/` 改动触发四件套；`X-Forwarded-Prefix` 属不可信输入，必须白名单化（禁止 `..`/协议/查询串） |
| #11 | 新增 `pilotstd/download/adapters/cqis_download.py`；改 `adapters/__init__.py`、`pilotstd/download/__init__.py`、`capability_service.py`、`manager/facade/_base.py`、`query/adapters/cqis.py`（`is_downloadable`）、`config/site_capabilities.yaml`（supports_download）+ 生成物 + 测试 + `download-pipeline.md`/`manager.md`/`query.md` | v77 迁移源码受 P-106 校验和约束**不可改**、schema 不升级 ⇒ 新出口只能走 `capability_service` 的**代码兜底**（表命中优先，表未含新出口）；必须不抢 GB 链、不动 `QUERY_TO_DOWNLOAD_SITE`（迁移快照测试锁定）；`pilotstd/download/` 与 `pilotstd/manager/` 均有 G-031 文档映射 |

**串行理由**：#10 与 #11 都会改门禁窗口（`check_all`）与文档 08/27；同 lane 串行（#4 取证→#10→#11→统一门禁），避免同文件/同窗口冲突。生产只读取证与本地实现可并行。

## 四、并行串行与关键路径

- 关键路径：**#4 取证（已完成，1 次只读）→ #10 实现+测试 → #11 实现+真实联网验证 → 统一门禁 → 文档回写 → 报告**。
- 并行组（不冲突、可同时）：#4 文档整理 || #10 代码；#11 站点实时侦查（只读 curl）|| #10 测试。
- 串行组：`check_all --fast --ci` 与 `pytest` 全量只跑一次（收口）；`web/` 四件套在 #10 内一次跑完。

## 五、验收方式（怎么算完）

| # | 判据 | 验收证据 |
|---|---|---|
| #4 | 「在盘 / 不在盘 / 无法确认」三选一 + 证据 | **在盘**：`Y:\standards\GBT 713.7-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf`，1,547,184 B，SHA256 `F1D6B7BC…FFB8A`；`file_index` 无行（既有只读 SQL 证据）+ `download_queue` 0 行 + `announcement_record` 3 行（既有只读 SQL 证据）；映射证据：`file_index` 已知行 `/standards/GB 国家标准/过期作废/GB 713-2014 …pdf` 在 `Y:\standards\GB 国家标准\过期作废\` 逐字存在 |
| #10 | 子路径部署下 `POST /api/auto` 路径正确：`auto_run` 收到容器路径 `/inbox`（不拼 `/pilotstd`）；`X-Forwarded-Prefix` 只影响 URL 生成；Web 在 `VITE_BASE_PATH=/pilotstd/` 下 API/静态/路由基址正确 | 新增单测：前缀白名单、中间件 `scope.root_path`、`/api/auto` 依赖覆盖断言 `auto_run("/inbox")`、`app.root_path` 环境变量、Web base 解析函数；`pnpm build` 产物 `index.html` 资源前缀实测 |
| #11 | 至少 1 个非 GB 站可下载、真实可复现 | **cqis（DB50/T 950-2026）**：真实联网 `POST http://db.cqis.cn/LocalStandard/GetDB50ShareList` 返回 `AttachmentUrl`，GET 到 **218,475 B、`%PDF-1.7`**；适配器单测（mock）+ `capability_service` 判定 + `engine._find_adapter` 路由；失败分类复用 `failures.py`（`not_found`/`network`/`other`）；GB/openstd 既有套件零回归 |
| 门禁 | 相关 pytest + ruff/mypy + `check_all --fast --ci` + Web 四件套 | 命令与输出贴进报告 |

## 六、门禁预检（开工前已确认）

| 门禁 | 触发 | 预检结论 |
|---|---|---|
| G-010 行数档位 | 改源码 | 新增 `cqis_download.py` 控制在 400 行内；`engine.py` 542 行**不改**（路由走 capability/`can_handle`，不碰 engine） |
| G-031 文档同步 | `pilotstd/download/`、`pilotstd/manager/`、`pilotstd/query/adapters/` | 同批回写 `download-pipeline.md` / `manager.md` / `query.md` |
| G-059/G-060 能力书 | 改 `config/site_capabilities.yaml` | 改后跑 `check_site_capabilities.py` + `gen_adapter_capability_doc.py`（含 `--check`） |
| G-032/G-012 注释语言 | 新代码 | 中文注释；英文仅标识符/站点原文 |
| Web 四件套 | 改 `web/` | `cd web && pnpm type-check && pnpm lint && pnpm test && pnpm build` |
| 统一门禁 | 全部 | `bash scripts/check_all.sh --fast --ci`（Git Bash 可用）|
| 红线 | 全局 | 不写生产库、不重启服务、不改容器、不改 schema、不改 VERSION、不 push |
