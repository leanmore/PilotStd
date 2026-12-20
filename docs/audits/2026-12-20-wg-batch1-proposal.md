# WG 批1（WG-01..04）只读分析与落地方案 + OBS-08 核实（2026-12-20）

> 基线 `main 73057766`（v0.276.0）。**本文只是分析与待审方案，不改码**；台账已把 WG-01..11/OBS-08 标为已立项、GUI-04 并入 WG-03、schedule 复验待销项。所有改动须用户审后另起失败测试再实施。

## 1. WG-01 公告列表（本地）

**现有数据/入口**
- 本地 SQLite `announcements`（公告头）：`id,source_site,pid,announce_no,title,publish_date,source_url,attachment_url,raw_data,created_at,updated_at,parse_status`。
- 明细 `announcement_record`：`announcement_id, announce_no, source_site, row_index, standard_number, std_name, publish_date, implement_date, expiry_date, superseded_by, status, confidence, parser_engine, approved_* , raw_text, fetched_at...`；查询缓存 `announcement_match` 只是标准号→状态聚合，不是管理列表数据源。
- `pilotstd/manager/announce_service.py:390 get_announcement_sources` 是 `SELECT DISTINCT standard_number,source_site,std_name,fetched_at` 的**标准行摘要**，不是公告头清单，且丢announce_no/title/parse_status/空记录公告，不能直接当WG-01。
- Web只读参考：`docker/api/announcement_detail`/`announce.py` 与 `web/src/views/AnnounceView.vue`；Win 实现不调用 Web账号/调度接口。

**方案**
- 新增纯本地查询服务（建议 `pilotstd/manager/facade/_announcement_admin.py` 或 `pilotstd/announce/local_query.py`，由 `StandardManager` 暴露；不向已有接近上限的 announce_service 堆逻辑）：`list_local_announcements(keyword,source,status,date_from/date_to,page,page_size)` 从 `announcements` 头表查，按 `updated_at DESC,publish_date DESC,id DESC` 稳定分页；每条聚合 `COUNT(announcement_record)`（优先 `announcement_id`，旧行用 source_site+TRIM(announce_no) 兼容核验）与有效解析状态。
- 有效状态沿用 Web `resolve_parse_status`: 有明细→completed；无明细且parse_status=failed→failed；其余pending（或直接展示库里 raw parse_status + 有效状态两列，避免误解）。
- 搜索先支持公告号（TRIM）/标题 LIKE 参数化；若需标准名/正文 FTS，复用 `announcement_search_fts`（当前索引 announcement_record，不假定它索引标题）。来源显示 `announcement_gb/hb/db` 的本地化名；筛选来源、解析状态、发布日期范围。
- UI：新 Win 公告管理面（建议非模态 Dialog / `ui/pages/announcements/` 模型页，工具菜单入口；与现有主查询表隔离），表格列：收藏星标、发布日期、公告号、标题、来源、明细数、解析状态、抓取时间；顶部搜索/筛选/刷新/手动抓取（复用现有对话框）、失败明细页签(WG-04)。空库显示“本机尚无公告数据”，不自动抓；A关闭仍可只读查看/收藏已存数据，但抓取/解析操作禁用并提示。
- 单端/双端一致：列表永远只读本机库，B Web开关/Web可达性不影响它；不同机器各自本地库不跨端同步。

**验收**：构造含正常/0明细pending/parse failed/多来源同announce_no的副本库：筛选分页/计数正确、空库不崩、未抓过不自动抓；A/B四组合下列表取数不变；不改查询/下载主流程；真机打开本地列表/筛选/空态截图。

## 2. WG-02 公告详情（解析状态 / 重解析）

