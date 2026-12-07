# 能力书两轮实测输入（`capability_measurements/`）

本目录说明存放**能力书回写维护 op（`capability_book_apply`）的输入文件**：每轮实测一个
JSON，由 `rounds=[id1, id2]` 引用，按两轮聚合规则生成 `config/site_capabilities.yaml` 的
`status.measurement_*` 写回候选（先 dry-run 人工批准，再 apply）。

> **v0.272.0 起：转换后的程序契约 JSON 随镜像发布并提交仓库**
> （`pilotstd/data/capability_measurements/<run_id>.json`，由
> `scripts/ops/convert_capability_measurements.py` 从 DSH raw 生成；**DSH raw 数据集不入库**）。
> 运行时读取**卷优先、镜像回退**：数据卷 `/app/data/capability_measurements/<run_id>.json`
> 优先，卷缺该文件时用镜像内置 `/app/pilotstd/data/capability_measurements/<run_id>.json`；
> 开机由 `docker/bootstrap_capabilities.py` 把镜像文件**只补不覆盖**地播种到数据卷
> （同名同 hash 跳过；同名不同 hash 记 ERROR 保留卷）。两处同名 hash 不同 → 422
> `measurement_conflict`（报两个路径，不猜）。
> **不放 `config/`**：config 是权威配置/人工可改，实测 JSON 是运行时数据。

## 文件命名与定位

- 卷文件名 `<run_id>.json`（如 `r2-20261206-093041.json`）；
- `rounds` 里写 `<run_id>`（可带 `.json` 后缀，服务端归一并去重；
- 只允许本目录内的标识：带路径分隔符 / `..` / 非法字符 → 422 `rounds_invalid`；
- 两轮先后按 `finished_at` 判定（**字段名不暗示先后**）：`rounds[0]` 是较早一轮、
  `rounds[1]` 是较晚一轮，结束时间间隔必须 ≥ 6 小时（同日连测无法覆盖站点波动）。
  聚合内部仍按时间排序：`measurement_a`=较早、`measurement_b`=较晚。

## 单轮 JSON 结构（v0.272.0）

```json
{
  "run_id": "r2-20261206-093041",
  "started_at": "2026-12-06T09:30:41+08:00",
  "finished_at": "2026-12-06T09:33:33.688000+08:00",
  "inferred": true,
  "timestamp_source": "artifact-filename adapter_capability_full_r2_20261206-093041.json；finished_at = started_at + sum(elapsed_ms)=172688ms（串行实测）",
  "sites": {
    "hbba": {
      "exact": 3, "semi": 0, "miss": 0,
      "name_hit": 1, "name_miss": 0,
      "sample_size": 4, "measured_at": "2026-12-06"
    }
  }
}
```

- `started_at`/`finished_at`：ISO 8601 **带时区**；`finished_at` 是轮次先后/间隔唯一判据
  （另兼容旧字段 `generated_at` 与文件名时间，按推导处理并标 `inferred=true`）；
- `inferred=true` 表示时间戳**由运行记录推导**而非 raw 自带；`timestamp_source` 写明口径；
- `sites` 可为 `site_id → 计数` 映射，或 `[{"site_id": ..., ...}]` 列表；
- `exact/semi/miss` 必填非负整数；`name_hit/name_miss/sample_size` 可选；其他键忽略；
- **缺失站点不写该站**（不猜、不补默认值）。

## 时间戳口径（**禁止使用文件 mtime**）

`scripts/ops/convert_capability_measurements.py` 按主控 2026-12-07 规则生成：

1. raw 自带 `started_at`/`finished_at` → 原样使用，`inferred=false`；
2. raw 没有 → 用 DSH 运行记录（artifact 文件名里的启动时间，如 `..._20261207-121024.json`
   → `2026-12-07T12:10:24+08:00`，本机 Asia/Shanghai）作 `started_at`，
   **`finished_at` = `started_at` + 各行 `elapsed_ms` 之和**（串行实测，耗时累加），
   `inferred=true`，`timestamp_source=artifact-filename+elapsed_ms`；也可 `--started-at` 显式给出；
3. 无运行记录可用 → **转换失败**（不用转换时刻兜底、不用 mtime）。

> **口径偏小**：站点间间隔/重试等待未计入，`elapsed_ms` 求和一般小于真实耗时，因此推导出的
> `finished_at` 只能当**下界**（不是精确结束时刻）；6h 判据不受影响（差几分钟不改变结论）。
>
> **P1 已闭环（2026-12-07）**：`measure_adapter_capabilities.py --live` 从下一轮起把
> `started_at`/`finished_at`（ISO 8601 带 +08:00）**直接写进 artifact 顶层**（`try/finally`
> 保证中途失败也尽量落盘），转换脚本优先原样使用 → `inferred=false`。上面的
> 「文件名 + elapsed 推算」只保留给**历史 artifact**（本批 `r2`/`r1b` 即此类，`inferred=true`）。
> 验收：`tests/test_measure_adapter_capabilities_artifact.py` 断言 runner 产物含原生时间戳
> （失败路径也写）；`tests/test_convert_capability_measurements.py::TestArtifactMetadata`
> 断言原生时间戳优先、元数据键不计入 24 站。

