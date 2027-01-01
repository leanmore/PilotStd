# 公告解析入库流程

## 流程概览

| 阶段 | 输入 | 处理 | 输出 |
|------|------|------|------|
| 采集 | 原始公告文件（PDF/DOCX） | 文件监控服务检测新文件 | 文件路径入队 |
| 解析 | 文件路径 | Parser 提取正文、元数据 | 结构化数据 |
| 清洗 | 结构化数据 | Service 层状态机处理 | 清洗后数据 |
| 入库 | 清洗后数据 | 写入 SQLite | announcement_record 记录 |

## 状态机流转

| 当前状态 | 触发事件 | 目标状态 | 说明 |
|----------|----------|----------|------|
| pending | 文件检测 | parsing | 开始解析 |
| parsing | 解析成功 | parsed | 正文提取完成 |
| parsing | 解析失败 | failed | 记录错误日志 |
| parsed | 清洗完成 | cleaned | Service 层处理完毕 |
| failed | 重试 | parsing | 重新解析 |

## 关键字段规范

| 字段 | 类型 | 说明 |
|------|------|------|
| source_type | TEXT | 来源标识，映射表见 `announcement-sources.md` |
| parse_status | TEXT | pending / parsing / parsed / cleaned / failed |
| row_index | INTEGER | 原始文件中的行号索引 |
| created_at | TEXT | ISO 8601 格式 |
| updated_at | TEXT | ISO 8601 格式，每次更新自动刷新 |

## 约束

- Parser 层只做正文提取，禁止包含业务逻辑
- **熔断器配置读取的失败可见性（2026-10-17，体检 D-8 第 7 批）**：`announcement/_circuit_breaker.py::_durations` 读配置失败原 `pass` 并静默回退默认冻结档位；现记 debug。契约由 `tests/test_silent_error_observability_batch7.py` 锁定。
- **OCR 线程优先级失败可见性（2026-10-17，体检 D-8 第 11 批）**：`ocr/_pdf_utils._set_thread_priority_idle` 在 `SetThreadPriority` 不可用时原 `pass`；现记 debug。契约由 `tests/test_silent_error_observability_batch11.py` 锁定。
- 清洗逻辑统一在 Service 层的状态机中完成
- 日期字段必须使用 ISO 8601 格式，禁止使用其他格式
- 附件正文解析失败（含 `.doc`/OLE2 这类 python-docx 不支持的格式）记为 **WARNING 日志**并返回空正文；此前为 DEBUG 级，正文为空时**无任何可见痕迹**（R15 修复）。引入 antiword/textract 解析器一事仍登记在台账观察项
- 缓存行的状态判定（`现行` / `即将实施` / `被代替`，见 `pilotstd/announcement/matcher.py`）自 **R14-4b（#32-B，2026-10-01）** 起统一引用权威字典 `pilotstd/core/status.py` 的 `Status.*.value`（取代原中文字面量），取值与判定优先级不变

## 增量 checkpoint 与失败回退（2026-10-18）

定时抓取（`auto_announce`）按适配器维护 `fetch_checkpoint.last_notice_date`，每次只拉取该日期之后的公告。
历史缺陷：单条公告详情抓取失败时，失败项被跳过但 checkpoint 仍推进到本批最大日期，导致失败的公告
**永久不会重抓**。2026-08 个别公告漏抓即由此产生（典型日志：`公告详情获取失败`）。

现行为：适配器记录本轮详情失败公告的发布日期；`engine._check_one_adapter` 若发现有失败，
把 checkpoint 回退到**最早失败日期的前一天**并标记 `checkpoint_force`，`write_checkpoint` 允许
强制回退；下一轮会重新包含失败项。无失败时仍按本批最大日期前进。

回归测试：`tests/test_announcement_checkpoint_regression.py`（4 例：失败回退、无失败前进、
强制回退、详情失败记录日期）。历史漏抓恢复方式：手动按 `since_date` 补抓，它走
`check_announcements_filtered`，不写 checkpoint。

> 兼容性：失败列表只接受字符串日期（测试替身/MagicMock 的未知属性按无失败处理），避免门禁/单测替身被误判为失败。

## 抓取失败历史读侧（2026-11-09，P1-03）

`fetch_failures` 此前只有写入（`crawler_service` 单站抓取异常 → `persistence.record_failure`），没有读取方。即时失败已由通知覆盖（`announcement_fetch_failed` / `announce_fetch_summary`），但“失败历史、是否恢复、哪个站点反复失败”没有出口。

现读侧：

- `AnnouncePersistence.list_failures(limit, unresolved_only)` / `failure_counts()` / `resolve_failure(id)`；
- `AnnounceService.get_fetch_failures()` 聚合 `total/unresolved/items`；
- `GET /api/announce/fetch-failures?limit=&unresolved_only=`（登录用户可读，只读诊断）；
- `AnnounceView` 在统计卡下方显示“抓取失败：N 条未解决 / 共 M 条”与最近 5 条（站点/错误/时间）。

