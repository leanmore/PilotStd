# 归档管道修复 v2（0.274 之前）《任务包分析》

> 2026-12-08。状态：分析稿，待确认后开工。基线：清理冻结库
> 库内 2,616（非回收站 2,522，唯一 hash 2,522）；隔离区 2,305；回收站 94；
> manifest 2,522 行 / `5d353b1e…`；库内文件只读。**测试只用副本库**。

## 一、归属（6 项之 1）

| 子问题 | 归属 |
|---|---|
| 兜底收窄/资料镜像 | `pilotstd/manager/organize/mirror.py::organize_fallback`、`_auto.py` 收容阶段、`OrganizerCore` |
| 去重/隔离 | `OrganizerCore._organize_nonword_item`/`persist_ops.dedup_standard`、新增统一登记/隔离器 |
| scan_and_index 完善 | `pilotstd/manager/scheduled_service.py::scan_and_index/_index_one_file` |
| 对账三查询 | `pilotstd/monitor/reconcile_checks.py`、`data_reconcile.py`、新增doc_index/外部写入组 |
| 资料索引表 | 新迁移（schema 84→85）+ 新 repository；不混入 `file_index`/`standards` |
| 库外写入监控 | `pilotstd/scan/watcher.py`/新 root_dir watcher + ignore-self 集合 + `inbox/_external` |
| 缺件软删/30 天清理 | 新状态字段/清理任务；复用 audit/task framework |
| 891 不可解析归属 | 新分析脚本 + 副本库测试；不新建“未识别”目录 |
| Win 自检 | 新 `pilotstd/core/_self_check.py`，Win 启动后台调用，只读库跳过 |
| 观测/告警 | 新每日报告 + 现有通知渠道；不新增“忽略告警”开关 |

## 二、类别聚合（6 项之 2）

1. **登记类**：标准索引（`file_index`+`standards`）与doc_index（新表）的双写边界；
2. **收容类**：skipped-dir 镜像、fallback 镜像、去重隔离、外部写入送回；
3. **索引修复类**：`scan_and_index` 的四要素命中/补行/路径修复；
4. **对账类**：重复/缺件/孤儿三查询 + 每日报告；
5. **缺件生命周期**：missing 软删 + 30 天清理；
6. **Win/自检/门禁**：core 自检、模块文档、行数、dead_api、迁移 down、测试同批。

同类扫描：其它“盘上有、登记无”的来源（手工 cp、SMB 直写、容器外脚本）都应落同一孤儿查询，
不能只修 `inbox` 入口；其它“登记有、盘上无”的来源（挂载失败/权限）要区分保护，避免误软删。

## 三、改动面与冲突点（6 项之 3）

| 文件/位置 | 改动 | 冲突/风险 |
|---|---|---|
| 新迁移 85 | `doc_index` 表 + missing/status/时间字段；down migration；迁移前备份 | schema 变更；必须回放全链；`CURRENT_SCHEMA_VERSION 84→85` |
| `pilotstd/monitor/material_index.py`（新） | path 唯一、sha256/size/source(archive/fallback/external)/reason/status(active/missing)/created_at；不参与标准命中 | 与 `file_index` 双写边界 |
| `pilotstd/monitor/file_registration.py`（新，建议） | 单一登记入口 `register(path, kind, source, reason)`；先落盘后登记；失败补偿；跨索引互斥校验 | D4/边界保证 |
| `pilotstd/manager/organize/mirror.py` | fallback 只镜像 settings 命中的 skipped 文件（skip_folders/exclude_patterns/扩展名）；解析失败/归档失败不镜像；镜像前 hash 去重；写doc_index | 现有 `organize_skipped_dirs` 仍整体搬目录，需逐文件判 |
| `pilotstd/manager/scheduled_service.py` | 四要素命中但无索引→补行；indexed 但路径失效→修复；统计新增/修复/仍缺失 | 现有只 UPDATE `standards`，且绝不 INSERT file_index |
| `pilotstd/monitor/reconcile_checks.py`/`data_reconcile.py` | 新增 duplicates/missing/orphan 三组；每日报告五数；阈值告警 | 现有四组对账只读、周巡检；不能把doc_index用于“本地已有” |
| `pilotstd/scan/watcher.py` | root_dir 增删改事件只记录；自身写入 ignore set；外部孤儿送回 `_external` | 现有 watcher 只服务 inbox 自动归档，且会写 file_index |
| `pilotstd/core/_self_check.py`（新） | Win 启动后台自检，报告本地；只读库/U 盘跳过 | 与现有 UI `_self_check.py` 职责分离，不 import Qt |
| 文档/门禁 | G-031 模块文档、G-010 行数、dead_api、G-013 | 多模块跨映射 |

## 四、并行/串行与关键路径（6 项之 4）