## 本批正式文件（2026-12-07）

| 文件 | 角色 | started_at（inferred） | finished_at（inferred） | 计数 |
|---|---|---|---|---|
| `r2-20261206-093041.json` | **measurement_a**（较早） | 2026-12-06T09:30:41+08:00 | 2026-12-06T09:33:33.688000+08:00 | exact 45 / semi 14 / miss 13；名称 hit 12 / miss 12 |
| `r1b-20261207-121024.json` | **measurement_b**（较晚） | 2026-12-07T12:10:24+08:00 | 2026-12-07T12:12:13.445000+08:00 | exact 48 / semi 15 / miss 9；名称 hit 12 / miss 12 |

两轮 `finished_at` 间隔 **26h38m39.757s**（≥6h 判据满足），`inferred=true`（时间戳来源见
`timestamp_source`）。`r1b` 是 round1 的重跑（原 round1 raw 已丢失，replay 只作排查、
不进镜像），因此墙上时钟晚于 r2——字段名不再暗示先后，a/b 由时间排序。

## 聚合规则（唯一实现：`pilotstd/monitor/capability_measurement.py::aggregate_status`）

| 两轮情况 | aggregate.status | unstable |
|---|---|---|
| 都 exact | exact | false |
| 一 exact 一 semi（或都 semi） | semi | true |
| 任一 miss | miss | true |
| 任一轮缺失该站 | 不写该站 | — |

写回字段（**只动 `status.*` 测量口径**）：`measurement_status=measured`、`measured_at`
（较晚一轮）、`sample_size`（较晚一轮 `sample_size`，缺省 = `exact+semi+miss`）、
`measurement_a`/`measurement_b`（每块带 `run_id`/`started_at`/`finished_at`/`inferred` +
`exact/semi/miss/name_hit/name_miss/sample_size/measured_at`；a=较早、b=较晚）、
`measurement_aggregate={status, unstable}`；**不改路由字段/站点集**。

## 上传接口（v0.272.0）

```bash
curl -X POST /api/maintenance/uploads/r2-20261206-093041 \
  -H "Content-Type: application/json" -H "X-CSRF-Token: <token>" \
  --data-binary @r2-20261206-093041.json
```

- admin + CSRF；`run_id` 白名单 `[A-Za-z0-9._-]`，拒绝 `..`/路径分隔符；
- body 为单轮 measurement JSON；若 body 带 `run_id` 必须与路径一致（否则 422 `run_id_mismatch`）；
- 结构校验复用回写 op 的同一实现；同名同 hash → 幂等成功（`duplicate=true`，不重写）；
  同名不同 hash → **409 `measurement_exists`**（不覆盖既有证据）；
- 原子写入数据卷；审计 `CAPABILITY_MEASUREMENT_UPLOAD`。

## 使用（维护 op，不自动执行）

```bash
# 1) dry-run（人工审阅 sites_changed/unstable/diff，不写盘）
curl -X POST /api/maintenance/ops/capability_book_apply/dry-run \
  -H "Content-Type: application/json" \
  -d '{"rounds": ["r2-20261206-093041", "r1b-20261207-121024"]}'

# 2) 批准后 apply（携带 plan_token + confirm=true；op 内自动备份 + 原子写 + 热加载 +
#    顶层 book_version = max(当前,镜像)+1）
curl -X POST /api/maintenance/ops/capability_book_apply/apply \
  -H "Content-Type: application/json" \
  -d '{"plan_token": "<dry-run 返回>", "confirm": true}'
```

回滚：响应 `backup_path` = apply 前的 `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`；
覆盖回能力书后，`get_routing_service()` 会按 mtime 自动重载（无需重启容器），
`book_version` 一并回滚（重启 bootstrap 会按镜像/卷版本重新比较）。

## 下一轮全链路（一条命令，2026-12-07 起）

`scripts/ops/run_capability_measurement_round.py` 是**唯一入口**：测量（或复用 raw）→
转换（原生时间戳优先）→ upload → dry-run →（显式模式）apply → 读 `/api/health` 核对版本。

```bash
# 默认档：只做 测量/转换/upload/dry-run，绝不 apply（人工先审 diff）
PILOTSTD_ADMIN_USER=admin PILOTSTD_ADMIN_PASSWORD=*** \
python scripts/ops/run_capability_measurement_round.py \
  --base-url http://127.0.0.1:8000 \
  --live --sites all --run-id r3-20261208-093000 \
  --pair-with r1b-20261207-121024 \
  --artifact-dir C:/Temp

# 批准后（第二遍，输入不变）：--apply --confirm；apply 由 op 备份/回滚/审计
... --apply --confirm
```

