# 数据完整性周巡检 461 处告警：只读取证与修复方案（2026-11-30）

> 执行 lane：`feat/data-integrity-remediation`（worktree，基于 origin/main 0.232.0）。
> 生产版本：v0.232（`/api/health` 实测，schema 78），告警来源：`data_reconcile_alert`
> 2026-11-30 03:00 周巡检报告（`cache_config` 键 `monitor_state.data_reconcile_report`）。
>
> **本 lane 对生产只读**：经 admin 只读 SQL 端点 `POST /query` 执行的全部语句为
> `SELECT` / `PRAGMA`（该端点自身会写一条 `DB_QUERY` 审计，属既有机制）；未执行任何
> `UPDATE` / `DELETE` / 写 API；未上传任何数据；本 lane **不执行** `--apply`。

## 一、结论摘要

| # | 告警组 | 告警数 | 复算后性质 | 处置结论 |
|---|--------|-------:|-----------|---------|
| A | `favorite_done_path_invalid` | 10 | **真实漂移**（10/10 均有唯一索引文件，仅 `local_path` 是历史命名） | **自动干跑可修**：改指唯一索引路径，不删行、不改 status |
| B | `favorite_orphan_record` | 1 | **真实孤儿**（`record_id=2074014` 已删，存活去重行 `2074035` 同标准同公告） | **改指可修**（推荐）／删除引用需用户确认；工具已实现且干跑命中 |
| C | `announcement_matched_without_file` | 450 | **误报 449 + 真实 1**：273 分部号命名差异、159 新版未下载、17 被代替号命中、1 疑似索引行丢失 | **已修 checker 口径**（对齐 matcher）；剩余 1 处**仅观察**，需人工确认 |
| D | 数据库体积 268.45 MB | — | 非漂移（体积仍 `level=ok`，warn 500 / critical 1024 MB） | **仅观察**：主要来自两张列级备份（合计约 46.7 万行）；删除需用户确认 |

**修正后周告警预期：461 → 12**（A 10 + B 1 + C 1），其中 A/B 可由离线脚本在维护窗口一次性修掉，
C 的 1 条保留为可行动信号。

## 二、取证范围与只读声明

- 生产 API：`http://192.168.1.18:9028`，admin 登录（凭证 `config/docker_creds.json` 按行读取，
  未打印）。经 `POST /query` 拉取：
  - 最近一次周巡检报告（含各组 `checked/drift` 与样本）；
  - `file_index` 全量 786 行；`announcement_record` 中 `matched=1` 近 30 天窗口 844 行
    （含 `superseded_by`）；`favorite_downloads` 全量 140 行（done 93）；
  - `user_favorites` / `announcement_record` 中与告警样本相关的行；`_schema_version`、
    `sqlite_master`、`PRAGMA table_info` / `PRAGMA foreign_key_list` / `PRAGMA foreign_key_list`。
- 复算方式：把上述**只读快照**落到本地（`%TEMP%`，未入仓）用仓内**同一实现**
  （`parse_std_number` / `pilotstd.monitor.reconcile_checks` 的口径）重算，保证"报告数字可复现"。

## 三、461 分类明细（数字 + 样本特征）

### 类 A：收藏下载 `done` 但 `local_path` 悬空（10 处，全量样本）

| id | `standard_no` | 旧 `local_path`（脱敏，`<archive_root>`） | 索引中的真实路径（脱敏） | 差异模式 |
|---:|---------------|------------------------------------------|--------------------------|---------|
| 39 | GB 31975-2025 | `<archive_root>/GB 国家标准/GB 31975-2025 呼吸防护<2 空格>压缩空气技术要求.pdf` | `…/GB 31975-2025 呼吸防护 压缩空气技术要求.pdf` | 空白压缩 |
| 40 | GB 38228-2025 | `…呼吸防护<2 空格>自给闭路式氧气逃生呼吸器.pdf` | `…呼吸防护 自给闭路式氧气逃生呼吸器.pdf` | 空白压缩 |
| 48 | GB 46310-2025 | `…防护服装<2 空格>颗粒物防护服.pdf` | `…防护服装 颗粒物防护服.pdf` | 空白压缩 |
| 69 | GB 38696-2025 | `…强光源（非激光）防护具.pdf` | `…强光源(非激光)防护具.pdf` | 全角→半角括号（NFKC） |
| 83 | GB/T 47237-2026 | `…铸造机械<2 空格>落砂除芯设备<2 空格>安全技术规范.pdf` | `…铸造机械 落砂除芯设备 安全技术规范.pdf` | 空白压缩 |
| 94 | GB/T 47160-2026 | `…起重冶金和屏蔽电机<2 空格>安全要求.pdf` | `…起重冶金和屏蔽电机 安全要求.pdf` | 空白压缩 |
| 99 | GB/T 2970-2026 | `…/GBT 2970-2026 厚钢板超声检测方法.pdf` | `…/GB 2970-2026 6 厚钢板超声检测方法.pdf` | 代号/命名重写 + 解析残留前缀 `6 ` |
| 100 | GB/T 5613-2026 | `…/GBT 5613-2026 铸钢牌号表示方法.pdf` | `…/GB 5613-2026 6 铸钢牌号表示方法.pdf` | 同上 |
| 101 | GB/T 7607-2026 | `…/GBT 7607-2026 柴油机油换油指标.pdf` | `…/GB 7607-2026 6 柴油机油换油指标.pdf` | 同上 |
| 102 | GB/T 13237-2026 | `…/GBT 13237-2026 优质碳素结构钢冷轧钢板及钢带.pdf` | `…/GB 13237-2026 6 优质碳素结构钢冷轧钢板及钢带.pdf` | 同上 |