回归：`tests/announce/test_persistence.py::TestFailureLog`（列表/过滤/计数/解决）、`tests/test_api_announce_fetch_failures.py`（端点/参数透传）、`web/src/views/AnnounceView.test.ts`（失败面板）。

## 抓取失败三路径统一 + 原因码（2026-12-09，半套机制 B1，schema 86）

此前手动抓取（`check_filtered`）失败只写 `data/announce_failures.json`，不进 `fetch_failures`；
Win 流式抓取（`announce_stream`）失败只留在内存/弹窗；两条路径都没有原因码，Web 失败面板
只能看到“定时抓取”的失败。B1 统一为：

| 路径 | 失败出口 | 成功出口 |
|---|---|---|
| 定时 `check_all` | `record_failure(source, msg, reason_code)` | `write_checkpoint` + `resolve_site_failures` |
| 手动 `check_filtered` | 同上（新增） | `resolve_site_failures`（不写 checkpoint） |
| Win `announce_stream` | 同上（新增） | `write_checkpoint` + `resolve_site_failures`（新增） |

- `fetch_failures.reason_code` / `fetch_task.reason_code` / `batch_state.reason_code` 由 v86 迁移补列；
  历史行保持空串（“历史不可归类”），读取端回退按 `error_message` 分类。
- `fetch_task` 运行中超过 `announcement.fetch_timeout_minutes`（默认 60）在 `get_task_status()`
  读侧收敛为 `failed + timeout`；服务重启由 `docker/app.py` 置 `failed + interrupted`。
- Web `AnnounceView` 失败面板显示原因标签（复用 `monitor_tasks.run_reason.*` 三语键）；
  Win 弹窗显示失败条数 + 原因标签，不再写 JSON 文件。
- 回归：`tests/test_half_mechanism_b1_announce.py`（5 例）、
  `tests/gui/test_half_mechanism_b1_win.py`（守卫超时）、
  `tests/test_api_announce_fetch_failures.py`（端点新增 `reason_code` 字段）。

## 标准号解析：全角连接符与多段分册号（2026-10-18 实测）

HB 公告 `2026年第7号（总第315号）` 源站 `STD_COUNT=674`，部署库仅 668 条；差集为：
`SJ/T 11460.6.1-2025`、`SJ/T 11460.6.2-2025`、`SJ/T 11461.4.1-2025`、
`SJ/T 12089.1.1-2025`、`DY/Z 14.3-2026`、`DY/Z 14.5-2026`。

根因：`STD_CODE_PATTERN` 的分册号只允许一个 `.部分号`，且未归一化源站的全角连接符
（`－`/`／`/`？`）；这些行在 `parse_html_table` 的 `STD_CODE_PATTERN.match` 处被整行跳过。
修复：解析前统一归一化全角连接符；分册号改为 `(?:.\d+)*`；允许代号与顺序号之间出现 `/`。
回归：`tests/test_announcement_parser.py::TestFullwidthStandardCodes`。

**同类缺口仍在**：对 2026 年 HB 全量源站复核，10 月 588/554、4 月 286/263 等公告仍有
未解析行（不同表格结构/空编号），属后续 D-13 类系统补测范围；本次先修可复现的 6 条。

> 展示层保留源站原始标准号写法（全角/半角混排），`_normalize_code_text` 仅用于正则匹配与去重键；黄金样本 `002_hb_2026_07` 已按 674 条更新。

## 2026-09/10 缺口复核（2026-10-18）

GB/DB/HB 公告头完整；详情记录缺口为 DB 9月第8号 18 条、HB 9月第8号 7 条、HB 10月第9号 34 条（GB 第42号为附件型，去重后与部署一致）。
根因均为标准号前缀/连接符变体：`DB52T`、`DB11/ `、`NB/SH/T`、`SJ/T-`、`HG/T … 一 …`、`QB T`、多段分册号、全角 `－/／/？`。解析器已泛化前缀与归一化；完整清单见 `docs/records/2026-10-18-announcement-gap-audit.md`。

## 单条公告强制重解析（2026-10-18）

历史缺口修复入口：`POST /api/announcements/{announce_no}/reparse`。
与 `/parse` 的差异：`/parse` 只处理附件且要求 `attachment_url`；`reparse` 对 HTML/附件型都通过适配器
重新取详情，先解析成功再删除旧 `announcement_record` 并重建，避免解析失败先丢数据。
服务实现：`pilotstd.announce.crawler_service.AnnounceCrawler.reparse_from_source`。

## 公告号前导空格（2026-10-18 实测）

源站 GB 第36/37/38号的 `CODE` 带**前导空格**（`' 2026年第36号'`）。入库未 strip 时：
- `/api/announce/results` 能列出，但前端按 `announce_no` 请求详情会 404；
- 表现为“国家标准公告缺少第36、37、38号”。

