# 模块文档：标准号解析器（Parser）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/scan/parser/` |
| G-031 映射 | `pilotstd/scan/parser/` |
| 核心类 | `StandardParser` |
| 文件数 | 11 |
| 总行数 | ~1,119 |
| 状态 | 活跃 |

## 模块职责

将文件名/标准编号字符串解析为结构化字段（代号、顺序号、年份、部分号），是 PilotStd 标准识别流水线的第一步。所有查询、下载、归档、规范化操作均依赖解析器输出的 `ParsedStdInfo`。

## 架构

```
StandardParser (入口)
├── ExactMatcher (组合注入) — 正则精确/模糊匹配（7 通道分流）
├── _post_process_foreign   — 国外标准后处理（模块级纯函数）
└── ParserCore (组合容器)
    ├── TextCleaner       — 文本清洗（全角→半角、特殊字符替换）
    ├── LanguageDetector  — 中/英文检测
    ├── FileKindDetector  — 文件属性标记（替代/修改单/勘误）
    ├── NumberExtractor   — 年份/顺序号/分册号提取
    └── ResultBuilder     — 构建并校验 ParsedStdInfo
```

> 旧版 `ExactMatchMixin` 已替换为 `ExactMatcher` 组合类，`ForeignHandlerMixin` 已纯函数化。
> 旧版 `UtilsMixin` 已被拆分为 5 个独立 Handler，通过 `ParserCore` 组合。

## 关键接口

| 方法 | 签名 | 说明 |
|------|------|------|
| `parse()` | `(filename: str) -> ParsedStdInfo \| None` | 唯一公开入口，自动完成预处理→匹配→后处理 |
| `_preprocess_input()` | `(raw: str) -> tuple` | 清理 + 语言检测 + 文件类型标记 |
| `_post_process()` | `(info: ParsedStdInfo) -> ParsedStdInfo` | 按代号分类做定向后处理（国外标准映射等） |

## 解析流程

```
输入文件名
  → _preprocess_input (TextCleaner + LanguageDetector + FileKindDetector)
  → 7 通道分流 (DB / BPVC / ITU / exact / typed / fuzzy / no_year)
  → _post_process (_post_process_foreign 按代号分类处理)
  → 输出 ParsedStdInfo { code, number, year, part, kind, ... }
```

## 依赖关系

- `pilotstd.models.ParsedStdInfo` — 输出数据模型
- `pilotstd.core.std_utils.classify_std_code` — 代号分类
- `pilotstd.scan.parser._constants` — 正则片段 + 代号集合（ISO_IEC_SET、FOREIGN_CODE_SET 等）

## 已知待办

- **A-9**：解析失败日志尚未统一为"路径/类型/错误/详情"四段（`pilotstd/scan/parser/__init__.py`）。
  登记于 [技术债 A-9](../../debt/03-open.md)；动日志格式时需同批改断言测试。

## 相关文档

- [ADR-001](../../adr/ADR-001-modal-dialog-auto-clicker.md) — 事件驱动架构决策
- [扫描模块](scan.md) — 文件扫描与解析器调用

> **解析失败日志四段化（2026-10-28，A-9）**：`StandardParser.parse()` 未命中任何匹配器时输出 `解析失败: path=<文件名> type=<扩展名> error=no_match detail=<N>_matchers（值**不含空格**，可直接按 `key=value` 解析）`；沿用项目既有 `xxx失败: key=%s` 风格（参照 `announcement/base.py:184`、`core/audit.py:51`），便于 grep 与排障。

> **2026-11-04 修改单独立身份（D1-2）**：文件名命中 `第N号修改单` 时，`file_kind` 追加
> `第N号修改单`（随 `make_standard_filename` 写入文件名与索引名），使修改单与本体在
> `file_index`/目录中可区分；扫描代号仍统一为带斜杠形态（`GBT 1234-2020.pdf` → `GB/T`）。

> **2026-11-04 解析边界修复（D1-1/D1-3）**：两位年份按 **70 分界**展开
> （`GB1234-20` → 2020、`GB1234-86` → 1986；`NumberExtractor.normalize_year` 同步修正）；
> 国内标准不再清空 `language`，`(英文版)`/`（英文版）` 也能被识别，中英文版本因此在
> 文件名/索引里可区分。契约：`tests/test_batch3_edge_fixes.py`。