**根因假设（有证据）**：`favorite_downloads.local_path` 只在下载链路写一次
（`pilotstd/tasks/favorite_download.py` 的 `_reuse_existing_file` / `_wait_for_archive_registration`
写入当时 `file_index.file_path`），之后**扫描/归档重命名**按
`pilotstd/core/file_utils.normalize_std_filename`（步骤 2 `NFKC` 全角转半角、步骤 6 压缩多余空白）
与文件名解析修复改写了 `file_index.file_path`，但**没有回填** favorite 表。证据链：

1. 组 1 `file_index_missing_on_disk` 当日 `drift=0`：786 个索引文件全部在盘 → 文件本体没丢；
2. 10 行 `updated_at` 为 2026-09-27 / 2026-10-25，而对应索引行 `scanned_at` 为 2026-11-15
   （重扫晚于 done 写入）→ 路径在 done 之后被改写；
3. 10 行全部能在 `file_index` 找到**唯一**同编号（+ 同年份 + 名称一致/松散后缀）的行，
   其中 6 行差异只是 NFKC/空白归一，4 行是"GBT→GB + 解析残留 `6 `"的历史命名。

**影响**：用户点"打开文件"必然失败（路径不存在），但文件仍在库；`done` 状态掩盖了路径失效。
**处置**：自动干跑可修（非破坏性改指，不改 `status`、不删行）；工具在 production 影子库上 10/10 命中唯一候选。

### 类 B：收藏下载引用的公告记录不存在（1 处，全量）

| 表 | 行 | 现状 |
|----|----|------|
| `favorite_downloads` | id=125 | `favorite_id=125`，`record_id=2074014`，`status=pending`，`local_path` NULL |
| `user_favorites` | id=125 | `record_id=2074014`，`standard_number='GB 48569—2026'`，`publish_date=2026-10-30` |
| 存活公告行 | `announcement_record` | id=2074035，`standard_number='GB 48569-2026'`（归一后同号），`publish_date=2026-10-30`，`std_name=甲醇燃料水上加注作业安全规程`，`row_index=21/standard_count=21` |

**根因假设（有证据）**：

1. 去重迁移 `pilotstd/core/db/_migrate_v72_announcement_dedupe.py` 在"归一化撞键且全字段一致"时
   删除重复行（`:127-145` `DELETE FROM announcement_record WHERE id=?`）。2074014 是破折号写法、
   2074035 是已归一写法 → 符合"2074014 被判为重复删除、2074035 保留"的特征。
2. 两张列级备份（`announcement_record_bak_20261120`、`announcement_record_bak_20261125`）中
   **已无 2074014**，只剩 2074035 → 删除发生在 2026-11-20 之前；fd/uf 创建于 2026-11-02、
   v72 迁移自 2026-11-03 起上线，时间线一致。
3. `PRAGMA foreign_key_list` 实测两表对 `announcement_record.id` 都有外键，但删除未留下孤儿防护
   证据（该迁移不检查/不改指收藏、下载、提醒引用）→ 外键被绕过或历史连接未启用外键。
   本报告按"现象 + 可改指证据"下结论，v72 之后的引用保护属遗留风险（见第八节）。

**影响**：该收藏永远无法下载/跳转公告；当前仅 1 处，风险可控。
**处置**：**改指**到唯一存活行 2074035（恢复下载/跳转能力，不删用户数据）；工具已实现并干跑命中
2 条 UPDATE（`favorite_downloads.record_id` + `user_favorites.record_id`，同事务）。若用户选择
"删除悬空引用"，需显式删 fd+uf 两行——工具**不自动删除**，属需用户确认项。

