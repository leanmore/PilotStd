# 模块文档：扫描模块（Scan）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/scan/` |
| G-031 映射 | `pilotstd/scan/`（`parser/` 子包由 [parser.md](parser.md) 承载，本文件不重复要求） |
| 核心文件 | `scanner.py`、`parser/`、`watcher.py` |
| 总行数 | ~788（含 parser 子包） |
| 状态 | 活跃 |

## 模块职责

遍历文件系统目录，识别文件名中的标准编号，调用解析器提取结构化字段，输出可查询的标准条目列表。是 PilotStd 标准管理流水线的入口——"扫描 → 查询 → 下载 → 规范化 → 归档" 的第一步。

## 架构

```
pilotstd/scan/
├── scanner.py           — 文件扫描器，递归遍历目录
├── parser/              — 标准号解析器（详见 parser.md）
│   ├── __init__.py      — StandardParser 入口
│   ├── _core.py         — ParserCore 组合容器
│   ├── _exact.py        — 正则匹配引擎
│   ├── _foreign.py      — 国外标准后处理
│   └── ...              — 5 个 Handler + 常量定义
├── watcher.py           — 文件系统监听器（目录变更自动触发扫描）
├── edition_detect.py    — 版本/年代检测
├── filename_normalizer.py — 文件名规范化
└── lang_detect.py       — 语言检测
```

## 关键接口

| 文件 | 类/函数 | 说明 |
|------|---------|------|
| `scanner.py` | `scan_directory()` | 递归扫描目录，返回文件路径列表 |
| `scanner.py` | `FileScanner` | 扫描器主类，协调遍历→解析→去重 |
| `parser/__init__.py` | `StandardParser.parse()` | 文件名 → `ParsedStdInfo` |
| `watcher.py` | `FileWatcher` | 文件系统事件监听 |

## 扫描流程

```
用户选择目录
  → FileScanner.scan_directory() 递归遍历
  → 对每个文件调用 StandardParser.parse(filename)
  → 去重（同标准号不同文件）
  → 输出 ParsedStdInfo 列表
  → 传递给查询引擎进行在线查询
```

## 依赖关系

- `pilotstd/scan/parser/` — 标准号解析（核心依赖）
- `pilotstd.models.ParsedStdInfo` — 输出数据模型
- `pilotstd.core.file_index` — 文件索引（去重查询）
- `pilotstd.core.file_utils` — 文件操作工具

## 平台差异处理

`scanner.py` 的目录遍历异常处理中，Windows 特有的 `OSError.winerror`（错误码 206/123 表示路径过长）通过 `getattr(e, "winerror", 0)` 读取，非 Windows 平台安全降级（不访问不存在属性，直接抛出原始异常）——保证 Linux CI 静态检查（mypy G-038）与运行时行为均正常。

- **watcher 索引失败的可见性（2026-10-17，体检 D-8 第 11 批）**：`watcher.py` 在文件被锁定/已删除时对索引写入 `OSError` 原为 `pass`；现记 debug（`watcher index file failed`），监控链路不再无痕丢事件。**修正（同日）**：该日志不得引用 `file_hash`——哈希计算本身可能抛 `OSError`，此时变量未绑定会二次抛 `UnboundLocalError`（CI 实测）；改用 `path`。

## 相关文档

- [解析器模块](parser.md) — 标准号解析详细架构
- [UI 模块](ui.md) — 扫描触发入口（MainWindow）

> **2026-11-04 修改单标识（D1-2）**：扫描解析阶段把 `第N号修改单` 写入 `file_kind`，
> 归档文件名/索引名因此带上修改单后缀，供有效性检查排除（不随本体搬入“过期作废”）。

> **2026-11-04 归档 unparsed 计数（D1-1）**：`organize_files` 对无法解析的文件累计
> `unparsed` 并 `WARNING` 打印文件名（最多 10 个），不再静默丢弃；结果字典新增
> `unparsed` 字段，便于前端/日志定位命名不支持的输入。

> **2026-11-09 watcher 事件失败可见化（U-3/U-4 批 2b）**：`FileWatchHandler._handle_new_or_modified`
> 的兜底 `except` 由 `debug` 升 `warning`（文案带路径）——watcher 静默失败会让新文件不进索引、
> 归档链少文件且无人知晓；`OSError`（文件被锁/删除）分支仍保持 `debug`（属预期瞬态）。