修复：`_fetch_list` 对 `PID/CODE/TITLE/NOTICE_DATE` 统一 `strip()`；详情/记录/状态查询
改用 `TRIM(announce_no)=?` 兼容历史脏数据；列表查询返回 `TRIM(announce_no) AS announce_no`。
回归：`tests/test_announcement_base_full.py::TestFetchList::test_strips_whitespace_around_code`。

> 2026-10-20：公告行提取改用 `core.std_utils.STD_CODE_TOKEN_PATTERN`，与 `parse_std_number` 共用同一 token 语法/归一化；跨层不变量测试保证“提取出的号必能被语义解析”，避免再次出现提取成功、matcher 拒绝的静默丢记录。

> 2026-10-21（P2 防漏）：BaseAnnounceCrawler._warn_if_count_mismatch 在源站 STD_COUNT 与解析条目数不一致时记 WARNING（含 diff），非法 STD_COUNT 也告警；不再静默跳过。

> 2026-10-21（P2 入库对账）：GET /api/announce/reconcile 返回 standard_count 与实际记录数不一致的公告（declared/actual/diff），实现见 pilotstd.announcement.reconcile；用于部署后巡检，不自动改数据。

> 2026-10-21：解析器新增**国家标准样品编号**语法（`04-2809-F01-2025`、`GSB 03-4369-2025`），并处理 PDF 将 `04-2162-F01-` 与年份拆行的情形；旧逻辑会截成 `F01-2025`，把不同样品合并。

> 2026-10-21：GB 公告表格新增识别“国家标准外文名称 / 语种”列；`announcement_record` 增加 `language`/`foreign_name`，唯一键改为 `(source_site,pid,standard_number,language)`，同一标准号的不同语种分行保留（v70 迁移）。

> 2026-10-21：公告列表查询改为 nnouncement_record UNION ALL announcements 并按公告号去重；有公告头但 0 条记录的公告也会显示（计数为空），避免漏抓公告在刷新后消失。

> 2026-10-21：识别**修改单公告**（标题含“修改单”）。此类公告的附件是修改内容表格，不是标准清单；解析器只从标题提取被修改标准（如 `GB/T 2260-2007`），不再把附件表格当标准列表。

> 2026-10-22：新增 **本地 CPU OCR**（`rapidocr-onnxruntime` + `pypdfium2`，扫描版 PDF 用）。设置页 `OCR → 本地 CPU` 可切换；Docker 镜像内置运行库，模型随 wheel 提供；单公告逐页串行，线程数由 compose 的 `OMP_NUM_THREADS=1` 限制。

> 2026-10-22：OCR 设置改为两项——`云端优先`（空值，先云后本地）、`本地（CPU）优先`（`local`，先本地后云）；`FallbackOcrProvider` 在文本为空时回退，整份 PDF 一次调用，避免逐页重复云端调度。

> 2026-10-22 补充：OCR 主备由 FallbackOcrProvider 实现；云端优先/本地优先在整份 PDF 级别回退，单页失败不会重复云端调度。

> 2026-10-21：GB 公告表格新增识别“国家标准外文名称 / 语种”列；`announcement_record` 增加 `language`/`foreign_name`，唯一键改为 `(source_site,pid,standard_number,language)`，同一标准号的不同语种分行保留（v70 迁移）。

> 2026-10-22：PDF 文本表新增语种提示提取（英文/俄文/德文/法文/日文/老挝文等）；2019 年第 11 号 141 条外文版按 `(标准号, 语种)` 入库。

> 2026-10-22：新增源站标准号纠错维护列表 `pilotstd/announcement/data/source_code_corrections.json`（可用 `PILOTSTD_CODE_CORRECTIONS` 指向外部 JSON 覆盖）；仅对指定公告+精确名称生效：视频中物品图像→GA/T 1018-2013，裂头蚴病的诊断→WS 438-2013。

> 2026-10-22：内置维护列表 pilotstd/announcement/data/source_code_corrections.json 纳入版本控制（.gitignore 例外），不再依赖运行时文件。

> 2026-10-22：reparse 清理范围从 (pid, source_site) 扩展为 (source_site, announce_no)，清掉源站 PID 变更留下的旧 pid 残留，避免新旧记录并存导致 reconcile 偏差。

> 2026-10-23：Windows 本地 OCR 模型由设置页从 RapidOCR 官方 wheel 下载并 SHA256 校验，安装到 models/ocr。
>
> **2026-12-23 修复（v0.281.0 Win 已发布缺陷）**：v0.281.0 的 `desktop/requirements-win.txt` 只有根 requirements/PyQt6/responses，`PilotStd.spec` 只收集 ddddocr；虽然设置页能把模型 wheel 解到 `models/ocr/rapidocr/1.2.3`，但运行时 `announcement/ocr/_create_local` 的 `find_spec("rapidocr_onnxruntime")`/`find_spec("pypdfium2")` 失败并 **warning 后返回 None**，Win 本地 OCR 永远不可用（仅云端）。修复：`desktop/requirements-win.txt` 补 `rapidocr-onnxruntime==1.2.3`、`pypdfium2==5.14.0`（与 Docker 同版本）；`desktop/PilotStd.spec` 对 `rapidocr_onnxruntime`/`pypdfium2`/`onnxruntime` 做 `collect_all` 并并入 datas/binaries/hiddenimports，缺依赖构建期 FATAL；`tests/test_win_ocr_packaging.py` 锁版本/打包回归。已用新 exe 真实公告域扫描 PDF 重测（证据 `docs/audits/evidence/2026-12-23-win-local-ocr/`）。