### 类 C：近期公告命中的标准在文件索引中已无对应（450 处，全量分类）

复算口径：`matched=1 AND fetched_at >= now-30d` 共 **844** 行，旧 checker 判 450 处漂移。逐行按
"与索引键的差异"分类：

| 子类 | 数量 | 含义（误报原因） | 样本（标准号） |
|------|-----:|------------------|----------------|
| 分部号命名差异 | 273 | 公告 `GB 4053.3-2025`，索引只有 `GB 4053-2025`（part=-1，名称含"第3部分"）：同一物理标准，matcher 只比代号+编号 | `SC/T 7250.1-2025`、`GB 4053.1/2/3-2025`、`GB/T 20801.1-2025`、`GB 39800.8-2024` … |
| 新版未下载 | 159 | 公告新版（2024~2026），索引只有旧版：matcher 的"发现新版"路径按同编号任意年份命中并置 `matched=1` | `GB/T 7607-2026`、`GB/T 706-2026`、`GB/T 13793-2026`、`GB 12514-2026`、`GB/T 5782-2025` … |
| 被代替号命中 | 17 | 公告新标准本身不在索引，但 `superseded_by`（被代替号）指向的旧标准在索引；matcher 用 `replaces_code` 回退命中 | `GB/T 21617-2023`、`GB/T 10001.1-2023`、`GB/T 712-2022`、`GB/T 12237-2021`、`GB 34660-2026` … |
| 真实疑似索引丢失 | **1** | `GB/T 713.7-2023`：2026-11-20 重抓时 `matched=1`，当前索引中连同编号标准都没有（只有 `GB 713-2014`），`superseded_by` 为空 | `GB/T 713.7-2023` |

**根因（有证据）**：`announcement_record.matched` 由
`pilotstd/announcement/matcher.py::_find_in_file_index` 写入——它按
`logical_code IN (代号变体) AND number=?` 查询（**不比对 `part`**，且同年份不存在时回退到任意年份），
并在直接匹配失败时用 `replaces_code` 回退；即 `matched=1` 只承诺"同代号同编号的标准在索引里有"。
而旧 checker 4b 用 `(代号, 编号, 分部, 年份)` **精确键**判定，两套口径不一致 → 把
"分部命名/新版未下载/以旧代新" 误报成"索引已无对应"（450 条噪音，还掩盖 1 条真实信号）。

**处置**：已修 checker（见第五节）；修正后该组从 450 → **1**。剩余 1 条**仅观察**：索引行在
2026-11-20 匹配时存在、2026-11-28 重扫后消失（`file_index.scanned_at` 最大 2026-11-28），
属于"重扫/改名导致索引行丢失"，需要人工确认文件是否仍在盘（可能在 `_unparseable/` 或改名）。

### 类 D：数据库体积 268.45 MB（观察项，非漂移）

周巡检报告 `db_health`：`db_size_mb=268.45`，`warn_mb=500` / `critical_mb=1024`，`level=ok`。
表行数 Top（只读）：

| 表/对象 | 行数 | 说明 |
|---------|-----:|------|
| `announcement_record` | 233,933 | 公告明细主表 |
| `announcement_record_bak_20261125` | 233,933 | `superseded_by` 迁移列级备份 |
| `announcement_record_bak_20261120` | 232,668 | 同上（上一轮） |
| `audit_logs` | 11,743 | 留存策略 180 天，`over_retention=0` |
| `task_execution_history` | 6,874 | 30 天 + 每任务 2000 条上限 |

**判断**：体积主要来自**两轮迁移列级备份**（合计约 46.7 万行，接近主表 2 倍）；当前未达 warn 阈值。
删除备份表会产生"迁移不可回滚"风险，**本 lane 不动**，列为需用户确认的后续维护项。

## 四、461 明细导出 SQL（只读，经 `POST /query` 执行）

> 说明：A 类的"文件是否存在"只能由脚本 `os.path.exists` 判定（SQL 无文件系统），故 A 给出
> "候选集 + 索引对照"导出；B/C 可完全由 SQL 导出。