- `--raw <已有 raw JSON>` 与 `--live` 二选一（重放/补跑用 `--raw`）；
- `--pair-with` 是**较早一轮**的 run_id（op 要求两轮间隔 ≥6h；顺序反了 422
  `rounds_order_invalid`，脚本不猜）；
- admin 凭证只从 `PILOTSTD_ADMIN_USER`/`PILOTSTD_ADMIN_PASSWORD` 环境变量读取，
  **不回显、不落盘**；upload 走 admin+CSRF，apply 走一次性 `plan_token`；
- 退出码：0 成功；1 链路失败（HTTP/数据/health 不一致）；2 参数/环境不可用。

### 审批边界三档（#1b，脚本写死）

| 档 | 参数 | 行为 | 硬约束 |
|---|---|---|---|
| ① 自动 dry-run（默认） | 不传 `--apply` | 测量/转换/upload/dry-run | **绝不 apply**；不打印凭证 |
| ② 人工 confirm | `--apply`（不带 `--confirm`） | 打印"需人工确认"与下一步命令 | **exit 2**；无静默 apply 路径 |
| ③ 自动 apply | `--apply --confirm` | 复用同一 dry-run 的 `plan_token` 调 apply，成功后查 health | 备份/回滚/审计由 op 负责 |

`--dry-run-only` 是默认档的显式写法，与 `--apply` 互斥；`--confirm` 单独出现 → exit 2。
受控测试：`tests/test_run_capability_measurement_round.py`（临时 FastAPI 应用 + 临时目录，
覆盖 no-change / changes / upload conflict / apply 后 `book_version` 递增且 health 可查 /
凭证不出现在输出）。

## 能力书陈旧告警（`/api/health`，30 天，只读）

`GET /api/health` 的 `capability_book` 在 v0.272.0 字段之外新增三个**只读**字段（2026-12-07）：

```json
"capability_book": {"version": "20261207.1", "source": "volume", "valid": true,
                    "measured_at": "2026-12-07", "age_days": 0, "stale": false}
```

- `measured_at` = 能力书 `sites[].status.measured_at` 中**最新**日期（无合法值 → null）；
- `age_days` = 今天 − **`book_version` 日期与 `measured_at` 中较旧者**（未来日期钳到 0）；
- `stale = age_days > 30`（阈值常量 `docker/api/health.py::CAPABILITY_STALE_DAYS=30`）；
  两者都取不到 → `stale=age_days=null`（不可判定，不伪装成 false）；
- **30 天依据**：能力书是路由事实源（反爬/命中率随时间漂移），月度未刷新「账本版本或测量证据」
  即告警；取「较旧者」= 任一侧陈旧都触发（保守口径）。改阈值只改上述常量并同批改本节。
- **告警信号**：`stale=true` 时 `/api/health` 返回 **207 / degraded**（Docker healthcheck 仍 <400，不重启；外部监控可据此告警）；正常 200；不写库、不新增表/迁移。
- **通知事件：本批不新增（决定性关闭）**。依据：通知事件层由 `EventSpec` 白名单 + G-045
  （i18n/e2e/审计/术语四件套）强制，`D-45` 裁定「不新增、不重命名、不删除」事件；现有
  `system_health` 无通用"能力书陈旧"位（`data_reconcile_alert` 语义不覆盖）。替代：health
  字段可被外部监控轮询；**不得**在 health 读路径发事件（高频调用会刷屏）。
- 触发验证：造 `book_version: "20200101.1"` 的临时能力书 →
  `tests/test_api_health_cache_endpoints.py::TestCapabilityBookStale` 断言 `stale=true`、
  `age_days>30`，且旧版本触发 207/degraded。

## 能力书备份保留（最近 5 份，2026-12-07 起）

- 能力书 `.bak.<YYYYMMDDHHMMSS>` 与 DB 定时备份统一为**最近 5 份**（第 6 个出现时删 mtime 最旧）；
- 裁剪点两处、同规则：`docker/bootstrap_capabilities.py::_prune_capability_backups`（镜像更新覆盖时）
  与 `pilotstd/monitor/capability_book_writer.prune_backups`（op apply 每次备份后**立即**裁剪，
  不等重启）；两处均只保留最近 5 份；
- 只匹配 `<卷文件名>.bak.*`：迁移快照 `pre_migration_*`、未知文件、`.tmp` **一律不删**；
  少于 6 份 / 目录缺失/不可读 → 零删除、零报错（记 warning）；
- 测试：`tests/test_bootstrap_capabilities.py::TestCapabilityBackupRetention`、
  `tests/test_capability_book_writer.py::test_prune_backups_keeps_latest_five`、
  `tests/test_backup_retention.py`（DB 侧默认保留 5 + 第 6 个删最旧）。
