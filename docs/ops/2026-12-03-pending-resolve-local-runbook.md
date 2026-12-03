# 运行手册：`pending_resolve_local` 待确认安全子集核销（v0.259.0）

> 适用：待确认清单（`pending_lookup.status='pending'`）里「本地索引已有同号标准」的**安全子集**
> 核销为 `resolved_local_index`。框架与安全包络见 `docs/architecture/modules/maintenance.md`；
> 分类依据与生产清单见 `docs/ops/2026-12-03-pending-drift-inventory.md`
> （`pending_drift_classified.csv`，v0.256 权威字段快照）。
>
> **红线**：`apply` 会**写生产库**。流程固定为
> **dry-run 核对计数 → 用户手动确认 → 维护窗口 apply（自动备份）**；
> 禁止跳过 dry-run、禁止整批核销 719/811 行、禁止核销 `local_older_pending_newer`。
>
> 本 op **不删除任何行、不改 `reason`**：只把状态从 `pending` 推进到 `resolved_local_index`
> 并写 `resolved_at`，因此可逆（§5 一条 SQL 回滚）。

## 0. 前置核对（只读）

1. 版本：`GET /api/health` 的 `version` ≥ `0.259.0`（低于此值 `GET /api/maintenance/ops`
   里没有 `pending_resolve_local`）。
2. 角色：调用账号必须是 `admin`；写请求带 `X-CSRF-Token`（登录响应种 `csrf_token` cookie，
   前端自动回填；脚本需手动带）。
3. 前置事实：生产 `pending` 总数与安全子集计数应仍与 2026-12-03 清单同量级
   （811 / 391；偏差大说明又有新 pending 写入 → 以**本次 dry-run 返回值为准**，不可照抄旧数）。

```python
# 示例（Python + requests；凭证按 config/docker_creds.json 逐行读取，勿打印）
import requests

BASE = "http://<nas-host>:<port>"
s = requests.Session()
s.post(f"{BASE}/api/login", data={"username": USER, "password": PWD}, timeout=15)
H = {"X-CSRF-Token": s.cookies.get("csrf_token")}
```

## 1. 列出操作契约（只读）

```python
ops = {item["op_id"]: item for item in s.get(f"{BASE}/api/maintenance/ops", timeout=15).json()["ops"]}
print(ops["pending_resolve_local"])
# 期望：{"op_id": "pending_resolve_local", "risk_level": "medium", "mutates_db": true,
#        "backup_required": true, "dry_run_supported": true, "timeout_seconds": 120,
#        "categories": ["same_year_part_same", "local_newer"]}
```

## 2. 干跑（只读，签发一次性 `plan_token`）

```python
dry = s.post(f"{BASE}/api/maintenance/ops/pending_resolve_local/dry-run", headers=H, timeout=120).json()
print("plan_hash   =", dry["plan_hash"])
print("counts      =", dry["counts"])
print("items[:5]   =", dry["items"][:5])   # standard_number/name/category/reason/source_site
print("token TTL   =", dry["expires_in_seconds"])  # 600s 一次性
```

**预期输出（2026-12-03 生产清单口径，实际以本次 dry-run 为准）**：

| 计数 | 预期 | 含义 |
|------|------|------|
| `counts.checked` | 811 | 当前 `status='pending'` 总数 |
| `counts.planned_items` | **391** | 安全子集：`same_year_part_same` 384 + `local_newer` 7 |
| `counts.planned_updates` | **391** | 一行一次 UPDATE |
| `counts.by_category` | `{same_year_part_same: 384, local_newer: 7}` | 只含候选分类 |
| `counts.by_reason` | `{pending: 391}` | 原始 `reason` 归一（空串→`pending`；若历史行显式写 `already_local` 则该项非零） |
| `counts.excluded.by_category` | `{same_year_diff_part: 235, local_older_pending_newer: 4}`，另 `no_index_match`/`unparsable` **合计 92** | 235 留人工；92 为 `in_local_index=false`（按解析结果拆到两个分类） |
| `counts.excluded.by_reason` | `{file_missing: 80, archive_conflict: 9}` | 候选分类但原因不可核销 |
| `counts.excluded.local_older_pending_newer` | **4** | **绝不核销**的显式计数 |

**核对规则**：

- `planned_items` 必须落在安全子集口径（生产 480 − 原因排除 89 = 391），
  **不得**把 `same_year_diff_part` / `local_older_pending_newer` 计入；
- `excluded.local_older_pending_newer` 必须为 **4**（若变成其他值 → 停止，先人工核对清单）；
- 任一计数与预期差异大 → **停止**：说明 dry-run 之后又有写入或数据与清单快照不同，
  重新 dry-run 并复核，不要手工拼令牌（令牌与 `plan_hash` 绑定，服务端会重算）。

令牌有效期 600s、一次性；超时/已用/数据变化都需重新 dry-run。

## 3. 执行 apply（维护窗口；自动备份 + 审计）

```python
body = {"plan_token": dry["plan_token"], "confirm": True}
r = s.post(f"{BASE}/api/maintenance/ops/pending_resolve_local/apply", json=body, headers=H, timeout=300)
print(r.status_code, r.text[:500])
res = r.json()
print("applied_rows = ", res["applied_rows"])   # 期望 391
print("after        = ", res["after"])          # planned_updates 应为 0（幂等收敛）
print("backup_file  = ", res["backup_file"])    # <data>/backups/pilotstd_maintenance_pending_resolve_local_*.bak
```