```sql
-- D：库体积体检主表行数（替换表名枚举）
SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;
SELECT COUNT(*) AS announcement_rows FROM announcement_record;
SELECT COUNT(*) AS audit_rows FROM audit_logs;

-- C：近 30 天 matched=1 公告窗口全量（844 行；按需 LIMIT/OFFSET 分页）
SELECT id, source_site, pid, announce_no, standard_number, superseded_by, fetched_at, matched
FROM announcement_record
WHERE matched = 1 AND datetime(fetched_at) >= datetime('now', '-30 days')
ORDER BY id;

-- C：窗口内标准号无法解析（组 4a；当前 0）
SELECT standard_number, COUNT(*) AS c
FROM announcement_record
WHERE matched = 1 AND datetime(fetched_at) >= datetime('now', '-30 days')
GROUP BY standard_number;

-- A：done 终态全量（93 行）+ 索引对照候选（number 由标准号提取，供人工/脚本核对路径）
SELECT fd.id, fd.favorite_id, fd.record_id, fd.standard_no, fd.standard_name,
       fd.local_path, fd.status, fd.updated_at
FROM favorite_downloads fd
WHERE fd.status = 'done'
ORDER BY fd.id;
-- 索引侧对照（按编号；脚本按「代号+编号+年份+名称」判定唯一候选）
SELECT id, file_path, logical_code, number, part, year, std_name, scanned_at
FROM file_index
ORDER BY number, year;

-- A：done 且路径为空（SQL 可判定的最小集；路径悬空需脚本判定）
SELECT id, standard_no, local_path FROM favorite_downloads
WHERE status='done' AND (local_path IS NULL OR TRIM(local_path)='');

-- B：孤儿公告引用全量（1 行）
SELECT fd.id AS fd_id, fd.favorite_id, fd.record_id, fd.status, fd.local_path,
       uf.id AS uf_id, uf.record_id AS uf_record_id,
       uf.standard_number AS uf_standard_number, uf.publish_date AS uf_publish_date
FROM favorite_downloads fd
LEFT JOIN user_favorites uf ON uf.id = fd.favorite_id
WHERE fd.record_id IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM announcement_record ar WHERE ar.id = fd.record_id);
```

## 五、checker 口径修正（`pilotstd/monitor/reconcile_checks.py` 4b）

- **旧**：索引键 `(归一化代号, 编号, 分部, 年份)` 精确相等（年份=0 时用前缀键）。
- **新**：与 `matcher._find_in_file_index` 完全对齐——`(归一化代号, 编号)` 命中即算"仍有对应"；
  直接键未命中时用 `superseded_by` 解析出的被代替键再做一次；只有**都未命中**才判漂移。
  `part`/`year` 不参与（它们正是 273 + 159 处误报的来源）。
- **不改的部分**：组 4a（不可解析）、组 1~3 判据不变；`truncated` 语义不变；报告结构不变。
- **测试**：`tests/test_monitor_data_reconcile.py` 新增
  `test_announce_group_aligns_with_matcher_semantics`（分部/新版/被代替/代号变体 4 类均不漂移）
  与 `test_announce_group_reports_true_index_loss`（真丢失 + 被代替号不可解析仍漂移）；
  原有四组正反例/通知/cron/API 权限用例保持不变。
- **生产复算证据**：快照重算 844 行 → 直接命中 826、被代替号命中 17、漂移 **1**
  （`GB/T 713.7-2023`）；影子库实跑观察组输出 `checked=844 drift=1 samples=['GB/T 713.7-2023']`。

## 六、干跑工具：`scripts/ops/data_reconcile_repair.py`

**默认干跑、零写入**；`--apply` 必须同时给 `--yes`（本 lane 不执行）；单事务 + 审计 + 幂等。

```bash
# 干跑（默认；只 SELECT + 打印计划，连接以 PRAGMA query_only=ON 兜底）
python scripts/ops/data_reconcile_repair.py --db-path /app/data/pilotstd.db

# 按类别：favorite_done_path / favorite_orphan_record / announcement_matched_without_file
python scripts/ops/data_reconcile_repair.py --db-path /app/data/pilotstd.db \
  --category favorite_done_path,favorite_orphan_record

# 维护窗口内显式执行（需用户批准；本 lane 不执行）—— 会写 audit_logs 并可用 --json 存回滚依据
python scripts/ops/data_reconcile_repair.py --db-path /app/data/pilotstd.db \
  --apply --yes --json /tmp/data_repair_plan.json
```

安全语义：

- 干跑：只 `SELECT`，`mode=ro` 打不开时退化为普通连接 + `PRAGMA query_only=ON`；
- apply：`BEGIN IMMEDIATE` 单事务，逐行 `UPDATE ... AND 旧值=?` 校验 `rowcount==1`，失败 `ROLLBACK`；
  计划为空时不写审计（幂等无噪音）；
