# 运行手册：受控远程维护操作（v0.236.0 首批 `data_repair`）

> 适用：**没有容器 SSH/Docker 通道**时，通过 admin API 远程执行数据完整性修复。
> 框架与安全包络见 `docs/architecture/modules/maintenance.md`；0.234 修复语义与生产取证见
> `docs/ops/2026-11-30-data-integrity-remediation.md`。
>
> **红线**：本手册的 `apply` 步骤会**写生产库**。必须先 dry-run 核对计数、在维护窗口执行、
> 确认自动备份文件已生成；禁止在非维护窗口/无备份的情况下 apply。

## 0. 前置核对（只读）

1. 版本：`GET /api/health` 的 `version` 必须 ≥ `0.236.0`（低于此值没有
   `/api/maintenance/ops*` 端点，`0.235.0` 会 404）。
2. 角色：调用账号必须是 `admin`；写请求必须带 `X-CSRF-Token`（登录响应会种
   `csrf_token` cookie，前端自动回填；脚本需手动带）。
3. 权限面：`GET /api/maintenance/ops` 应返回 `data_repair`
   （`mutates_db=true` / `backup_required=true` / `dry_run_supported=true`）。

```python
# 示例（Python + requests；凭证按 config/docker_creds.json 逐行读取，勿打印）
import json, requests

BASE = "http://<nas-host>:<port>"
s = requests.Session()
# 1) 登录（表单字段见 docker/auth.py::login）
s.post(f"{BASE}/api/login", data={"username": USER, "password": PWD}, timeout=15)
csrf = s.cookies.get("csrf_token")            # 供写请求使用
H = {"X-CSRF-Token": csrf}
```

## 1. 列出操作契约（只读，无副作用）

```python
ops = s.get(f"{BASE}/api/maintenance/ops", timeout=15).json()["ops"]
print(ops)
# 期望含 {"op_id": "data_repair", "risk_level": "medium", "mutates_db": true,
#         "backup_required": true, "dry_run_supported": true, ...}
```

## 2. 干跑：生成计划 + 领取一次性 `plan_token`（只读）

```python
dry = s.post(f"{BASE}/api/maintenance/ops/data_repair/dry-run", headers=H, timeout=120).json()
print("plan_hash =", dry["plan_hash"])
print("counts    =", dry["counts"])           # planned_items / planned_updates / unresolved / by_category
print("token TTL =", dry["expires_in_seconds"])  # 600s，一次性
print("unresolved=", dry["unresolved"][:5])   # 无唯一候选的行（如 GB/T 45779-2025 id=15）
print("observed  =", dry["observed"])         # 公告类只观察项（不修）
```

**核对口径（2026-11-30 生产快照）**：

| 计数 | 期望 | 含义 |
|------|------|------|
| `counts.planned_items` | **93** | 92 `favorite_done_path` + 1 `favorite_orphan_record` |
| `counts.planned_updates` | **94** | 孤儿项需双表改指（下载表 + 收藏表），故比项数多 1 |
| `counts.unresolved` | **1** | `favorite_downloads id=15`（GB/T 45779-2025 无唯一候选）——**不修**，人工确认 |
| `observed.announcement_matched_without_file.drift` | **1** | GB/T 713.7-2023 索引行疑似消失——**只观察** |

> 计数与预期不一致时**停止**：说明 dry-run 之后又有写入，或数据与 0.234 取证时不同。
> **不要**手工改计数/拼令牌——令牌与计划哈希绑定，服务端会重算。

令牌有效期 600s，**一次性**；超时/已用/数据变化都需要重新 dry-run。

## 3. 执行 apply（维护窗口；自动备份 + 审计）

```python
body = {"plan_token": dry["plan_token"], "confirm": True}
r = s.post(f"{BASE}/api/maintenance/ops/data_repair/apply", json=body, headers=H, timeout=300)
print(r.status_code, r.text[:500])
res = r.json()
print("applied_rows =", res["applied_rows"])     # 期望 94
print("after        =", res["after"])            # planned_updates 应为 0（幂等收敛）
print("backup_file  =", res["backup_file"])      # <data>/backups/pilotstd_maintenance_data_repair_*.bak
```

执行前服务端会：重算计划并比对 `plan_hash`（不一致 409 `plan_stale`）→ 抢单飞锁
（并发 409 `op_locked`）→ 备份库文件（失败即中止）→ 单事务逐行 UPDATE（`rowcount==1` 校验）
→ 同事务写域审计 `DATA_RECONCILE_REPAIR` → 应用后重新计划验证 `after=0`。

