# 六维盘点：安全与并发（同批一页，2026-12-16）

> 基线：本地 `main` `59d738f9`（VERSION 0.275.2）；盘点对象为当前代码与本地/临时数据。
> 依据：`docs/plans/2026-12-15-next-audit-plan.md`；安全与并发同批先做，按约定做只读/本地验证，不写生产。
> 本页是 0.275.2 之后的第一批盘点结果；用户 2026-12-16 审阅认可，C-01 与 V4-05 纳入 0.275.3，
> O-01 补证后维持观察，后续维度按“崩溃恢复 → 性能 → 升级回滚 → Win 真机”顺序推进。

## 1. 结论摘要

| 维度 | 阻断 | 本轮新增需修 | 观察 | 主要证据 |
|---|---:|---:|---:|---|
| 安全 | 0 | 0 | 1（G-043 清单覆盖） | G-051/G-043/G-028 + 422 项 pytest |
| 并发 | 0 | **1（C-01）** | 0 | 20 线程锁探针 + 备份/索引探针 + 422 项 pytest |

- 安全侧：`G-051` 矩阵显示 **181 路由 / 113 前端调用，`write_without_admin=0`**；未发现高危越权、路径穿越、未登记写接口缺 CSRF 的证据。
- 并发侧：维护 op、`task_single_flight`、`backup_restore`、`data_reconcile`、`file_index/doc_index` 均通过 20 线程探针；**手动备份创建存在同秒文件名碰撞（C-01，需修）**。
- 422 项相关 pytest 全绿；已知存量 **V4-05**（并发 apply 409 时无审计/任务历史）纳入 0.275.3。

## 2. 安全矩阵

| 检查面 | 做法 | 结果 | 证据 |
|---|---|---|---|
| 后端路由 × 前端调用 × 权限 | `scripts/audit_api_matrix.py --check` | 181 路由 / 113 调用；`write_without_admin=0`、`admin_calls=58`、`unmatched=0`、`method_mismatch=0`、`unguarded_views=0` | `evidence/2026-12-16-security-concurrency/static-gates.txt` |
| 敏感端点审计接线 | `scripts/check_sensitive_endpoint_audit.py` | 4/4 通过、0 豁免；另有 82 条状态变更路由未登记进清单（门禁仅提示，列 O-01） | 同上 |
| 硬编码 `admin` 判断 | `scripts/check_g_028_no_hardcoded_admin.py` | PASS | 同上 |
| admin / user / guest 鉴权与写端点 | `pytest`（写端点/中间件/登录/安全用例） | 39 passed | `evidence/2026-12-16-security-concurrency/pytest-groups.txt` |
| 备份下载路径穿越、admin 门控 | `test_backup_auth.py`、`test_backup_download.py`、`test_api_backup_restore_p224.py` | 27 passed，`../`、编码穿越、非 admin 均拒绝 | 同上 |
| 维护 op dry-run/apply 令牌、错误码、审计 | `test_api_maintenance_ops.py`、`test_maintenance_ops.py` | 66 passed；token 单次消费、伪造/重放 409 | 同上 |
| 凭据脱敏/加密/日志响应 | `test_batch5_security.py`、`test_p0_security_endpoints.py`、`test_secrets_governance.py`、`test_security.py` | 加密配置、API key 只返回 `key_id`、通知 payload 不含凭据值；相关用例 pass | 同上 |
| 安全响应头、CORS、请求体上限 | 代码核对 `docker/middleware.py`、`docker/app.py` | 有 CSP/X-Frame-Options/HSTS/Referrer-Policy 等；未发现开放 CORS 配置；10MB 请求体上限 | 代码审阅（本批未新增动态抓包证据） |
| 生产只读暴露面 | 既有 0.275.2 只读验收（06:27） | `/api/settings/schema` 27 项、无 announcement key / client；`/api/settings` 无密钥段 | `docs/records/2026-12-16-027502-release-evidence.md` |

## 3. 并发矩阵