- 修复只做"改指到已存在对象"：**不删行、不改 `status`、不动 `file_index`**；
- 未决项（唯一候选不成立/被代替号不可解析/多处候选）**不外改**，只报告。

**生产等价演练（影子库）**：把只读快照（`file_index` 786 / 窗口 844 / A 类 10 / B 类 1）重建为
本地 SQLite（`%TEMP%`，未入仓），干跑输出：

```
[DRY-RUN] 修复计划: 11 项，未决 0 项
  * favorite_done_path: favorite_downloads.local_path id=39: …/GB 31975-2025 呼吸防护  压缩空气技术要求.pdf
      -> …/GB 31975-2025 呼吸防护 压缩空气技术要求.pdf
  …（id=40/48/69/83/94/99/100/101/102 共 10 项）
  * favorite_orphan_record: favorite_downloads.record_id id=125: 2074014 -> 2074035
  * favorite_orphan_record: user_favorites.record_id id=125: 2074014 -> 2074035
  ~ 观察[announcement_matched_without_file] checked=844 drift=1 samples=['GB/T 713.7-2023']
```

**测试证据**：`tests/ops/test_data_reconcile_repair.py`（7 例）覆盖：干跑零写入（业务行 + 审计均不变）、
`--apply` 缺 `--yes` 拒绝且零写入、A 类改指 + 审计 + 二次 apply 幂等、B 类双表同事务改指 + 幂等、
未决项（无候选/名称前缀不宽松/多候选）不外改、单事务第二条失败回滚第一条。

## 七、回滚方式

| 对象 | 回滚 |
|------|------|
| A 类 `local_path` | `--apply` 的 `--json` 文件与 `audit_logs.detail` 均含每条 `old/new`；按 `old` 逐条 `UPDATE favorite_downloads SET local_path=? WHERE id=?` |
| B 类 `record_id` | 同上按 `old` 回写 `favorite_downloads.record_id` / `user_favorites.record_id`（回写后恢复原悬空状态，会重新触发告警） |
| checker 口径 | `git revert <commit>`（纯代码，无 schema/数据变更） |
| DB 体积 | 本 lane 未动；后续如删列级备份，删前先做整库 `.bak` |

## 八、遗留风险与后续建议

1. **引用保护缺失（根因未修）**：`db/_migrate_v72_announcement_dedupe.py` 删除重复行时不检查/不改指
   收藏、下载、提醒引用；本 lane 只修数据不改迁移。建议后续在去重/重解析链路加"引用保护"
   （参照 `pilotstd/announce/crawler_service.py` reparse 的 `referenced` 子查询做法）并加测试。
2. **`favorite_downloads.local_path` 无回填**：`file_index` 改名后 favorite 表路径不会自动跟随；
   建议在归档重命名处同步回填，或把 `local_path` 改为"运行时按标准号解析"。
3. **类 C 剩余 1 条**（`GB/T 713.7-2023`）需人工确认文件是否仍在盘/被改名；确认后可手动补索引或
   标记 `matched=0`（本 lane 不动）。
4. **两条迁移列级备份占用约 46.7 万行**：删除需用户确认（迁移回滚依据）。
5. 本 lane 未新增任何 API 写端点（G-051 不涉及）；工具为离线脚本、`--apply` 双闸（`--yes`）+
   审计留痕。

## 九、已查阅文档（按 AGENTS.md §零）

- `docs/architecture/modules/core.md` §「数据完整性周巡检与 SQLite 增长治理」「下载能力三表」
- `docs/architecture/modules/monitor.md`（模块构成/只读 API）
- `docs/reference/announcement-pipeline.md`（公告匹配/归一化口径）
- `docs/debt/01-archive-closed.md`（TD-18：`POST /query` 端点边界与白名单行为）
- `docs/ops/batch12-superseded-by-rule-a-execution.md`、`docs/plans/2026-11-25-master-plan.md`
  （`superseded_by` 迁移与列级备份口径）
- `docs/governance/gates.md`（G-010 / G-013 / G-031 / G-047 / G-051 / G-052 约束）
- `docs/onboarding/08-known-boundaries.md`、`26-fix-dossiers.md`、`27-implementation-log.md`
- 代码：`pilotstd/monitor/{data_reconcile,reconcile_checks}.py`、`pilotstd/announcement/matcher.py`、
  `pilotstd/core/db/_migrate_v72_announcement_dedupe.py`、`pilotstd/core/file_utils.py`、
  `pilotstd/tasks/favorite_download.py`、`docker/api/admin_db.py`
