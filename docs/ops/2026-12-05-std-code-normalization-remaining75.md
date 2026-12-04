# 剩余 75 条空名：标准代号归一/别名 + 分部回退 dry-run 报告

> 版本：v0.265.0（分支 `feat/std-code-normalization`，基于 origin/main 0.263.0）
> 日期：2026-12-04；数据来源：生产 v0.262.0（schema 83）**只读**探测——未写库、未触发回填任务。
> 相关：`docs/architecture/modules/query.md`（接入点）、`docs/onboarding/08-known-boundaries.md`
> 「标准代号归一/别名边界」、`docs/reference/附录一 标准代号完整清单.md` §5.2 归一表。

## 1. 结论（预期可恢复数）

| 分类 | 条数 | 预期可恢复 | 说明 |
|------|------|------|------|
| `parse_ok_alias`（别名可解救） | 13 | **0（当前站点覆盖下）** | 归一候选已能正确生成；生产 normal-query 用 canonical/家族写法探测均 `not_found` ⇒ 属站点未收录，需部署后验证是否随路由/比对修复改善 |
| `parse_fail_dirty`（脏数据） | 3 | 0（自动） | 1 条前导空格 + 2 条 `WORD` 非法前缀；**不猜标准号**，需数据清洗改名 |
| `part_series`（基号→分部系列） | 8 | **4** | `GB/T 1`/`150`/`713-2023`/`985` 用 DB 已知分部（`.1`）normal-query 命中；`GB/T 713-2025` 与 3 条 `HG/T` 分部未收录 |
| `not_found_genuine`（真无名称） | 51 | 0 | 无别名、无已知分部；normal-query `not_found`（大量 `HG/T 20570`/`SH/T`/`JB/T` 显示是站点覆盖问题，不是代号问题） |
| **合计** | **75** | **4**（其中 `GB/T 1`/`150` 在 v0.262 批量 API 已能命中，回填单条链路此前未取到；分部回退兜住，净新增约 2） | |

**能归一的别名不是「自动补名」的充分条件**：本报告用生产 normal-query 逐个探测过 canonical
候选（`API 610-2004`、`EN 1092.1-2018`、`NB/SH/T 137-2013`、`JB/ZQ 4763-2006`、`TCCSAS 15-2022`），
**全部 `not_found`**。别名层解决的是「代号写法不一致导致路由/比对/检索词错」，站点本身没有该标准时
名称仍拿不到（见 §6 剩余风险）。

## 2. 分类依据

1. **唯一归一层跑本地代码**：对 75 条逐条 `parse_std_number` + `core/std_code_alias`：
   `code_variants()>1` ⇒ `parse_ok_alias`；`alias_issue="dirty_prefix"` 或前导空格 ⇒ `parse_fail_dirty`；
   基号无 part 且 DB 有已知分部 ⇒ `part_series`；其余 `not_found_genuine`。
2. **DB 已知分部**（只读 SQL，`file_index`/`standard_validity`）：
   `GB/T 1→[1]`、`GB/T 150→[1,2,3,4]`、`GB/T 713→[1..8]`、`GB/T 985→[1]`、
   `HG/T 20646→[1..5]`、`HG/T 21559→[1,2,3]`、`HG/T 3796→[1]`。
3. **生产 normal-query 证据**（三批只读 API 探测）：
   - 75 条原样（v0.262 正常查询 API）：`found=2 / not_found=72 / unrecognized=1`；
   - 23 条归一候选（canonical/家族/分部）：`found=2`（`GB/T 713.1-2023`、`GB/T 985.1-2008`）；
   - 14 条格式边界（零填充 `NB/SH/T 0137`、连字符分部 `BS EN 1092-1:2018`、`API 610-2004` 等）：`found=0`。

### 关键探测结果（节选）