## 注释语言规范化（2026-11-19）

- G-012 [LANG] 改为按词判定后，本模块注释里的英文普通词改为中文、裸标识符加反引号；
  仅注释与 docstring 变更，AST 比对无代码变化（全仓 504 行，见 27 日志 #81）。

## ASME BPVC 扫描侧识别口径扩展（2026-11-24，P1-7.1 B-5）

`scan/parser/_constants.py` 的 `_ASME_BPVC_RE` 扩展支持 `Section` / `Div(ision)` / `Part` / 册篇字母，
捕获组口径改为 **1=卷号、2=分册号、3=册篇字母、4=年份**；并加 `(?!\d)` 防止分册号吃掉年份前两位
（例：`BPVC.IX-2021` 曾被匹配为 div=20）。

`scan/parser/_exact_matcher.py` 同步取值并写入 `num_suffix`（`D` / `D.M`）。

**已知边界**：扫描侧 BPVC **无年份**写法（`Section VIII Div.1`、`II.D`）仍被 `validate_result` 拒绝
（属 G5 范围，本批未放开；**批次10 已放开，见下节**）。

回归：`tests/unit/scan/parser/test_bpvc_section_snapshot.py`；
缺口依据：`docs/plans/2026-11-24-p1-api-asme-gap.md` §2.2 / §4-G2。

## 解析器无年份/系列词/版次回归（2026-11-25，批次10）

扫描子包 `pilotstd/scan/parser/` 的口径扩展详见 [parser.md](parser.md) 同名章节；本节记录
`pilotstd/scan/` 层面同批变化与边界：

- `parser/_result_builder.validate_result` 对国外/国际代号允许 `year=0`（国内仍要求年份）——
  扫描件「可匹配但缺年份」不再整体判 MISS，`ASME B16.5` / `API STD 610` 等可进入归档/索引链路。
- `parser/_constants._NUM` 支持多字母/连字符后缀（`5CT` / `2A-WSD` / `938-C`）。
- `edition_detect.strip_edition` 在 `_preprocess_input` 中剥离英文序数版次（`11th`），
  避免被 `_YEAR_LOOSE` 当两位年份。
- 新增 `parser/_asme_series.py` 承载 ASME 分类字母/系列词匹配，故 `parse()` 匹配通道 8 → 9。

**已知边界**：`year=0` 记录进入归档后仍需下游按「无年份」展示/去重；国内标准仍不接受无年份。

回归：`tests/unit/scan/parser/test_no_year_and_series.py`、`tests/unit/scan/test_parser_failure_log.py`。

## 名称+编号混输容错（2026-12-02，v0.250.0，Win B1）

扫描链（`ScanHandler.scan_directory` / `scan_directory_stream` → `parser.parse`）与
`ScanFlowEngine.parse_filename_to_std` 共用 `pilotstd/scan/parser/StandardParser`。B1 起该
解析器在严格通道失败后回退 `core/std_utils.parse_std_number` 抽取内嵌编号，因此：

- 「名称+编号」文件名（`TSG 气瓶安全技术规程 23-2021.pdf`）可被目录扫描/单文件扫描识别，
  规范编号进入查询链；解析器详情与边界见 [parser.md](parser.md) 同名章节；
- **扫描期不写 `file_index`**：单文件扫描路径已删除 `status=现行` 的 upsert（Win B1 / BUG-7），
  扫描只登记工作区；`file_index` 由 organizer 在归档/查询结果到达后按真实状态写入
  （与 Web 扫描端点「不写 file_index」口径一致）；
- **回归**：`tests/gui/test_scan_input_tolerance_and_state.py`（混输单文件扫描 + 扫描后
  file_index 无记录）、`tests/unit/scan/parser/test_tolerant_input.py`。

## 未识别文件原因分类（2026-12-02，v0.254.0，Defect-2）

新增 `pilotstd/scan/filename_classifier.py`（**纯函数，无 IO/DB**）：扫描"未识别文件"的原因
不再是 UI/manager 里硬编码的"文件格式无法识别"，而是按以下顺序给出稳定原因码并映射三语文案：