| 场景 | 造场景方式 | 结果 | 证据 |
|---|---|---|---|
| `maintenance_ops` apply 单飞 | 20 线程同时抢同一 op 锁；另测不同 op | 1 个获取、19 个 `op_locked`；不同 op 可并行 | `concurrency-probes.txt` #2；API 用例同批通过 |
| `task_single_flight` / cron+manual | 20 线程抢同一任务飞锁；现有 cron/manual overlap 用例 | 1 个获取、19 个拒绝；overlap 用例 pass | `concurrency-probes.txt` #1；`test_task_single_flight_runs.py` |
| `backup_restore` apply 单飞 | 20 线程进入恢复，桩阻塞首个 preflight | 1 个进入 preflight、19 个 `restore_in_progress`；API 映射 409 | `concurrency-probes.txt` #3；27 项备份/恢复用例 |
| `data_reconcile` 并发预览 | 20 线程对同一临时库 `run_reconcile(fix_safe=False)` | 20/20 返回报告（只读路径） | `concurrency-probes.txt` #4；12 项 reconcile 用例 |
| `file_index` / `doc_index` 双写 | 20 线程同库各写 20 条不同路径 | 20/20 ok，`file_index_count=20`、`doc_index_count=20` | `concurrency-probes.txt` #7 |
| `backup_create` 并发 | 20 线程调用 `create_backup`（桩 manager；不写审计）；另 20 线程 `Database.backup` 同路径 | 20 个成功响应但 **仅 1 个目标路径**；底层同路径备份 20/20、`integrity ok` | `concurrency-probes.txt` #5/#6；见 C-01 |
| 备份创建/恢复令牌单次性 | dry-run→apply 正常路径、伪造/重复 token | 用例 pass；恢复令牌不匹配/过期/重复拒绝 | `test_api_maintenance_ops.py`、`test_api_backup_restore_p224.py` |

## 4. 发现

### C-01（需修）手动备份创建同秒文件名碰撞

- **位置**：`docker/api/backup.py:163`（手动备份名 `pilotstd_manual_%Y%m%d_%H%M%S.bak`）。
- **现象**：20 个并发 `POST /api/backup/create` 在同一秒生成同一个目标路径：20 个成功响应，`unique_paths=1`（`C:\Temp\backups\pilotstd_manual_20261216_121138.bak`）。底层 `Database.backup` 同路径 20 线程实测 20/20 成功、`PRAGMA integrity_check=ok`、行数保留；**无损坏/无丢失**，但请求数与备份文件数不一致，审计与文件也无法一一对应。
- **最小修法**：文件名追加毫秒/随机后缀，或采用能力书备份已在用的“同秒冲突追加 `-N`”策略（参考 `pilotstd/monitor/capability_book_writer.py`）；补充同秒并发回归测试。
- **状态**：用户 2026-12-16 审阅决定纳入 0.275.3 修复；本页保留盘点原始结论。

### O-01（观察）G-043 敏感端点清单存在未登记状态路由（已补证）

- `G-043` 对已登记的 4 个敏感端点全部通过；门禁报告 **82 条状态变更路由未登记入清单**。逐条证据见
  `evidence/2026-12-16-security-concurrency/o01-unregistered-routes.csv`（82 行全量）：
  - 64 条：`@require_role("admin")` 明确 admin；
  - 12 条：AuthMiddleware 用户写白名单，会话 + CSRF + 用户自助域；
  - 1 条：`POST /api/notification/test-event`，会话 + `user_id` 依赖；不在用户写白名单，非 admin 由中间件拒绝（等效 admin）；
  - 2 条：`POST /api/query/debug`、`POST /api/system/update`，均有 `@require_role("admin")`；G-043 未解析 APIRouter 前缀，误显示为 `/debug`、`/update`；
  - 3 条：设计内公开——`POST /api/auth/register`（默认关闭，开启后 5/h 限流并审计成功/失败）、`POST /api/logout`（仅清当前 cookie/session，无特权状态）、`POST /api/notification/callback/{channel}`（callback_service 验签，坏签名 401）。
- 验证：相关 84 项测试通过（注册/回调验签/回调端点/test-event/G-043 提示用例，`pytest-groups.txt` J）。
- **判定**：82 条均具备会话/角色鉴权、签名校验或设计内公开控制，无“缺少角色或会话鉴权”的证据；
  维持观察。G-043 的清单/前缀解析噪声不属于本轮 0.275.3 修复范围，后续门禁治理可自动识别已鉴权路由。

### 存量 V4-05（已知，非本轮新增）

- 台账已有 `V4-05`：并发 apply 被 409 拒绝时无审计/任务历史（成功 2、失败 0）。本轮 20 线程维护 op 锁探针观察到 19 个 `op_locked` 拒绝，与存量描述一致；用户 2026-12-16 决定与 C-01 同版 0.275.3 修复，不重复立项。

## 5. 覆盖边界

- 已覆盖：API 权限/敏感端点/备份与恢复/维护 op/单飞锁/备份同秒/索引双写/reconcile 本地路径。
- 未在本批展开：崩溃注入、性能基准、升级回滚、Win 真机（后续维度）；本批没有对生产执行写操作。
- 安全头与 CORS 为代码核对；本批没有生产流量抓包或全量日志内容扫描。

## 6. 复现

```powershell
cd C:\Temp\wt-027500
python scripts/audit_api_matrix.py --check
python scripts/check_sensitive_endpoint_audit.py
python scripts/check_g_028_no_hardcoded_admin.py

# 测试分组见 evidence/pytest-groups.txt；探针输出见 evidence/concurrency-probes.txt
# 探针脚本为本轮临时文件（C:\Temp\audit_*_probe.py），不写生产
```

> 原始输出：`docs/audits/evidence/2026-12-16-security-concurrency/`。