| 输入 | 生产 normal-query 结果 | 判定 |
|------|------|------|
| `GB/T 1-2020` | `matched`（→`GB/T 1.1-2020`） | 分部系列 |
| `GB/T 150-2024` | `matched`（→`GB/T 150.1-2024`） | 分部系列 |
| `GB/T 713-2023` | `not_found`；候选 `GB/T 713.1-2023` → `matched` | 分部回退可救 |
| `GB/T 985-2008` | `not_found`；候选 `GB/T 985.1-2008` → `matched` | 分部回退可救 |
| `GB/T 713-2025` | `not_found`（候选 `.1-2025` 也未收录） | 站点未收录 |
| `HG/T 20646-1999` | `not_found`（候选 `.1-1999` 也未收录） | 站点未收录 |
| `ANSI API 610-2004` / `API 610-2004` | 均 `not_found` | 别名正确但站点无此标准 |
| `BS EN 1092.1-2018` / `EN 1092.1-2018` | 均 `not_found` | 同上 |
| `NBSHT 137-2013` / `NB/SH/T 137-2013` / `NB/SH/T 0137-2013` | 均 `not_found` | 同上（零填充也试过） |
| `JBZQ 4763-2006` / `JB/ZQ 4763-2006` | 均 `not_found` | 同上 |
| `T/CCSAS 15-2022` / `TCCSAS 15-2022` / `T/CCSAS 0015-2022` | 均 `not_found` | 同上 |

## 3. 75 条全量分类

