# 0.274.14 生产 repair runbook（2026-12-13 09:00）

> 严格五段；每段不符就停，不进入下一段。只跑 repair，不重跑 replace/rename。

## 1. 部署 v0.274.14

```powershell
curl.exe -sS http://192.168.1.18:9028/api/health
```

预期：`version` 以 `7bf04a6d` 开头（v0.274.14 提交）、`schema_version=91`。  
不符：停，先查部署镜像/版本，不跑 repair。

## 2. repair dry-run（只看）

```powershell
python scripts/ops/repair_27414.py
```

预期输出（逐行）：

```text
counts {"file_index": 0, "standards": 5, "planned_updates": 5}
standards_repoint 227
standards_repoint 465
standards_retire 1100
standards_retire 1034
standards_rehash 840
```

> **2026-12-13 09:03 变更**：启动校验清理了 3 条失效 `file_index`（4127/4189/4093），
> 无逐行审计（P1-11）；因此 dry-run 只剩 5 条 standards。原 8 行预期作废。

不符：停，不 apply，报差异。

## 3. 人工核 5 行

| 类型 | id | 预期动作 |
|---|---|---|
| standards_repoint | 227 | `local_path` → `GB 国家标准/GB 50517…pdf` |
| standards_repoint | 465 | `local_path` → `GB 国家标准/GBT 29463…pdf` |
| standards_retire | 1100 | `local_path=NULL` + `pending`（不删行） |
| standards_retire | 1034 | `local_path=NULL` + `pending`（不删行） |
| standards_rehash | 840 | 更新 AQ 新文件 `sha256/size/local_path` |

核对 `counts == {file_index:0, standards:5, planned_updates:5}` 且三类动作齐全；不符停。

## 4. repair apply（写）

```powershell
python scripts/ops/repair_27414.py --apply
```

预期：`apply 200`、`applied=5`、审计 `ROOT_CONSISTENCY_REPAIR`、备份文件存在。
不符：停，记录返回体；不手工 SQL。

## 5. 五数 + 三点 + hash 只读核对

```powershell
python scripts/ops/repair_27414.py
```

预期：`counts {file_index:0, standards:0, planned_updates:0}`、`root 900`、`drift` 四项全 0。

> **2026-12-13 09:10 apply 后实测**：`root 900`，`file_index_missing_on_disk=0`、
> `doc_index_missing_on_disk=0`、`disk_orphan_unregistered=0`；**`duplicate_sha256=3`**。
> 09:15 明细核对：3 组均为 `target + _quarantine/root_consistency`，源均为 `file_index`；
> 排除 `_quarantine` 后 `file_index` 1127 行、总 checked 2519、重复组 **0**。
> 判定为**检查口径错（未排除隔离区），不是 P2-23**；**根因是隔离文件被登记**
> （replace 留下 4342/4343/4344 三条 file_index），0.274.16 修三层；待单独修 `duplicate_checks`，
> 不据此改门禁。0.274.16 部署启动时由 `archive_reconcile` 清这三条并写
> `QUARANTINE_INDEX_REMOVED`；本 runbook 的 0.274.14 repair 不手写它们。

五数：

| # | 项 | 期望 |
|---|---|---|
| 1 | 库内文件（跳过 `_quarantine`/`.recycle`） | **2,519** |
| 2 | 库根直接文件 | **900** |
| 3 | 无登记（orphan） | **0** |
| 4 | 重复 | **0** |
| 5 | 缺件 | **0** |

> **口径**：2,519 是跳过 `_quarantine`/`.recycle` 后的库内文件数；裸递归会看到 2,522，
> 多出的是 3 个隔离旧版，属正常。不要用裸递归数否定 2,519。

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

---

## 第二段：0.274.15 合并/发版/部署（P2 收口后执行，不进明早窗口）

> 明早窗口只做上面 1–5 段；本段等 P2 五数/三点/S5/docs 补记全部完成后再开始。

### 1. 合并顺序

GitHub 按序 squash merge，**不换序**：

1. **#198** docs/audit + V2 台账 + runbook
2. **#199** hash_trust
3. **#200** 写侧一致性（V2-01/11/14/15/18）
4. **#197** TaskManager mount 测试

每合一个等 CI 绿；#200 合并时处理唯一冲突 `CHANGELOG.md`。

### 2. CHANGELOG 冲突解法

0.274.15 段落固定为：

```markdown
### Added
- hash_trust ...

### Fixed
- 站点配置 audit=True ...
- 公告三写事务 ...
- dedup 隔离 ...
```

`### Added`（#199 hash_trust）在前，`### Fixed`（#200 写侧一致性）在后。

### 3. VERSION 三处一致

```text
VERSION                 0.274.15
pilotstd/__init__.py    __version__ = "0.274.15"
CHANGELOG.md            ## v0.274.15
```

只打 **一个** tag：`v0.274.15`。

### 4. CI 绿 → tag → 部署

```powershell
git checkout main
git pull --ff-only
git tag v0.274.15
git push origin v0.274.15
```

等 Release 页可见、镜像构建完成，再部署；`/api/health` 应为 0.274.15 提交 + schema 91。

### 5. hash_trust dry-run（只读）

管理员会话调用：

```text
POST /api/maintenance/ops/hash_trust/dry-run
body: {}
```

预期：`counts.mismatches == 3`，清单只含：

- `file_index.id=3468`
- `file_index.id=3775`
- `file_index.id=3064`

**若报的不是这 3 条（数量或 id 不符）：停，不 apply，先对齐口径再继续。**

### 6. hash_trust apply → 再 dry-run

用第 5 步返回的 `plan_token`：

```text
POST /api/maintenance/ops/hash_trust/apply
body: {"plan_token":"...","confirm":true}
```

预期 `applied_rows=3`、审计 `HASH_TRUST_RECOMPUTE`。  
再跑一次 dry-run，预期 `counts.mismatches == 0`、`planned_updates == 0`。

### 7. 对账三查询仍为 0

```powershell
Invoke-RestMethod -Method Get -Uri http://192.168.1.18:9028/api/monitor/data-reconcile/preview
```

预期 `file_index_missing_on_disk / doc_index_missing_on_disk / disk_orphan_unregistered / duplicate_sha256` 四项 drift 均为 **0**。