- **串行主链**：迁移/表 → 登记入口（互斥/补偿）→ mirror 收窄/去重 → scan_and_index 补行/修复 →
  对账三查询/外部写入 → 缺件软删/清理 → 观测/Win 自检。
- 可并行：文档草稿、测试夹具/副本库脚本、891 归属分析（只读）；但**不得先改共享写点**
  (`mirror.py`/`scheduled_service.py`/`reconcile_checks.py`)。
- 关键路径：登记入口的原子性与跨索引边界 → 外部送回与 fallback 的循环切断 → 迁移回滚。
- 风险最大：孤儿→inbox 送回与 fallback 镜像互相循环；必须先用副本库复现再改。

## 五、验收方式（6 项之 5）

全部在**副本库**，禁止碰冻结库：
1. 丢 3 文件（标准 pdf / 跳过目录 pdf / .dwg）→ 标准进分类+标准索引；跳过进镜像+doc_index；.dwg 不进库；
2. 同内容副本 → 库内文件数不变，隔离区多一条 `dup_of`；
3. 库根手放文件 → 下一轮对账送回 `inbox/_external/<日期>` 并留记录；
4. 删库内文件 → 登记 `missing`（软删），非消失；
5. 对账三查询：除已知 891/94，其余 0；
6. 基准 2,522 唯一 hash（manifest 对比）。
另：迁移 down 回放、只读库/Win 跳过、每日报告五数、告警阈值。

## 六、门禁预检（6 项之 6）

- D5：schema +1、up/down、迁移前备份、G-012 schema/checksum；
- D6：G-031 模块文档（core/manager/scan/monitor）、G-010 行数（新增模块 ≤400；mirror/organizer 不增长）、
  dead_api（新 API/路径必须真实）、G-013 测试同批、G-052/G-059 不回归；
- Win：`_self_check.py` 不 import Qt/FastAPI，Win 打包 spec 同批；
- 不写生产库/不碰冻结基准；所有测试复制到 `%TEMP%`。

## 七、两个前置问题

### Q1 资料索引与标准索引边界：同一文件会不会两边都登记？如何保证？
- **不会（设计）**：一个文件只允许一个 `kind`：
  - 解析出标准号且未被 skip/exclude、扩展名支持 → **标准索引**（`file_index` + `standards`）；
  - 被 skip/exclude/扩展名不支持，或外部/残留 → **doc_index**；
  - 解析失败且非 skip → 留 inbox 待处理，不登记/不镜像。
- 保证手段：**唯一登记入口** `FileRegistrationService`（新）按同一套 settings/parse 结果决定 kind，
  调用方不得直接 upsert 两张表；登记前做跨表路径互斥检查（path 已在另一张表 → 拒绝并报 ERROR）；
  同事务内先落盘后登记（D4），失败补偿；对账加“同一路径出现在两张索引”检查（应恒 0）。
- 注意：`file_index` 与 `standards` 都是标准侧（一个本路径/一个元数据），doc_index只有一张表；
  “同一文件两边都登记”指同一 path 不得同时在标准侧与材料侧。

### Q2 “送回 inbox”与“兜底镜像”会不会互相循环？断在哪一步？
- 会，若不切断：对账把孤儿库文件送回 `inbox/_external`，monitor 看到新文件，fallback 又把它镜像回库。
- 断点（缺一不可）：
  1. **D8 ignore-self**：内存集合只加速；持久化已送路径，重启后仍可复核；
  2. **`inbox/_external` 是终态**：fallback 扫描源目录时显式跳过 `_external` 子树；monitor 不把它当普通 inbox；
  3. **A 收窄**：fallback 只镜像 settings 命中的 skipped 文件，解析失败/归档失败不再镜像；
  4. **外部送回记录**：记录已送 path（内存+持久登记/审计），对账不重复搬同一路径。
- 一句话：库→`_external` 是**单向终点**；`_external` 不再进入 fallback/monitor 主链，且自身写入事件被忽略。

## 八、用户已确认（2026-12-08）

1. 资料表命名：**`doc_index`**（不用 material，避免与“材料类标准”混淆）。
2. 外部送回：**只走审计日志**（path/时间/原路径/动作 `sent_to_inbox`），**不进 doc_index**；文件已不在库内。
3. 891：本轮只出归属建议表，不移动；存量按 **`source=legacy`** 登记进 doc_index（新文件仍按新规则，存量不追溯）。
4. 副本库：`Y:\_test\baseline_copy\`；复制后清只读属性；测完删除。
5. D8：内存 ignore 集合只作加速；正确性靠**持久化“已送路径”记录 + 对账复核**，重启不丢。
6. `.dwg`/扩展名不支持：**A 条优先**（2026-12-09 用户定稿）：扩展名不在 `scan.extensions` 时仍镜像进库并登记 doc_index（`reason=unsupported_ext`）；验收第 1 条“`.dwg` 不进库”按此口径调整为“`.dwg` 可进库但必须有 doc_index 行”。
