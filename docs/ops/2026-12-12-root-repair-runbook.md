# 0.274.14 生产 repair runbook（2026-12-13 09:00）

> 严格五段；每段不符就停，不进入下一段。只跑 repair，不重跑 replace/rename。

## 1. 部署 v0.274.14

```powershell
Invoke-RestMethod http://192.168.1.18:9028/api/health | ConvertTo-Json
```

预期：`version` 以 `7bf04a6d` 开头（v0.274.14 提交）、`schema_version=91`。  
不符：停，先查部署镜像/版本，不跑 repair。

## 2. repair dry-run（只看）

```powershell
python scripts/ops/repair_27414.py
```

预期输出（逐行）：

```text
counts {"file_index": 3, "standards": 5, "planned_updates": 8}
file_index_delete 4127
file_index_delete 4189
file_index_delete 4093
standards_repoint 227
standards_repoint 465
standards_retire 1100
standards_retire 1034
standards_rehash 840
```

不符：停，不 apply，报差异。

## 3. 人工核 8 行

| 类型 | id | 预期动作 |
|---|---|---|
| file_index_delete | 4127 | 删除根 GB 50517 行 |
| file_index_delete | 4189 | 删除根 GBT 29463 行 |
| file_index_delete | 4093 | 删除根 AQ 6111 行 |
| standards_repoint | 227 | `local_path` → `GB 国家标准/GB 50517…pdf` |
| standards_repoint | 465 | `local_path` → `GB 国家标准/GBT 29463…pdf` |
| standards_retire | 1100 | `local_path=NULL` + `pending`（不删行） |
| standards_retire | 1034 | `local_path=NULL` + `pending`（不删行） |
| standards_rehash | 840 | 更新 AQ 新文件 `sha256/size/local_path` |

核对 `counts == {file_index:3, standards:5, planned_updates:8}` 且四类动作齐全；不符停。

## 4. repair apply（写）

```powershell
python scripts/ops/repair_27414.py --apply
```

预期：`apply 200`、`applied=8`、审计 `ROOT_CONSISTENCY_REPAIR`、备份文件存在。  
不符：停，记录返回体；不手工 SQL。

## 5. 五数 + 三点 + hash 只读核对

```powershell
python scripts/ops/repair_27414.py
```

预期：`counts {file_index:0, standards:0, planned_updates:0}`、`root 900`、`drift` 四项全 0。

五数：

| # | 项 | 期望 |
|---|---|---|
| 1 | 物理库内文件 | **2,522**（含 `_quarantine` 3 个旧版） |
| 2 | 库根直接文件 | **900** |
| 3 | 无登记（orphan） | **0** |
| 4 | 重复 | **0** |
| 5 | 缺件 | **0** |

三点：

```powershell
python -c "from pypdf import PdfReader; print(len(PdfReader(r'Y:\standards\GB 国家标准\GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf').pages))"
Test-Path 'Y:\standards\T 团体标准'
python -m pytest tests/test_q5_drawing_number_parser.py -q
```

预期：`125`、`True`、`3 passed`。

hash 只读（S5）：

```powershell
Get-FileHash 'Y:\standards\GB 国家标准\GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf' -Algorithm SHA256
Get-FileHash 'Y:\standards\AQ 安全生产\AQ 6111-2023 个体防护装备安全管理规范.pdf' -Algorithm SHA256
Get-FileHash 'Y:\standards\GB 国家标准\GBT 29463-2023 管壳式热交换器用垫片.pdf' -Algorithm SHA256
```

再查：

```powershell
Invoke-RestMethod -Method Post -Uri http://192.168.1.18:9028/query -ContentType 'application/json' -Body '{"sql":"SELECT id,file_hash FROM file_index WHERE id IN (3468,3775,3064)"}'
```

三者一致 → 记 S5 通过；不一致 → 记 **P2-23**，不阻断收口，写进报告，不在本窗口改代码。