> 2026-10-23：DB 公告附件增加 dbba downloadRnAtt 链接识别；.doc 按 UTF-16 文本提取；附件行数多于网页表格时以附件为主，2014年第4号地方标准由52行补齐为223行。

> 2026-10-23：混合型公告（网页表格+附件）改为实际解析附件，附件行数多于网页时以附件为准；DB 2014年第4号 52→223。

> 2026-10-24：文本表格过滤“代替标准号”列产生的日期残片；DB 2014 第4号从 223 行收敛为 215 条标准。

> **2026-11-02 去重修正**：标准号破折号 -/—/－ 与名称尾部日期/行号统一后生成去重键；修复 2026 年第 45 号公告 21 项被 HTML+附件解析成 42 项。存量重复行需单独清理。


> **2026-11-02 名称清洗**：_clean_std_name 去掉名称尾部日期/行号与控制字符；已清理 2026 年第 45 号存量 42→21 行。

> **2026-11-03 入库口径统一（v72）**：标准号归一化收敛为**唯一实现**
> `pilotstd/core/std_utils.py::normalize_std_code`（覆盖 `- — － – − ‑ ﹣`、软连字符、
> 零宽字符、连接符两侧空格），网页解析、附件解析、合并、去重、入库唯一键五处共用；
> `normalize_std_code_text` 保留为**长度保持**的字符级版本（解析器要用匹配下标回切原文，
> 任何压缩空白都会截断标准号）。
> **去重规则改为全字段 100% 一致**：先对标准号、名称、代替标准号、发布日期、实施日期、
> 作废日期、语种、外文名、备案号、主管部门逐字段归一化，再整体比对；**任一字段不同即保留**
> （旧实现用「标准号 + 名称前20字」做键，会把同年号但日期/代替号不同的两条误合并）。
> 合并阶段判「附件条目是否已存在」也用归一化后的标准号，合并完成后再跑一次全字段去重。
> 计数补全：`_dedupe_full_fields` 记 `dedupe: 42 -> 21 (dropped 21)`；`_bulk_insert_records` 用
> `rowcount` 记 `announcement_record 入库: inserted=N duplicates=M`。
> 存量迁移 **v72** 只做「可安全归一化」的改写：归一化后撞键且**全字段相同**才删重复，
> 字段有差异则**保留两行并记 WARNING**（去重不得掩盖解析差异），最后按公告重算
> `standard_count`。2026年第45号实测：reparse 后 `records=21`、`standard_count=21`、
> `/api/announce/reconcile` 返回 `items=[]`；2026年第30号实测 **509 条**（508 标准 + 1 修改单，
> 第 508 条 `GB/T 48012.2-2026`）。真实样本回归：`tests/test_announcement_real_samples.py`
> （fixtures `announcement_gb_2026_{45,30}.html`）。
>
> **同批修两个解析缺陷（2026-11-03 实测）**：
> ① `_is_amendment` 原来只判断标题是否含「修改单」，而 30 号标题是「…等 508 项推荐性国家标准和
> 1 项推荐性国家标准修改单的公告」→ 整份公告被当修改单、`_parse_amendment` 抠不出标准号 →
> **reparse 返回 0 条（HTTP 400）**。现改为：标题出现「N 项…标准 / N 项…修改单」批量计数即走正常清单解析。
> ② 附件把「代替标准号」列末字挤进名称列（`部 2026-11-01  249`），残留 1 条假标准（509→510）；
> `_METADATA_DATE_PREFIX` 由「行首日期」放宽为「名称开头 0~3 字符内出现日期」。
> 部署后自检：reparse 30 号应返回 `records=509`，且 `standard_count=509`。
>
> **2026-11-03 reparse 外键修复**：单条公告重解析原实现是「先 DELETE 该公告全部记录再插入」，
> 若这些记录被 `user_favorites.record_id` / `favorite_downloads.record_id` /
> `date_reminder_log.record_id` 引用，DELETE 直接触发
> `sqlite3.IntegrityError: FOREIGN KEY constraint failed`（线上 reparse 30 号实测 500）。
> 现改为：**先按唯一键原地 upsert**（`ON CONFLICT(source_site,pid,standard_number,language) DO UPDATE`，
> 保留 row id，收藏引用不断）→ 再清理本次未解析出来的旧行；**被引用的旧行保留并记 WARNING**，
> 绝不制造悬空外键。契约：`tests/test_reparse_cleanup.py`（含「收藏引用时 id 不变、名称已更新」）。