**核实**
- `announcements.parse_status` 写入点：`pilotstd/announcement/_persist.py:32,53` 完成置 completed；`docker/api/_announce_detail_parse.py` `_mark_parse_failed` 侧置 failed；`crawler_service.py:237` reparse后置completed。展示用 `resolve_parse_status`（有记录=completed，否则failed仅库failed）。`fetch_failures`没有announce_no/pid，**无法可靠把某条失败行绑定到某个公告**，失败原因只能显示“查看失败明细”，不编造归属。
- 本地已有 `AnnounceCrawler.reparse_from_source(announce_no,source_site)`（`pilotstd/announce/crawler_service.py:149-241`）：重新从来源抓/解析；替换前导出旧记录+审计，清理旧记录但保留被收藏/提醒引用的行；置parse_status completed；返回`{status:'reparsed',announce_no,records}`；**同步阻塞**，必须放后台worker。
- 附件“触发解析”实现只在Docker `docker/api/_announce_detail_parse.py`（BackgroundTasks、下载附件→解析→写record/失败fetch_failures），无Win本地facade入口。不能直接import docker。方案：先抽纯共享内核到 `pilotstd/announce/attachment_parse.py`（保留现有导出/审计/审计失败不替换/写reason_code行为），Docker包装原行为不变+回归；Win worker复用。若用户只批准查看状态+reparse，可把“解析附件”列为后续但WG-02验收应覆盖pending/failed可执行解析再完成。

**方案**
- 详情按复合身份`(source_site,announce_no)`（同号多来源必须列出来源选择），不用裸id缓存跨刷新。头信息：announce_no/title/source/publish_date/source_url/attachment_url/parse_status/updated_at；明细 `announcement_record` 分页表（标准号/名称/状态/发布/实施/废止/替代/parser_engine/confidence）；原文/附件用只读摘要，链接仅http/https交给系统浏览器，不任意执行。
- 状态流转：pending→解析中(worker运行态仅UI，不伪写DB)→completed/failed；reparse→运行中禁用同公告按钮→worker结束重新查询DB，成功刷新记录+completed，失败保留旧记录并展示错误，状态以DB为准。失败原因：本公告failed显示附件/抓取失败提示，具体失败列表在WG-04按时间/source/代码展示，不硬归因。
- 新 `pilotstd/ui/runtime/announcement_tasks.py`（QThread worker/统一租约）：解析单公告、reparse单公告共用单飞，与手动/后台抓取互斥（扩展现有 `announcement_auto._RUN_LOCK` 语义为进程级公告写锁）；运行中可取消则协作stop，不可强杀阻塞网络；退出停。Docker Web现有BackgroundTasks/行为不改。
- 解析/重解析成功会改本地公告数据：刷新WG-01列表、WG-04明细、统计；WG-03收藏按标准号保持，不因record重建消失。无schema变更（解析失败仍写现有fetch_failures；若想按公告查看失败原因需加announce_no字段属schema变更→本轮不提/须另报）。

**验收**：副本库pending时只读状态；点解析（mock下载/解析）→worker→completed且记录/matched更新；失败→failed+reason_code落fetch_failures旧记录/旧数据按既有保留；reparse成功旧记录导出审计/新记录completed/收藏不丢；并发点击不双跑；A关禁用解析reparse；真机截图/日志。

## 3. WG-03 收藏（本地）— GUI-04 并入，不再作能力边界

**现状**：`git grep -i favorite -- pilotstd/ui`无入口；Web有账号表`user_favorites(user_id,record_id,...)`/`favorite_downloads(user_id,favorite_id,record_id,...)`，属于Web账号+下载链，Win无账号不得复用/写入/同步。reparse替换会删除/保留被旧收藏引用行，新本地收藏必须不依赖易失record_id。

**推荐存储（需批准 schema 后才能做）**：**收藏标准号（稳定业务键），不把record_id当主键/外键**。公告重解析会重建record且同标准号可能跨多条公告/来源；存record_id会让收藏随重建失效。新本地表（示例，最终名审批时定）`win_announcement_favorites`：

- `standard_number TEXT PRIMARY KEY NOT NULL`（标准号规范化与announcement_record.standard_number同口径；空格/大小写清洗统一工具，不按来源拆——本地收藏一个标准一份）
- `std_name TEXT NOT NULL DEFAULT ''`、`source_site TEXT NOT NULL DEFAULT ''`、`announcement_no TEXT NOT NULL DEFAULT ''`（最近看到的展示快照）
- `last_record_id INTEGER`（可空、**仅诊断快照非FK**，记录消失不清收藏）
- `created_at TEXT NOT NULL`、`updated_at TEXT NOT NULL`