| # | 标准号 | 分类 | 证据 | 预期 |
|---|--------|------|------|------|
| 1 | ` 19001-2020` | parse_fail_dirty | 前导空格；本地解析返回 None（不猜编号） | 需数据清洗改名 |
| 2 | `ANSI API 610-2004` | parse_ok_alias | 别名候选 API、ANSI/API、API STD 生产 normal-query 均 not_found | 站点未收录（需部署后专门站点/能力书） |
| 3 | `ANSI API 610-2010` | parse_ok_alias | 别名候选 API、ANSI/API、API STD 生产 normal-query 均 not_found | 站点未收录（需部署后专门站点/能力书） |
| 4 | `ANSI C78.81-2003` | not_found_genuine | 无别名候选；normal-query not_found | 站点未收录 |
| 5 | `AQ/T 6107-2008` | not_found_genuine | 无别名候选、DB 无已知分部；normal-query not_found | 站点未收录 |
| 6 | `BS EN 1092.1-2018` | parse_ok_alias | 别名候选 EN、DIN EN、NF EN 生产 normal-query 均 not_found | 站点未收录（需部署后专门站点/能力书） |
| 7 | `DB65/T 8037-2025` | not_found_genuine | 无别名候选、DB 无已知分部；normal-query not_found | 站点未收录 |
| 8 | `DIN EN 1092.1-2018` | parse_ok_alias | 别名候选 EN、BS EN、NF EN 生产 normal-query 均 not_found | 站点未收录（需部署后专门站点/能力书） |
| 9 | `GB/T 1-2020` | part_series | DB 已知分部 [1]；候选 `GB/T 1.1-2020` 命中 | 可恢复（分部回退） |
| 10 | `GB/T 150-2024` | part_series | DB 已知分部 [1,2,3,4]；候选 `GB/T 150.1-2024` 命中 | 可恢复（分部回退） |
| 11 | `GB/T 567-2012` | not_found_genuine | 无别名候选、DB 无已知分部；normal-query not_found | 站点未收录 |
| 12 | `GB/T 713-2023` | part_series | DB 已知分部 [1..6]；候选 `GB/T 713.1-2023` 命中 | 可恢复（分部回退） |
| 13 | `GB/T 713-2025` | part_series | 候选 `GB/T 713.1-2025` 未收录 | 分部少年代未收录 |
| 14 | `GB/T 985-2008` | part_series | DB 已知分部 [1]；候选 `GB/T 985.1-2008` 命中 | 可恢复（分部回退） |
| 15 | `HG/T 20510-2014` | not_found_genuine | 无别名候选、DB 无已知分部；normal-query not_found | 站点未收录 |
| 16–39 | `HG/T 20570.1~24-1995`（24 条） | not_found_genuine | 分部写法本身；normal-query not_found（站点未收录该系列） | 站点未收录 |
| 40 | `HG/T 20646-1999` | part_series | DB 已知分部 [1..5]；候选 `.1-1999` 未收录 | 分部少年代未收录 |
| 41 | `HG/T 20646.1-1999` | not_found_genuine | 分部写法本身；normal-query not_found | 站点未收录 |
| 42 | `HG/T 21547-2016` | not_found_genuine | 无别名、无已知分部；normal-query not_found | 站点未收录 |
| 43 | `HG/T 21559-2013` | part_series | DB 已知分部 [1,2,3]；候选 `.1-2013` 未收录 | 分部少年代未收录 |
| 44 | `HG/T 21618-1998` | not_found_genuine | 无别名、无已知分部；normal-query not_found | 站点未收录 |
| 45 | `HG/T 3796-2005` | part_series | DB 已知分部 [1]；候选 `.1-2005` 未收录 | 分部少年代未收录 |
| 46 | `HG/T 3796.1-2005` | not_found_genuine | 分部写法本身；normal-query not_found | 站点未收录 |
| 47–50 | `JB/T 12514-2015` / `3223-1996` / `4711-2003` / `4736-2002` | not_found_genuine | 无别名、无已知分部；normal-query not_found | 站点未收录 |
| 51 | `JBZQ 4763-2006` | parse_ok_alias | 别名候选 `JB/ZQ 4763-2006` 探测 not_found | 站点未收录 |
| 52 | `JBZQ 6201-2003` | parse_ok_alias | 同上 | 站点未收录 |
| 53–57 | `NBSHT 137/538/586/599/636-20xx`（5 条） | parse_ok_alias | 别名候选 `NB/SH/T …`（含零填充试写）探测 not_found | 站点未收录 |
| 58 | `SG G1-2017` | not_found_genuine | 企业标准；无别名、无已知分部 | 站点未收录 |
| 59–67 | `SH/T 3010/3020/3040/3088/3221/3224/3405/3533/3541`（9 条） | not_found_genuine | 无别名；normal-query not_found（行标站点覆盖问题） | 站点未收录 |
| 68 | `SY/T 538-2012` | not_found_genuine | 无别名；normal-query not_found | 站点未收录 |
| 69 | `T/CCSAS 15-2022` | parse_ok_alias | 别名候选 `TCCSAS 15-2022`（含零填充）探测 not_found | 站点未收录 |
| 70 | `T/CCSAS 42-2023` | parse_ok_alias | 同上 | 站点未收录 |
| 71 | `T/CED 41002-2012` | not_found_genuine | 无别名；normal-query not_found | 站点未收录 |
| 72 | `T/ZZB 1455-2019` | not_found_genuine | 无别名；normal-query not_found | 站点未收录 |
| 73 | `WORD 3503-2017` | parse_fail_dirty | 非法前缀 WORD（不猜标准号） | 需数据清洗改名 |
| 74 | `WORD 3543-2017` | parse_fail_dirty | 同上 | 需数据清洗改名 |
| 75 | `YB/T 4001.1-2007` | not_found_genuine | 已是分部写法；normal-query not_found | 站点未收录 |

## 4. 生产验证命令（只读；由 lead 部署 0.265.0 后执行）