## 4. 验证（只读）

1. **幂等复核**：重新 `POST .../dry-run`，`counts.planned_updates` 必须为 **0**。
2. **审计**：`GET /api/admin/audit?action=MAINTENANCE_OP_APPLY`（或既有审计查询入口）应看到一条
   `op_id=data_repair` / `applied_rows=94` / `backup_file=...` 的记录；域审计
   `DATA_RECONCILE_REPAIR` 一条（detail 含完整 before/after 计划，**留作回滚依据**）。
3. **任务历史**：`/monitor/tasks` 中 `maintenance_op_dry_run` / `maintenance_op_apply`
   各有一条 `trigger=manual`、`status=success` 的记录（失败为 `error`，error_message 截断）。
4. **业务抽查**：`favorite_downloads` 中 done 行的 `local_path` 指向 `file_index` 现存路径；
   孤儿项 `favorite_downloads.record_id` 与 `user_favorites.record_id` 同指存活公告行。
5. **周巡检**：下一次 `data_reconcile` 告警应从 93 项降到 1 项未决 + 1 项观察。

## 5. 回滚

| 场景 | 操作 |
|------|------|
| apply 返回 4xx/5xx（未执行或已回滚） | 数据未变；按错误码处置（见 §6），重新 dry-run |
| apply 成功但结果需回退 | 用 `res["backup_file"]` 恢复（**先停写/停容器**）：备份是 SQLite 在线备份的完整快照 |
| 只想回退个别行 | 读域审计 `DATA_RECONCILE_REPAIR` 的 `plans[].updates[]`，按 `old` 逐条反向 UPDATE（单事务 + 审计） |

恢复生产库的具体步骤（容器内）：

```bash
# 维护窗口：先停应用容器（避免半写）
docker stop <container>
# WAL 模式：备份文件是完整快照，旧库的 -wal/-shm 必须一起移走
mv /app/data/pilotstd.db /app/data/pilotstd.db.failed-$(date +%Y%m%d%H%M%S)
rm -f /app/data/pilotstd.db-wal /app/data/pilotstd.db-shm
cp /app/data/backups/pilotstd_maintenance_data_repair_<ts>.bak /app/data/pilotstd.db
docker start <container>
# 验证：/api/health version + data_reconcile 报告 + 抽查行
```

> 没有容器通道时，备份文件可通过 `GET /api/backup/download/{name}`（admin）下载留档；
> 恢复文件本身仍需要文件系统访问（NAS 管理界面/SMB），**不在本框架能力内**。

## 6. 错误码处置

| HTTP / `code` | 含义 | 处置 |
|---------------|------|------|
| 401 | 未登录/会话过期 | 重新登录 |
| 403 | 非 admin / 缺 CSRF | 用 admin 账号；写请求带 `X-CSRF-Token` |
| 404 `op_not_found` | 未注册 op（或版本 < 0.236.0） | 核对版本与 `GET /api/maintenance/ops` |
| 409 `plan_token_expired` | 超过 600s | 重新 dry-run |
| 409 `plan_token_invalid` | 令牌不存在/已用/进程重启 | 重新 dry-run |
| 409 `plan_token_mismatch` | 令牌属于另一个 op | 用该 op 的 dry-run 令牌 |
| 409 `plan_stale` | dry-run 后数据变了 | 重新 dry-run 并复核计数 |
| 409 `op_locked` | 同一 op 正在执行 | 等前一个请求结束（令牌未被消费） |
| 409 `plan_conflict` | 应用到一半发现行已变（已回滚） | 重新 dry-run；排查是否有并发写入 |
| 422 `confirmation_required` | 未传 `confirm=true` | 补上显式确认 |
| 500 `backup_failed` | 备份失败（库未改） | 检查磁盘空间/权限后重试 |
| 500 `apply_timeout` | SQL 超预算（已回滚） | 换维护窗口重试；持续失败则报告 |

## 7. 安全注意事项

- **不要打印/落盘 `plan_token` 或密码**（令牌一次性且 10 分钟过期，但仍属临时凭证）。
- 审计 detail 只含计数/哈希/备份文件名，**不含路径清单**；计划明细只在 dry-run 响应与域审计里。
- 前端入口在「设置 → 系统管理 → 维护操作」卡片（admin 可见），交互为「干跑 → 查看哈希与计数 →
  确认执行」两步，执行后令牌作废、需重新干跑。
- 本框架**不替你决定是否该修**：`unresolved` 与 `observed` 项需要人工判定，不要为了提高
  "修复数"去放宽匹配规则。