> **2026-11-04 审计补丁**：两位年份展开支持带后缀文件名（`GB1234-20 标准名称.pdf`）；
> `make_standard_filename` 在 `std_name` 已含“第N号修改单”时不再追加 `file_kind`，
> 避免文件名出现重复标识。

> **2026-11-19 注释语言规范化（G-012 [LANG] 收口）**：本目录注释里的英文普通词改为中文、
> 裸小写标识符加反引号；仅注释与 docstring 变更，AST 归一化比对无代码变化（全仓 504 行，见 27 #81）。

## ASME BPVC 识别口径扩展（2026-11-24，P1-7.1 B-5）

`_ASME_BPVC_RE` 扩展支持 `Section` / `Div(ision)` / `Part` / 册篇字母，捕获组口径改为
**1=卷号、2=分册号、3=册篇字母、4=年份**；另加 `(?!\d)` 防止分册号吃掉年份前两位
（例：`BPVC.IX-2021` 曾被匹配成 div=20）。

`_exact_matcher` 同步取值并写入 `num_suffix`。**已知边界**：扫描侧 BPVC 无年份写法
（`Section VIII Div.1`、`II.D`）仍被 `validate_result` 拒绝（属 G5 范围）。
回归：`tests/unit/scan/parser/test_bpvc_section_snapshot.py`。

## 无年份放开 + ASME 系列/多字母后缀 + 版次剥离（2026-11-25，批次10）

已查阅：`docs/plans/2026-11-25-p1-api-refresh.md` §2 逐条矩阵 / §3.1 F2·F3·F4·F5；
`docs/plans/2026-11-24-p1-api-asme-gap.md` §3.2 / §4 G5·G6·G7·B-7~B-9。

- **无年份放开**：`_result_builder.validate_result` 对国外/国际代号族
  （`FOREIGN_CODE_SET ∪ ISO_IEC_SET ∪ ITU_CODES`）允许 `year=0`（附录一 §5.4 口径），
  国内代号仍要求年份；`API STD 610` / `ASME B16.5` / `ASME BPVC Section II Part D` 不再判 MISS。
- **多字母/连字符后缀**：`_constants._NUM` 尾段扩展为 `(?:[A-Z]{1,3})?(?:-[A-Z]{1,3}(?!\d))*`
  （`5CT` / `2A-WSD` / `938-C`），`_number_extractor.extract_number` 从尾部整体收集后缀
  （前导连字符不进入后缀）；带 `(?!\d)` 防止 `SH/T 3503-J801` 的 `-J` 被当后缀后把 `80` 当年份。
- **无年份分册**：新增 `regex_typed_no_year`，年份缺省时优先使用（`regex_typed` 的 `[\-]?`
  会吞掉 `API 579-1` 的分册分隔符）。
- **ASME 系列**：新增 `_asme_series.py`（`match_asme_series`）并挂为 `parse()` 的
  `_exact_match_asme_series` 通道（BPVC 之后）：`ASME PTC 4` / `ASME CSD-1` 的系列词→`num_prefix`，
  `ASME A112.18.1/CSA B125.1` 的第三级 `.1`→`num_suffix`。
- **版次剥离**：`scan/edition_detect.py` 新增 `strip_edition`，`_preprocess_input` 在清洗后剥离
  `11th` / `11th Edition`，避免 `_YEAR_LOOSE` 把 `11` 当 2011。

**回归锚点**：`tests/unit/scan/parser/test_no_year_and_series.py`、
`tests/unit/scan/parser/test_bpvc_section_snapshot.py`、`tests/test_scanner.py`。

## 名称+编号混输容错兜底（2026-12-02，v0.250.0，Win B1）

> 依据：`docs/plans/2026-12-01-win-web-alignment-assessment.md` §二 2.2 / §七 B1；
> 容错实现唯一来源：`pilotstd/core/std_utils.py::parse_std_number`（0.240.0，含
> `core/query_input.extract_std_number_candidates` 三级降级）。

