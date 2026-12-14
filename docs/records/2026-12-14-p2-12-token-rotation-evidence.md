# P2-12 token / password rotation evidence (2026-12-14)

> 只记录审计 id、哈希前缀与 HTTP 状态码；不落任何明文凭据。

## 1. 2026-12-13 轮换的执行证据

生产只读查询 `audit_logs`：

| audit id | action | timestamp | detail 关键字段 |
|---:|---|---|---|
| 15443 | `PASSWORD_CHANGE` | 2026-12-13 07:14:43 | `username=mystdpilot`, `sessions_revoked=10` |
| 15445 | `STATIC_TOKEN_REFRESH` | 2026-12-13 07:14:43 | `rotated_at=2026-12-13T07:14:43.658269+00:00`, `db_synced=true` |

`.env` / `config/docker_creds.json` 修改时间为 2026-12-13 15:14:43（本地 +08:00），与上述 UTC 时间一致。

## 2. 2026-12-14 复核：旧值失效、新值可用

- **新 token**（当前 `.env` 值，sha256 前 12 位 `bb864f071602`）：
  - `GET /api/announce/results?page=1&page_size=1`（`X-API-KEY: pst_<token>`）→ **200**
  - `GET /api/files?path=/standards` → **200**
  - `GET /api/backup/list` → **403**（令牌已认证，但静态令牌不是 admin 会话；不是 401）
- **旧 token**（从本地 DSH 会话日志中恢复的候选值，sha256 前 12 位 `fbdd591368f9`）：
  - 同样两个只读端点 → **401**
  - `GET /api/backup/list` → **401**
- **新密码**（当前 `.env` 值，sha256 前 12 位 `cdcbcf860a71`）：`POST /api/login` → **200**
- **旧密码**（候选值，sha256 前 12 位 `551bda92e15c`）：`POST /api/login` → **401**

结论：12-13 的轮换已执行且旧值失效、新值可用；本次复核只读，未再次轮换。
`notification_log` 中当时没有 `security_token_refreshed` / `security_password_changed` 行
（通知当时未启用/未配置），以 `audit_logs` 的两行为准。

## 3. 复现命令（不打印凭据）

- 只读 token 端点比较：节点脚本读取当前 `.env` 与本地 DSH 会话中的历史候选，仅输出
  `sha256 前缀 + HTTP 状态码`；不输出原始值。
- 审计查询：`POST /query` 查询 `audit_logs` id `15443`、`15445`。