执行前服务端会：重算计划比对 `plan_hash`（不一致 409 `plan_stale`）→ 抢单飞锁
（并发 409 `op_locked`）→ 备份库文件（失败即中止）→ `BEGIN IMMEDIATE` 内**再重算一次**
（防 TOCTOU）→ 逐行 `UPDATE ... WHERE id=? AND status='pending'` → 同事务写域审计
`PENDING_RESOLVE_LOCAL` → 应用后重新计划验证 `after=0`。

**全有或全无**：事务内任一行不再是 pending 或分类变化 → 409 `plan_stale` 整体回滚
（不会出现"核销一半"）。回滚后重新 dry-run 复核即可。

## 4. 验证（只读）

1. **幂等复核**：再次 dry-run，`counts.planned_updates` 必须为 **0**。
2. **状态分布**（只读 SQL）：

   ```sql
   SELECT status, COUNT(*) AS c FROM pending_lookup GROUP BY status ORDER BY status;
   -- 期望：pending 从 811 降到 420；新增 resolved_local_index = 391；其它状态不变
   ```

3. **审计**：域审计 `audit_logs.action='PENDING_RESOLVE_LOCAL'` 恰好 1 条，
   detail 含 `plan_hash` 与 `counts`（**不含标准号清单/路径**）；包络审计
   `MAINTENANCE_OP_APPLY` 一条（`applied_rows=391` / `backup_file`）。
   `GET /api/admin/audit?action=MAINTENANCE_OP_APPLY` 可查（admin）。
4. **任务历史**：`/monitor/tasks` 中 `maintenance_op_dry_run` / `maintenance_op_apply`
   各一条 `trigger=manual`、`status=success`（失败为 `error`，`error_message` 已截断）。
5. **周巡检联动**：`pending_not_closed` 组漂移应从 719 降到 328（719 − 391），
   下一轮 `data_reconcile` 报告可复核。

## 5. 回滚

| 场景 | 操作 |
|------|------|
| apply 返回 4xx/5xx（未执行或已回滚） | 数据未变；按错误码处置（§6），重新 dry-run |
| apply 成功但需要整体回退 | 用 `backup_file` 恢复（**先停写/停容器**），步骤同 `docs/ops/2026-11-30-maintenance-ops-runbook.md` §5 |
| 只回退核销状态（推荐，可精确逆） | 一条 SQL（见下），维护窗口内单事务执行并留审计 |

```sql
-- 整批回滚（行都还在，只回状态；建议同时写审计行，或在维护窗口由受控脚本执行）
UPDATE pending_lookup
   SET status = 'pending', resolved_at = ''
 WHERE status = 'resolved_local_index';
```

> 单行回滚：`UPDATE pending_lookup SET status='pending', resolved_at='' WHERE id=?;`
> **不要**用 `DELETE` 回滚（本 op 从不删行，删行会丢历史）。
> 回滚后重新 dry-run 应再次得到 391 项（可再次按流程执行）。

## 6. 错误码处置

| HTTP / `code` | 含义 | 处置 |
|---------------|------|------|
| 404 `op_not_found` | 版本 < 0.259.0 或 op 未注册 | 核对 `/api/health` 版本与 ops 列表 |
| 409 `plan_stale` | dry-run 后数据变了（含事务内二次校验失败） | 重新 dry-run，复核计数后再 apply |
| 409 `op_locked` | 同一 op 已有 apply 在跑 | 等前一个结束（令牌未被消费） |
| 409 `plan_token_expired` / `plan_token_invalid` / `plan_token_mismatch` | 令牌过期/已用/归属不符 | 重新 dry-run，用该 op 的令牌 |
| 422 `confirmation_required` | 未传 `confirm=true` | 补显式确认 |
| 500 `backup_failed` / `backup_unavailable` | 自动备份失败（库未改） | 查磁盘空间/权限后重试 |
| 500 `apply_timeout` | SQL 超 120s（已回滚） | 换维护窗口重试；持续失败则报告 |

## 7. 安全注意事项

- **不打印/落盘 `plan_token` 或密码**（一次性且 10 分钟过期，但仍属临时凭证）。
- 域审计 detail 只有 `plan_hash`/计数/分类，**不含标准号清单与路径**；计划明细只在
  dry-run 响应里（供人工核对）。
- 核销后 `pending_lookup` 行保留为 `resolved_local_index`：可追溯、可回滚；消费侧
  （`GET /api/pending`、Win/Web 卡片）只查 `pending`，因此不会继续展示。
  **新状态是否在维护页展示是后续 UI 需求，不在本 op 内改前端。**
- `local_newer`（生产 11 条中 7 条）仍是启发式：本地有更新版本不代表待确认那一版已入库；
  用户批准仅核销安全子集，**建议先抽样 5~10 条核对**再 apply。
- 本 op 不替你决定"是否该核销"：`same_year_diff_part`（235 条）与 4 条
  `local_older_pending_newer` 永远留人工，不要为提高"处理量"放宽判据。