> **2026-11-04 交叉比对修复（D4-1 / D4-2）**：`matcher._parse_std_code` 改用
> `parse_std_number().raw_code`（带斜杠形态 `GB/T`），并让 `_find_in_file_index` 用
> `REPLACE(logical_code,'/','')` 做 **`GB/T` ↔ `GBT` 双向兼容**；同号多版本先按年代号精确匹配。
> 公告年代号大于本地文件年号时，按**公告自身年代号**写 `announcement_match` 行并标注
> `is_new_version=true` / `local_year` / `match_status=new_version`（“发现新版”），
> **不覆盖**旧版状态；公告更旧时直接跳过，避免回退覆盖。
> 修复前生产实测：含斜杠公告 201,499 条，`matched=1` 仅 1 条。契约：
> `tests/test_announcement_matcher_slash_code.py`（含 `GBT 1234-2020.pdf` 扫描入库后与
> `GB/T 1234-2020` 公告匹配的回归）。

> **2026-11-04 修改单隔离（D4-3）**：`matcher` 遇到 `std_name` 含“修改单”只写
> `announcement_record`，**不写** `announcement_match`——修改单与本体共用标准号，
> 写缓存会用修改单的实施日期覆盖本体状态。

> **2026-11-04 熔断通知（D4-4）**：`CircuitBreaker.record_failure` 触发冻结时，
> 通过 `pilotstd.core.notification.notify_system` 钩子发 `task_execution_failed`
> 系统通知（容器 `docker/app.py` 启动时注入 manager 的 `send_event`）。
> 无钩子（如单元测试/桌面端未接入）时静默降级，不影响抓取。

> **2026-11-04 审计补丁**：`replaced`（被代替）匹配改用**旧标准自身年代号**建缓存键
> （此前误用新公告年份，导致旧标准永远写不进“被代替”、并生成不存在的标准号）；
> 缓存键补上分部号（`GB/T 1234.1-2020`），与 `get_full_info` 的精确 JOIN 对齐；
> 同一公告的多条同号旧版只写一次“发现新版”行，避免计数虚高。

> **2026-11-04 缓存键代号归一**：`announcement_match.standard_number` 的代号统一用**公告解析出的规范写法**
> （`GB/T`），不再沿用 `file_index.logical_code` 的写法（历史行可能是 `GBT`）。否则按标准号查询
> （validity L1、前端）会漏掉“发现新版”行；被代替匹配仍用旧标准自身的代号与年代号。

> **2026-11-04 reparse 旧行清理补强**：除“本次未解析出的标准号”外，还要删除
> **本次未重写**的历史行（`fetched_at < 本次开始时间`）——历史解析缺 `language` 等字段会留下
> “同号不同唯一键”的残留，reconcile 会永久显示 declared≠actual（线上 2026年第8号：131 声明 / 216 实际）。
> 被收藏/下载/提醒引用的行仍保留并告警。契约：`tests/test_reparse_cleanup.py`。

> **2026-11-06 时间与 OCR 退避（阶段 6）**：公告记录 `fetched_at` 统一写 ISO 8601 带偏移量；
> OCR 统计文件写入遇到 Windows 占用时做 3 次短退避重试，避免统计丢失。

> **2026-11-09 公告解析失败可见化（U-3/U-4 批 2b）**：4 处 `debug` 升 `warning`——
> `_attachment_parser.parse_wps_text` / `_parse_pdf_text`（附件解析失败，文案带「WPS 解码 / PDF」区分）、
> `_raw_store._store_raw_content`（正文落盘失败，带 announce_no；事后仍可复核原文的前提是这条可见）、
> `parser._ocr_pdf`（PDF 页数检测失败后按 1 页继续，多页公告只 OCR 首页的风险不再静默）。
> 返回值契约不变（失败仍返回空串/不抛错）。

> **2026-11-19 注释语言规范化（G-012 [LANG] 收口）**：本目录注释里的英文普通词改为中文、
> 裸小写标识符加反引号；仅注释与 docstring 变更，AST 归一化比对无代码变化（全仓 504 行，见 27 #81）。

> **2026-12-15 WPS 废止日期（解析修复）**：新增 `pilotstd/announcement/_wps_fields.py`——日期按前置
> `废止/作废/废止日期/作废日期 → expiry_date`、`发布/批准 → publish_date`、`实施 → implementation_date`
> 归属，无修饰词才按位置兜底；`_clean_wps_name` 去掉“废止/作废 + 日期”尾巴与孤立的表格行号。
> `parse_text_table` 返回 `expiry_date`，后台附件写层 `_write_parsed_records` 不再硬编码为空；
> `parse_wps_text` 保留日期供表格解析、最终记录名称仍清理。回归：`tests/test_announcement_wps_expiry_20261215.py`
> 与夹具 `tests/fixtures/announcements/2026_49_wps_text.txt`（2026年第49号，expiry 2026-11-30）。
> 无解析结果的 `expiry_date` 写空串（与库内既有空串口径一致），不写 NULL。