无user_id、无Web同步、不写user_favorites/favorite_downloads。新增表要新迁移/提升CURRENT_SCHEMA_VERSION并备份/回滚测试，属schema变更：**先审此设计再动**。若用户更想“精确收藏某条公告记录”，备选为复合`(source_site,announce_no,standard_number,row_index)`业务键+快照，不存裸record_id；代价是同标准多条重复收藏，不推荐。

**方案/边界**：只允许收藏standard_number非空的行（pending/failed空号按钮禁用说明）；收藏/取消幂等，详情/列表星标同步；按标准号解析到当前最新announcement_record展示，若公告已下架/无记录仍保留收藏并标“当前公告无此标准”，可取消。可增加“仅看收藏”筛选属于WG-03验收。无通知/自动下载副作用（本批仅本地收藏）。

**验收**：收藏→重启仍在；同标准reparse/重建record后仍收藏且指向新记录；重复收藏幂等；取消/空号边界；纯本地无user_id不写Web表；schema迁移升级/回滚/副本验证；真机星标与列表筛选截图。

## 4. WG-04 公告抓取/解析失败明细 — 旧边界将废止

**已核实** `fetch_failures`真实字段：`id,task_type,source_site,since_date,error_message,retry_count,last_retry_at,resolved,created_at,reason_code`。
- 写入口：`AnnouncePersistence.record_failure(source_site,error_msg,reason_code)`（`pilotstd/announce/persistence.py:80`）INSERT `task_type='scheduled'`（手动/Win也经此，真实task_type值未细分）、`source_site`、`error_message`、`reason_code`（缺省classify_error network/auth/timeout/data_missing/permission/unknown）；`since_date=''`、retry_count默认0、resolved默认NULL按未解决。调用：定时/手动crawler `check_all/check_filtered`、Win `announce_stream`失败；成功后`resolve_site_failures(source_site)`标记该站点非attachment_*失败为resolved。
- 附件解析失败：Docker `_announce_detail_parse._record_parse_failure`写 `task_type='attachment_parse'`, `source_site`, `reason_code in attachment_download_failed|attachment_parse_empty|attachment_parse_failed|attachment_export_failed`，这些attachment_*不会被站点抓取成功核销；Win若WG02接入共享解析内核同样落此表。
- 读侧已有 `AnnouncePersistence.list_failures(limit≤100,unresolved_only)`/`failure_counts`，`AnnounceService.get_fetch_failures`返回 total/unresolved/items；`resolve_fetch_failure(id)`标记已解决。
- 关键限制：表无announce_no/pid/标准号，所以失败只能按全局/来源/task_type/reason_code/时间展示，不能宣称为某公告的精确失败原因；需要精确关联时应另报schema变更，本轮不擅加。

**方案**：新本地查询（可按 task_type/source_site/reason_code/unresolved时间筛选+分页；复用service但limit目前≤100需本地扩展分页查询）与UI失败明细页签（WG-01内或入口角标）：列时间、来源、任务类型(抓取/附件解析)、原因码及三语标签、错误消息截断可复制、重试次数、最近重试、已解决/未解决；默认未解决可切全部；提供刷新/按id“标记已解决”（确认，不改原失败行仅resolved=1）；不做自动重试/调度，不搬Web管理操作。保留旧记录不删除。

**边界文档改动（实施时）**：`docs/onboarding/08-known-boundaries.md:1807-1812`“逐条明细以Web公告页/DB为准——系统不做Win端失败明细列表”改为由Win WG-04提供只读明细入口，旧表述归档；`docs/audits/2026-12-19-win-pending-issues.md`GUI-04旧边界同步标并入WG-03；架构/模块文档+审计页/台账回写。

**验收**：副本库手工插/真实触发 network/timeout/attachment_parse失败，未解决/全部筛选计数正确、三语原因码显示、error不丢换行截断提示、resolve后角标下降；无记录空态；不显示其他源失败为当前公告；真机截图。