```bash
# ① 版本/健康（期望 version=0.265.0、schema_version=83）
curl -s http://<host>:9028/api/health

# ② 剩余空名基线（部署前后各跑一次）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT COUNT(*) FROM standard_validity WHERE COALESCE(std_name,'')='';\""

# ③ 分部回退数据源核对（应能看到 .1 等分部行）
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT standard_number FROM standard_validity
     WHERE standard_number LIKE 'GB/T 713.%' OR standard_number LIKE 'GB/T 985.%'
     ORDER BY standard_number;\""

# ④ 手动触发一轮回填（admin + CSRF），随后 5~15 分钟看任务历史
curl -s -X POST http://<host>:9028/api/validity/name-backfill/run -H 'Content-Type: application/json' -d '{}'
docker exec <container> sh -lc "sqlite3 -readonly /app/data/pilotstd.db \
  \"SELECT started_at,status,processed_count,succeeded_count,failed_count,skipped_count,summary
      FROM task_execution_history WHERE task_name='validity_name_backfill'
      ORDER BY id DESC LIMIT 3;\""

# ⑤ 分部回退/别名重试留痕（宿主 logs/ 或 docker logs 均可 grep）
grep -E '\[PART_FALLBACK\]|\[ALIAS_RETRY\]' <容器日志> | tail -40

# ⑥ 正常查询 API 复验（只读）：期望 GB/T 系列 matched 到 .N；别名行若站点收录则 matched
curl -s -X POST http://<host>:9028/api/query -H 'Content-Type: application/json' \
  -d '{"numbers":["GB/T 713-2023","GB/T 985-2008","GB/T 1-2020","GB/T 150-2024"],"run_id":"norm-verify"}'
```

**判据**：③ 能看到 `.1`；④ `succeeded_count` 覆盖 GB/T 分部系列；⑤ 出现 `[PART_FALLBACK]`；
剩余空名从 75 降到 ~71（成功 4 条、别名/脏数据 16 条仍保留，见下节）。

## 5. 别名表落地（v0.265.0）

| 原始写法 | canonical | 检索变体（原始最先） | 备注 |
|------|------|------|------|
| `ANSI/API`、`ANSI API`、`API STD`、`API SPEC` | `API` | `ANSI/API`、`API STD` | API 经 ANSI 承认；`API STD` 为站点噪音（P-04） |
| `BS EN` / `DIN EN` / `NF EN` | 各自 | `EN` + 其它成员国前缀 | 采纳族保留原前缀；检索时互查 |
| `BS EN ISO` / `DIN EN ISO` | `EN ISO` | `ISO`、`BS EN ISO`、`DIN EN ISO` | EN 等同 ISO；`-1` 是部分号 |
| `NBSHT` | `NB/SH/T` | `NBSHT` | 石油化工推荐性行标缩写 |
| `JBZQ` | `JB/ZQ` | `JBZQ` | 重型机械联合企业标准（历史，已转 JB/T） |
| `TCCSAS` | `T/CCSAS` | `TCCSAS` | 中国化学品安全协会团标；现行代号带斜杠 |

实现与接入点见 `docs/architecture/modules/query.md`「标准代号归一 + 有界重试 + 分部回退」；
单测：`tests/unit/core/test_std_code_alias.py`、`tests/unit/query/test_engine_alias_retry.py` 等。

## 6. 剩余风险 / 仍无法补名的类

1. **站点覆盖**（占多数）：`HG/T 20570` 全系列、`SH/T` 9 条、`JB/T 4 条`、`ANSI C78.81`、
   `DB65/T 8037-2025`、`T/ZZB 1455-2019` 等，normal-query 直接 `not_found`；需专门站点或能力书
   （行标站点 `cssn`/`hbba` 覆盖有限、`ttbz` 对部分团标未收录）。
2. **别名正确但站点无收录**：`ANSI API 610-2004`（api_webstore/iso_gov 均无）、`BS/DIN EN 1092.1-2018`、
   `NBSHT` 5 条（含零填充试写）、`JBZQ` 2 条、`T/CCSAS` 2 条。归一保证「写法对了」，不保证「站点有」。
3. **脏数据**：`" 19001-2020"`（前导空格、无代号）与 `WORD 3503/3543-2017` 不由代码猜，
   需改名（`WORD` 实际是文件名里的文档属性词，不是标准代号）。
4. **解析边界（本轮未改）**：多段前缀 + 连字符分部（`BS EN 1092-1-2018`、`EN 1092-1:2018`）
   `parse_std_number` 仍返回 None（75 条为空名的是点号写法 `1092.1`，可解析）；如后续需要可单列 lane。
5. **零填充编号**（`NB/SH/T 0137` vs `137`）：本轮只做了别名代号归一，未做编号零填充归一；
   探测显示零填充写法同样 `not_found`，暂不作为缺口。