## 原文与附件落盘（2026-11-20 起）

- 抓取到详情后，原始 HTML 写 `{data_dir}/announcements/{gb|hb|db}/{公告号}.html`；
  附件字节写同目录 `{公告号}{.pdf|.doc|...}`（未知后缀 `.bin`），路径同时写进记录的 `attachment_path`。
- 开关 `announcement.save_raw_files`（默认开）、目录 `announcement.raw_dir`（默认空 ⇒ data 卷内）。
- 归档失败只记 WARNING，不阻断解析；DB 里的 `announcements.raw_data`（正文）仍然是主查询口径。
- P2-26/V3-F05（2026-12-13）：附件落盘失败另写一条 `fetch_failures`，
  `reason_code=attachment_archive_failed`、`source_site=announcement_{gb|hb|db}`，
  `error_message` 含公告号、**相对**目标路径与脱敏异常；落库失败只 WARNING，不影响解析。
  该类记录不参与 `resolve_site_failures` 的“站点成功即核销”，因为站点抓取成功不代表附件落盘成功。

## 起始日期（`since_date`）语义

- 它是**抓取起点（含当日）**：列表按发布日期倒序翻页，遇到早于 `since_date` 的第一条即停止翻页，
  不是“抓完再过滤”。空串 = 翻完全部历史。
- Web 公告页默认「最近 7 天」（对齐 `announcement.lookback_days`）；清空日期 = 全量历史补抓，较慢。
- 定时任务读 `app_preferences.announce_since_date` 做**一次性**回填后清空；
  Web 端存的 `announce_since_date` 走 `user_preferences` 表，两者不是同一张表（已知差异，见 `27` #89）。

## 列表分页（2026-11-20 起）

- `GET /api/announce/results` 支持 `page`（默认 1）/`page_size`（默认 50，上限 200），返回 `total/page/page_size`；
  原实现固定 `LIMIT 100`，公告多的来源（GB 551 条）只能看到最近 100 条。
- 前端公告页用服务端分页：翻页/改每页条数都重新请求；统计卡片仍是全量统计。

## 历史原文/附件补抓

- `scripts/backfill_announce_archive.py`：遍历 `announcements` 表，逐条 `reparse` 触发重抓，使归档逻辑补写历史文件；
- 先 `--dry-run` 看数量，再 `--limit 20` 小批试，最后全量；断点续跑、可随时 Ctrl-C；
- 仅调用 admin 接口，不改库结构。

## 修改单公告的标题归一化（2026-11-21）

- 标题可能混用全角分隔符（`GB／T 27967－2011`）：解析前统一 `NFKC` 归一化，正则只写半角形式。
- 标题形如「…第N号修改单等M项国家标准修改单的公告」时，分类仍按清单公告处理，但**正文解析为空会回退到标题提取**，
  避免整份公告解析成 0 条。

## 附件解析失败必须留痕（2026-11-23，NEW-11）

`parse_attachment` 在文件类型未知时依次尝试 `parse_wps_text` / `_parse_pdf_text` /
`_parse_docx_text`。原实现 `except Exception: continue` —— **三种全失败也不留痕**，
只在末尾打一句「无法解析附件：未知格式」，看不到是哪个解析器、什么异常，
附件正文为空时无法定位。

**修法**：每个解析器失败记 `warning`（带 `parser.__name__` 与异常类型），
末尾汇总「已尝试 N 个解析器 + 失败详情」。

**守护**：G-050 已能识别 `except: continue`（见 `scripts/check_g_050_silent_errors.py`）。

## 公告抓取的 Session 生命周期（2026-11-23，NEW-37）

`BaseAnnounceCrawler._fetch_list` 原实现：
`session = self._http if self._http is not None else requests.Session()`
—— 当 `self._http` 为 None 时**每次调用都新建**一个 Session，
方法有多个 return/break 点，**都不关闭**。每抓一个公告源泄漏一个连接池。

修法：`try/finally` 包裹方法体 + `owns_session = self._http is None` 标志，
**只关自己创建的 Session** —— 外部注入的 `self._http` 是共享实例，
关闭它会破坏调用方的连接复用。

**守护**：`tests/test_resource_leaks.py` 里有两个用例分别验证
「自建关闭」与「注入不关闭」。

## 公告“已有文件”判活（0.274.9 / Q5，2026-12-10）

- `AnnouncementMatcher._find_in_file_index` 命中后先走 `classify_registration` 三分判活：
  路径存在+active=已有；路径存在+missing=复活仍算已有；路径不存在=标 missing、不算已有。
- 死账不再把公告标成 `matched`，否则公告永远不补文件；`find_by_hash` 只保留给移动修复，
  公告判重不使用。

## 批量落库事务（0.274.15，V2-01）

`pilotstd/announcement/_persist.py` 把 `announcement_record` 插入、`announcements.parse_status`
更新、`announcement_match` 缓存 upsert 包在同一事务；任一失败全回滚。