- **接入口**：`StandardParser.parse()` 在 9 条严格通道全部失败后调用
  `_parse_tolerant_number()`，内部只调 `parse_std_number`（不新增第二套语法/正则），
  命中时用规范编号构造 `ParsedStdInfo`；`logical_code` 经 `_normalize_logical_code()`
  归一到既有代号表口径（`GBT → GB/T`，`TSG` 保留）。
- **展示字段**：`raw_filename` / `source_name` 保留扫描到的原始文件名（不含扩展名，
  如 `TSG 气瓶安全技术规程 23-2021`），`std_name` 不写入混输串；UI 在网站未返回名称时
  回显 `source_name`。
- **边界**：
  - 只覆盖「名称/噪声包住编号」的输入（`TSG 气瓶安全技术规程 23-2021`、
    `【公告】GB/T 1234-2020`）；纯名称/纯数字仍返回 `None`（名称查询走 B2 聚合搜索，
    解析链不猜）；
  - 无年份的国内标准仍被 `validate_result` 拒绝（既有口径，不因容错放宽）；
  - 该兜底在共享解析器内生效，Web 扫描/公告附件解析同链路受益；语义不变，仅扩大
    「可识别文件名」集合。
- **回归**：`tests/unit/scan/parser/test_tolerant_input.py`（混输/噪声前缀/纯编号/
  编号后名称/纯名称保持 None）、`tests/gui/test_scan_input_tolerance_and_state.py`
  （单文件扫描 + 待确认 CSV 两条 Win 入口）。

## 双体系 / 采纳族 / 团体缩写代号归一（2026-12-04，v0.265.0）

依据：`docs/reference/附录一 标准代号完整清单.md` §5.2「双体系/采纳族/团体标准归一表」；
唯一归一层 `pilotstd/core/std_code_alias.py`；`ParsedStdInfo` 新增 `raw_logical_code` 与
`canonical_code` 两个字段（旧字段语义不变）。

- **入库代号归一**：`_post_process()` 末尾把 `logical_code` 交给 `parser_code()`：
  `ANSI API`/`ANSI/API` → `API`、`NBSHT` → `NB/SH/T`、`JBZQ` → `JB/ZQ`、`TCCSAS` → `T/CCSAS`；
- **原始值保留**：归一前代号写 `raw_logical_code`（如 `NBSHT`），源文件名仍在
  `raw_filename`/`source_name`；展示/回显出原始写法，DB 键不追溯改写；
- **EN 采纳族保留前缀**：`BS EN` / `BS EN ISO` 是合法独立写法（也是既有 DB 键），
  `logical_code` 不改写，只把规范形写进 `canonical_code`（`BS EN ISO` → `EN ISO`）；
  检索时由 `code_variants()` 的家族变体覆盖 `EN`/`ISO` 写法；
- **扫描匹配兼容存量键**：`manager/scheduled_service._scan_code_candidates()` 同时用
  「归一后代号 + 原始代号」匹配 `standards.code`，避免归一后 `NBSHT`→`NB/SH/T`
  导致既有行四要素匹配不上（文件静默 skip）；
- **不做的事**：`WORD` 等非法前缀不猜标准号（`alias_issue="dirty_prefix"`，交数据清洗）；
  不把任意 `TXXX` 与 `T/XXX` 互转（仅已知团体代号）。

**回归锚点**：`tests/unit/scan/parser/test_alias_canonical.py`、`tests/test_scanner.py`、
`tests/unit/scan/parser/test_foreign_snapshot.py`。

## 图号排除（0.274.13，P2-18）

`StandardParser.parse()` 首行拦截工程图号 `^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}`
（如 `45000CV-DP01-0002`），直接返回 `None`，不再把 `DP01/DW01` 误判为 `DP0/DW0` 标准号。
`get_folder_name("T")` 同步改为 `T 团体标准`（P2-20）。

## 2026-12-19 注释治理阶段 B B2 注释同步

- scan.parser 的89条A注释批次（本批还含query/monitor/platform等；parser仅注释同步）。仅补分支意图 why 注释（说明触发/正常不进入/代价）；未改逻辑、格式化或重排。