## 5. OBS-08 强制改密（Web安全小包）核实与方案

**核实**
- `docker/users.py:127`初始化弱口令/已存在弱口令检测置`must_change_password=1`；`docker/auth.py:375,382`登录返回`must_change_password`。`change_password`（users.py:248-278）验证旧密码+新密码策略后写库并`clear_must_change_password(username)`归0且`SessionStore.remove_by_user`撤销全部会话。
- `docker/api/users.py:155-214` PUT `/api/users/password`已要求登录，校验old/new并调用change_password；错误旧密码400。
- `docker/auth_middleware.py`会话认证后只做角色/写权限/审计，**未检查flag**；`AuthMeResponse`（auth.py:53附近）只有id/username/role无must_change；`web/src/views/LoginView.vue:43-51`只存loggedIn/user/role然后router.push('/')，`App.vue:31` route!=/login直接布局；无强制改密页。因此任意旧会话/直接API目前可继续访问。flag=0正常用户当前无影响。

**方案**
1. 后端中心拦截（权威）：扩展`AuthMiddleware`在session认证拿到user_id后查询users.must_change_password（DB为准，不信任旧JWT/客户端）。flag=1时仅放行必要自助路径：`PUT /api/users/password`、`POST /api/logout`、`GET /api/auth/me`（建议给me返回must_change_password供刷新）；其余受保护/api（含GET设置、查询、文件、通知、所有管理接口）返回403统一JSON `{code:"password_change_required",message_key:"auth.password_change_required",detail:<t>}`，写审计可选`PASSWORD_CHANGE_REQUIRED`；`/api/login`等公开白名单登录本身不受；API key非账号会话不套flag；flag0走原路径零行为变化。`/api/auth/me`补flag字段（从DB读，不泄漏密码）。`/api/users/password`成功已有clear+撤会话不需新接口。
2. 前端双保险：store新增`mustChangePassword`，登录响应写入；`/api/auth/me`刷新；router全局beforeEach+App.vue布局条件：flag1只允许`/change-password`（登录页除外），访问其他路由重定向；新增强制改密页（旧密码/新密码/确认，复用`passwordPolicy`同后端规则+三语错误，不提供“稍后/跳过/进入主界面”；可退出登录）。Http响应拦截遇到403 code=password_change_required也置flag并重定向（旧会话/直接深链双保险）。成功后由于后端已撤销全部会话，清store/跳登录页并提示“密码已修改，请用新密码重新登录”；新登录flag=0才进主界面。不能仅隐藏菜单/路由。
3. 三语：新增强制改密标题/说明/按钮/成功提示/错误key（后端message_key文案走既有i18n）。
4. 测试计划（先红）：后端flag1弱口令登录→get must_change=true；带该会话GET正常受保护接口/写接口均403 code，password/logout/auth/me允许；PUT weak新密码仍400策略；成功改密DB flag0、旧会话失效；新密码登录must_change=false并正常访问；flag0普通用户/管理员无回归；API key不受误伤。前端Vitest：login weak→store flag true→router推forced页不推/；直接访问/settings重定向；mock403拦截重定向；修改成功调用API→clearUser→login提示；强制页无跳过入口、密码规则同后端、三语；普通用户不重定向。真机/浏览器端到端截图或请求日志验证弱密码登录强制页，改后重登主界面。
5. 不改schema；只改Docker auth middleware/auth me/users检查（后端读现有列）+Web store/router/App/LoginView/新页/locales/测试+文档台账OBS-08转已修。

## 6. 建议实施顺序（待批）

先批1数据层只读/纯查询+测试：WG-01本地列表→WG-02详情状态（先复用已有DB状态；共享解析内核评估后写清影响）→WG-03（待schema批准后）→WG-04失败明细。OBS-08独立小包可与批1并行但先做后端中间件红测→前端强制流。每步先失败测试，最小改，分PR同步收口；全部后新exe一次真机验收，再批2。**当前未改任何业务源码/schema。**