## 附件关联（0.274.17，P2-29）

附件落盘后 `announcements.attachment_url` 写 `data/announcements/<type>/<announce_no>.<ext>`
**相对路径**（`_raw_store.set_attachment_url`）；历史附件用
`pilotstd/announcement/attachment_backfill.py` 按 `announce_no` + 文件名回填，
输出 matched/unmatched/ambiguous，并在 apply 前把逐行 `id/announce_no/old/new/basis`
导出 JSON（路径写入审计 detail），**不移动/删除附件**。未完成关联前不得启用附件清理。
0.274.21 起同一套 `build_plan`/`apply_plan` 经维护 op `attachment_url_backfill` 暴露：
dry-run 返回 matched/unmatched/ambiguous 分布，apply 带令牌/备份/审计；`build_plan` 兼容只读
`sqlite3.Connection`（op 走 `data_repair.open_connection(write=False)`）。

## 重解析/stale 清理审计（0.274.15，V2-03/04）

`reparse_from_source` 写 `ANNOUNCEMENT_REPARSE`；删除 stale 行时写
`ANNOUNCEMENT_STALE_CLEANUP`（announce_no/source_site/removed/ids 前 100）。

## 删除前导出留痕（0.274.17，PR5）

两处 `announcement_record` 删除点——附件后台解析 `_parse_attachment_bg`、按源站重解析
`reparse_from_source` 的 stale 清理——删除前必须先把**将被删除的行**完整落盘到
`data/backfills/*.json`，再写审计 `ANNOUNCEMENT_REPLACE_EXPORT` /
`ANNOUNCEMENT_REPARSE_EXPORT`（count/range/reason/export_path）。

导出或审计任一失败 → **不执行删除**：重解析上抛错误；附件解析跳过本次替换，
并按 P2-30 记 `attachment_export_failed` 到 `fetch_failures` + `parse_status='failed'`。
因 `write_audit` 本身吞异常，写后还会回读审计行确认落库，避免「审计失败但删除照做」。
契约：`tests/test_announce_reparse_audit_027417.py`。

## 后台附件解析的 NOT NULL 与失败可见性（0.274.17，P2-30）

`_parse_attachment_bg`（`docker/api/_announce_detail_parse.py`）是 Web「解析附件」的后台任务。
修复前有两个断点：

1. `INSERT INTO announcement_record` 只写业务列，**遗漏 NOT NULL 的
   `source_site` / `pid` / `fetched_at`**（v70 schema 三者均无默认值）。真实库上
   删除旧行后才报 `NOT NULL constraint failed`，结果旧记录已删、新记录未写入。
   修复：INSERT 追加三列；`source_site`/`pid` 取公告自身值，`fetched_at` 与
   `updated_at` 同取本次解析时间。
2. 下载失败 / 解析 0 条 / 后台异常只写 `logger.error/warning`，既不写 `fetch_failures`
   也不改 `parse_status`，属静默失败（`pending` 无法区分“从未执行”与“失败”）。
   修复：统一走「ERROR 日志 + `fetch_failures` + `parse_status='failed'`」：

| 场景 | `fetch_failures.reason_code` |
|---|---|
| 附件下载为空/下载异常 | `attachment_download_failed` |
| 解析结果 0 条 | `attachment_parse_empty` |
| 解析/写库/回写状态异常 | `attachment_parse_failed` |
| 删除前导出/审计失败（跳过替换） | `attachment_export_failed` |

`fetch_failures.task_type='attachment_parse'`，`error_message` 带公告号、PID、脱敏 URL
与异常摘要；`announcements` 表无原因列，原因只以 `reason_code` 落在 `fetch_failures`。
两处落库各自兜底：任一写失败只降级为 ERROR 日志，另一处仍写（不静默）。
`resolve_site_failures` 按 `attachment_` 前缀豁免，站点抓取成功不会把附件链失败核销。

**成功回写**：`announcements` 由 `INSERT OR REPLACE` 改为
`ON CONFLICT(source_site,pid) DO UPDATE`——REPLACE 会换掉 `announcements.id`，
使刚写入的 `announcement_record.announcement_id` 指向旧 id，`/parse-status` 与
`/parse` 的“已解析”计数恒为 0（成功也显示 pending）。`/parse-status` 在无记录且
`parse_status='failed'` 时返回 `failed`，成功路径保持 `completed`。

契约：`tests/test_background_parse_p230_027417.py`。

## 2026-12-19 注释治理阶段 B B3 注释同步

- 公告/下载链路的96条A注释批次（仅补why注释，无行为变更）。仅补分支意图 why 注释（说明触发/正常不进入/代价）；未改逻辑、格式化或重排。

## WIN-ANN Win端使用层补充（2026-12-19）

