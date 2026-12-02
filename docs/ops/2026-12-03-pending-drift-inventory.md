# 待确认「本地已有仍 pending」分类清单（生产 v0.256 权威字段，2026-12-03）

> 数据源：`GET /api/pending`（`in_local_index` 与 matcher/巡检同口径）+ `file_index` 年份/分部对比。
> 结论先行：**不能整批核销**——大部分是「同代号+编号但本地是旧版/新版未下载」，不是重复。
> 用户决策：不自动核销；本清单供确认，后续维护 op（dry-run+批准+备份）仅处理安全子集。
> 明细 CSV：`pending_drift_classified.csv`。

## 总览

| 项 | 值 |
|---|---|
| pending 总数 | 811 |
| `in_local_index=true`（漂移候选） | **719** |
| 未知来源 | 688 |
| reason_key=file_missing | 189 |

## 按「本地年份 vs 待确认年份」分类（决定是否安全核销）

| 分类 | 数量 | 含义 | 建议 |
|---|---:|---|---|
| same_year_part_same | 469 | 本地已有同年同分部文件 | ✅ 可候选核销（仍需抽样） |
| same_year_diff_part | 235 | 同年但分部不同（如 4053.1 vs 4053.2） | ⚠️ 不建议自动核销 |
| local_newer | 11 | 本地版本比待确认更新 | ✅ 可候选核销（旧版待确认已被新版覆盖？需抽样） |
| local_older_pending_newer | 4 | 本地是旧版、待确认是新版（新版未下载） | ❌ 绝不能核销（核销=永不下载新版） |
| code_number_only | 0 | 仅同代号编号（年份缺失/异常） | ⚠️ 人工确认 |
| pending_year_unknown | 0 | 待确认标准号无年份 | ⚠️ 人工确认 |

## 按原因（reason_key）

| 原因 | 数量 |
|---|---:|
| already_local | 579 |
| file_missing | 131 |
| archive_conflict | 9 |

## 按来源

| 来源 | 数量 |
|---|---:|
| （未知来源） | 600 |
| csres | 111 |
| std_gov | 6 |
| ahbz | 1 |
| cssn | 1 |

## 建议的维护 op 处理范围（待批准）

1. 先只处理 **`same_year_part_same` + `local_newer`** 两类（安全子集），且排除 `archive_conflict`（9 条）与 `file_missing`（131 条）原因；
2. `local_older_pending_newer` **明确不核销**（否则新版永不入库）；
3. 其余 `same_year_diff_part`/`code_number_only`/`pending_year_unknown` 留人工抽查；
4. 操作走 0.236 维护框架：dry-run（计划数/样本）→ 你批准 → 自动备份 → 单事务 → 审计；
5. 核销状态建议新增机器值 `resolved_local_index`（保留原始 pending 行与时间，可回滚/可审计）。

## 备注

- 名单由只读 API/SQL 生成，未修改生产数据；
- `in_local_index` 只承诺「同代号+编号在索引存在」，**不承诺同版**——这正是 434/719 两个数字差异的来源（此前 434 是 SQL 字符串精确匹配的近似值，v0.256 运行时权威值为 719）。