1. 扩展名不在 `scan.extensions` → `unsupported_extension`（文件格式不支持）；
2. 含公告/文号特征（`〔2024〕`、`第N号`、公告/通知/指导意见/办法）→ `announcement_document`；
3. 含资料词（对照表/手册/目录/资料/汇编/指南）且无「代号+编号」→ `non_standard_material`；
4. 含「代号+编号」但缺 4 位年份（`TSG 21 固定式压力容器…`）→ `missing_year`；
5. 其余 → `unrecognized_standard_number`（标准号无法识别，**不再冒充格式问题**）。

`pilotstd/manager/facade/_scan.py` 的 `scan_directory` / `scan_directory_stream` 通过
`ScanHandler._failed_files_with_reasons()` 共用本分类器；`failed_files` 仍只保留
`{path, reason}` 契约。生产取证（804 文件 / 757 成功 / 29 无法识别）中 PDF/DOC/DOCX 的
"文件格式无法识别"即此前的误报。

**回归**：`tests/test_scan_failure_classifier.py`（生产 10 文件表驱动 + 两条扫描路径集成）。

## 扫描侧代号归一与存量键兼容（2026-12-04，v0.265.0）

解析器（`pilotstd/scan/parser/`，见 `parser.md`「双体系/采纳族/团体缩写代号归一」）在
`_post_process` 里把 `ANSI API`/`ANSI/API` → `API`、`NBSHT` → `NB/SH/T`、`JBZQ` → `JB/ZQ`、
`TCCSAS` → `T/CCSAS`，并把原始代号写入 `raw_logical_code`、规范代号写入 `canonical_code`。

扫描入库侧（`pilotstd/manager/scheduled_service.py`）为保证**存量 `standards.code` 仍能匹配**，
`_index_one_file` 的四要素查询改用 `_scan_code_candidates(parsed)`：`logical_code`（归一后）+
`raw_logical_code`（原始别名写法）+ `canonical_code` 三者去重后做 `code IN (...)`，避免
「文件名解析成功但归一后代号与历史键不一致 → 静默 skip」。**不写 DB、不改 `standards.code`**。

**回归**：`tests/unit/scan/parser/test_alias_canonical.py`（含 `_scan_code_candidates` 用例）、
`tests/test_scanner.py`、`tests/test_scan_failure_classifier.py`。

## watcher 落盘自动归档（2026-12-07，#9）

**背景**：`watcher.py` 过去只把新文件 `file_index.upsert()`（08 #3「Win watcher 只更新索引」）。
本批让 Win 文件监听在文件**落盘稳定后自动归档**，复用门面既有归档入口（不新写搬移/去重算法）。

**实现**

- `FileWatchHandler(..., archive_callback: Callable[[str], Any] | None = None,
  archive_delay_seconds: float = 2.0)`：`_handle_new_or_modified()` 先索引，再 `_schedule_archive()`
  （`threading.Timer` 去抖，同路径后到事件覆盖前一个 timer）；`on_deleted`/`on_moved` 取消旧路径 timer；
  `FileWatcher.stop()` 调 `cancel_pending_archives()`，进程退出不再触发归档。
- 回调在 watchdog 线程执行：**失败只记 WARNING 不抛出**（不打断监听）；文件在去抖窗口内消失则跳过。
- 不可解析文件也回调（由归档侧逐条记录 `unparsed_filename` 原因，不静默丢文件）。
- 开关：`watchdog.auto_archive`（默认 true；false 时 `FileWatcher` 不注入回调 = 只索引旧行为），
  配置键在 `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS` 单源。
- 归档主体在 `pilotstd/manager/facade/_watch_archive.py`（见 `manager.md`）：环终止判据
  （目标路径 == 源路径 / 目标已存在同内容）依赖 `OrganizerCore.target_path()` 与 organizer
  同一 `FileMover.normalize_filename()` 实现，避免「归档 move → 事件 → 再归档」环。

**回归**：`tests/test_scan_watcher.py`（自动归档 6 例：触发一次/去抖/异常隔离/删除取消/不可解析仍回调/无回调
只索引 + FileWatcher 注入/开关/stop 取消）、`tests/unit/manager/facade/test_watch_archive.py`（9 例）、
`tests/unit/manager/facade/test_scan_handler.py`（回调透传/门面注入）。

