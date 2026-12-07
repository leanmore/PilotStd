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
> **P1 待办（不阻塞本批）**：下一轮起让实测脚本自己把 `started_at`/`finished_at` 写进 artifact
> JSON（转换脚本届时原样透传、`inferred=false`），不再靠文件名+elapsed 推算。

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
