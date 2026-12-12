# 0.274.14 生产 repair runbook（2026-12-13 09:00）

> 只跑 repair；不重跑 replace/rename。先 dry-run 8 个动作（3 条 file_index + 5 条 standards），
> 再 apply。用户口述“6 行”与实际枚举 8 行不一致，按枚举 8 行执行并在输出中逐行核对。

## 两步命令（禁止一条命令盲写）

```powershell
python scripts/ops/repair_27414.py
```

先人工核对 dry-run：`counts == {file_index: 3, standards: 5, planned_updates: 8}`，且四类行号与下表一致；不符就停，不执行下一步。

```powershell
python scripts/ops/repair_27414.py --apply
```

脚本本身不校验 dry-run 结果，必须人工核对后再加 `--apply`。

## dry-run 应列出的 8 个动作

| 类型 | id | 目标/动作 |
|---|---|---|
| file_index_delete | 4127 | 删除根 GB 50517 行 |
| file_index_delete | 4189 | 删除根 GBT 29463 行 |
| file_index_delete | 4093 | 删除根 AQ 6111 行 |
| standards_repoint | 227 | `local_path` → `GB 国家标准/GB 50517…pdf` |
| standards_repoint | 465 | `local_path` → `GB 国家标准/GBT 29463…pdf` |
| standards_retire | 1100 | `local_path=NULL` + `pending`（不删行） |
| standards_retire | 1034 | `local_path=NULL` + `pending`（不删行） |
| standards_rehash | 840 | 更新 AQ 新文件 `sha256/size/local_path` |

## 五数核对

| # | 项 | 期望 |
|---|---|---|
| 1 | 物理库内文件 | **2,522**（含 `_quarantine` 3 个旧版） |
| 2 | 库根直接文件 | **900** |
| 3 | 无登记（orphan） | **0** |
| 4 | 重复 | **0** |
| 5 | 缺件 | **0** |

另查：
- `root_consistency_repair` apply 返回 `applied_rows=8`，审计 `ROOT_CONSISTENCY_REPAIR`；
- `file_index` 1127 + `doc_index` 1392 = **2,519** 有效登记（3 条重复根行已删）；
- GB 50517：`standards` 只返回一条，`local_path` 在 `GB 国家标准` 下，sha256 与磁盘一致；
- 40 个图号：本地 parser 测试仍为 `None`（0.274.13 已修）。