- 采集 A（`announcement.enabled`）是独立本机开关：Win 后台启动一次+每小时，手动与后台共享租约单飞；`announcement.since_date` 默认空=不限，`announcement_stream` 普通增量取 `max(配置起始日, checkpoint.last_notice_date)`，设置改早经 `backfill=True` 仅回填一次幂等，改晚按新边界且不入库旧数据；手动对话框不再硬编码3个月前。
- 使用 B（`query.use_announcement_match`）只实时 HTTP `/api/announce/lookup`，不缓存；B缺url/密钥显示Web未配置不拦。00无公告数据实时站点；10只用本机（Web可达也不HTTP）；01 Web不可达/首次未配置无本机=实时站点；11 Web优先、Web未命中条目实时站点绝不读本机、中途UNAVAILABLE立即停剩余HTTP丢部分Web结果整批转本机、本机不可用则整批失败；A开从未抓过（announcement_match空）不算可用，不自动抓，本次实时站点。
- matcher cache_rows仍只写 announcement_match；Web结果仅内存QueryResult不落 standard_info_cache/announcement_match/announcement_record。

## WG-02 Win详情/reparse与附件触发解析边界（v0.277.0，补充指令调整）

- Win 必需件只有本地公告详情/有效解析状态/来源重解析：`pilotstd/announce/local_tasks.py:run_local_reparse` 直接复用已有 `AnnounceCrawler.reparse_from_source`（导出+审计+失败不替换旧记录），`announcement_management_worker.py` 后台线程+公告单飞租约。共享附件解析内核抽取不当前置，Win不提供附件触发解析按钮。
- 只读统计（不写库、不迁移；`mode=ro&immutable=1`）：D:\PilotStd\data\pilotstd.db schema v91、下载包 `C:\Users\王杨\Downloads\PilotStd\data\pilotstd.db`、工作树本地库 schema v92：announcements均为0、announcement_record均0；pending/failed且无明细且有附件=0。真实本地数据无该需求，按用户补充口径不做Win附件触发解析并记边界；Docker原后台流程/共享内核抽取保持原样不动。后续若真实数据增长再另开评估。

## WG-11 本机公告统计/对账（v0.280.0）
- `pilotstd/announce/local_stats.py:announcement_overview` 只读announcements/announcement_record：头数、记录数、matched、今日新增、来源分布、有效解析状态、最近更新时间；不SUM standard_count。
- `announcement_reconcile`复用`find_announcement_count_mismatches`声明/实际口径，额外返回checked_groups/unchecked_groups；无声明组绝不算对平或差异；不写库/不修复/无缓存。UI为公告管理第三tab。

## 法规合规 P2-A 收口：标准公告刷新同事务 bump 标准依据 generation（2026-12-23）

- `pilotstd/announcement/_persist.py::persist_batch` 在公告三写（`announcement_record` / `announcements.parse_status` / `announcement_match`）的同一 `BEGIN IMMEDIATE` 事务内调用 `standard_basis.bump_standard_basis_generation_on_conn`：公告刷新成功提交时 `legal_source_state(standard_basis).state_generation` 原子 +1；公告/缓存写失败回滚时 generation 一并不前进，避免“公告没刷新却让旧标准依据全失效”或“公告已刷新但旧结论仍按旧代放行”。
- 旧 `legal_witness_conclusion` 以 `based_on_generation` 落后于当前 generation 判 stale；标准依据提供器重算/新读后才恢复可用。`standard_basis` 仍为单一见证、不进入 drift_mode 三态。
- 测试：`tests/unit/legal/test_standard_announcement_bump_v64.py`（成功 bump + 旧见证 stale + 缓存写失败回滚）；公告既有回归 `tests/test_announcement_matcher_full.py` / `tests/test_announce_reparse_audit_027417.py` / `tests/announce` 通过。
- 边界：无 `connect()` 的测试替身走既有降级分支（不做事务 bump）；生产 `Database` 始终有 `connect()`。

## fetch_failures.created_at 显式 UTC 写入与历史修复（2027-01-02，GOV-12）

- 三个写入点（服务端 `persistence.record_failure`、Win `_raw_archive._record_attachment_failure`、Docker `_announce_detail_parse._record_parse_failure`）都显式写 `created_at = pilotstd.core.time_utils.iso_now_utc()`（秒级 `+00:00`），不再依赖 SQLite `CURRENT_TIMESTAMP` 的 UTC naive。
- 历史问题：v73 把 UTC naive 行按本机时区补偏移造成误标；`scripts/repair_fetch_failure_timestamps.py`（默认 dry-run；`--v73-offset` 显式确认；`--apply` 备份 + manifest；`--rollback` 精确恢复）已在副本库完成 apply+rollback（`tests/announce/test_fetch_failure_timestamps.py` 8 passed）；**生产未执行**，待窗口，见 `docs/ops/repair-fetch-failure-timestamps.md` 与台账 DEP-02。
- 读侧：Win 仍用 `format_datetime(..., assume_utc=True)`；Web 失败面板仍显示原始 `created_at`；修复后 `fetch_failures` 全部为显式 UTC，`ORDER BY created_at DESC, id DESC` 在统一格式下按时间排序。