## watcher：`_external` 终态与自写忽略（归档管道 v2，2026-12-08）

**背景**：外部孤儿送回把库内文件移到 `inbox/_external/<日期>`，若 watcher 仍按普通 inbox 事件处理，
会与兜底镜像形成「送回 → 镜像回库 → 再判定外部写入」循环（D8）。

**实现**

- `_should_skip()` 增加 `is_external_inbox(path)`：`inbox/_external` 子树是**终态**，事件直接忽略
  （不解析、不写 `file_index`、不触发归档回调）。
- `_handle_new_or_modified()` 在跳过判定后检查 `is_self_write(path)`：命中即忽略并
  `clear_self_write(path)`。本进程镜像写入库根前会 `mark_self_write(dst)`，因此自写事件不会二次
  索引/归档；该集合**只作加速**，循环正确性由持久 `SENT_TO_INBOX` 审计与 `_external` 跳过保证。

**回归**：`tests/test_archive_pipeline_v2_mirror.py`（`_external` 事件不进解析/索引、自写事件被忽略且标记
清除、普通事件仍处理）。
## watcher：外部送回终态 / 自身写入 ignore（2026-12-08，归档管道 v2）

**背景**：对账把库根外部孤儿移入 `inbox/_external/<日期>` 后，若 watcher 仍把它当普通新文件，
会再次索引/归档形成「送回 → 监听 → 归档」自循环（v2 分析 Q2）。

**实现**：`FileWatchHandler._should_skip()` 在既有 skip 目录之外，增加两跳：
- `external_writes.is_external_inbox(path)` → `_external` 是**单向终点**，永久跳过；
- `external_writes.is_self_write(path)` → 本进程刚写入的送回目标跳过（内存只加速；正确性靠
  `external_writes.was_sent_to_inbox` 持久审计，重启后仍可复核）。

`on_moved` 以 `dest_path` 判定跳过，因此「库内孤儿 → `_external`」不会给目标建索引、不触发归档。

**回归**：`tests/test_archive_pipeline_v2_reconcile.py::TestWatcherExternalIgnore`（2 例）。
**2026-12-10 事故补强**：_should_skip() 统一使用 is_terminal_path()，同时跳过 _external 与 _quarantine；隔离区/外部终态不得进入监听、索引、归档或兜底。回归：	ests/test_scan_watcher.py、	ests/test_archive_pipeline_v2_mirror.py。

## 扫描判重：登记三分判活（0.274.9 / Q5，2026-12-10）

- `scanner` 跨扫描持久化去重从 `find_by_hash` 改为 `FileIndex.find_live_by_hash`：
  只把“路径存在 + active”或“路径存在 + missing→复活”的登记当作重复；路径不存在的死账
  标 `file_status='missing'`，不再挡住同内容文件。
- `find_by_hash` 保留给移动检测/修复（旧路径本来就不存在），**判重不得再用它**。
- 公共实现 `pilotstd/core/registration_validity.py`；三分口径见 08 边界与技术债 Q5 表。

## 图号排除（0.274.13，P2-18）

`StandardParser.parse()` 在解析前拦截工程图号 `^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}`
（如 `45000CV-DP01-0002`），返回 `None`，不再把 `DP01/DW01` 误判为 `DP0/DW0` 标准号。
详见 [parser.md](parser.md)。

## 批次去重集合生命周期（2026-12-19，SCAN-01）

`FileScanner.scan()` 开头重置 `_seen_hashes` 与 `_dup_count`；去重集合只代表**本次扫描批次**，
不再沿用到清空工作区后的下一次扫描。`file_index` 的跨扫描持久化去重不变；同批次同内容仍只保留
第一个。回归：`tests/test_scanner.py::TestFileScanner::test_second_scan_gets_fresh_batch_content_dedup_set`
与 `test_same_scan_still_dedups_identical_content`。

## 2026-12-19 注释治理阶段 B B2：分支意图注释

- 范围：query/monitor/platform/wechat_ip/scan（query.md/scan.md同步本次touched映射），本轮给 **89 条 triage A** 补 why 注释（触发范围/正常路径为何不走/后果与代价）；不写 B/C，未改逻辑。
- 仅注释改动：逐文件 Python AST before==after；Web 仅新增/改 `//`；相关测试与独立抽检通过后合批。
