# 能力书两轮实测输入（`measurements/`）

本目录存放**能力书回写维护 op（`capability_book_apply`）的输入文件**：每轮实测一个 JSON，
由 `rounds=[id1, id2]` 引用，按两轮聚合规则生成 `config/site_capabilities.yaml` 的
`status.measurement_*` 写回候选（先 dry-run 人工批准，再 apply）。

> **仓库不提交生产原始数据**：本目录只保留说明文档与测试夹具（测试用临时目录）。
> 生产文件由实测 lane 投放到**数据卷**：Docker 为 `/app/data/capability_measurements/<run_id>.json`
> （`data/` 挂载卷；**不放 `config/`**，config 是权威配置/人工可改，measurement JSON 是运行时数据）。

## 文件命名与定位

- 文件名 `<run_id>.json`（如 `adapter_capability_full_r2_20261206-093041.json`）；
- `rounds` 里写 `<run_id>`（可带 `.json` 后缀，服务端归一化）；
- 只允许本目录内的标识：带路径分隔符 / `..` / 非法字符 → 422 `rounds_invalid`；
- 两轮顺序：`rounds[0]` = 较早一轮（round1），`rounds[1]` = 较晚一轮（round2）；
  结束时间必须 ≥6 小时（同日连测无法覆盖站点波动）。

## 单轮 JSON 结构

```json
{
  "run_id": "adapter_capability_full_r2_20261206-093041",
  "round": "round2",
  "finished_at": "2026-12-06T09:30:41+08:00",
  "sites": {
    "hbba": {
      "exact": 3, "semi": 0, "miss": 0,
      "name_hit": 1, "name_miss": 0,
      "sample_size": 8, "measured_at": "2026-12-06"
    }
  }
}
```

- `finished_at` 优先，其次 `generated_at`，再其次文件名里的 `YYYYMMDD-HHMMSS` / `YYYY-MM-DD`
  （ISO 8601；无时区按 UTC；仅日期按 UTC 当日 00:00）；
- `sites` 可为 `site_id → 计数` 的映射，或 `[{"site_id": ..., ...}]` 列表；
- `exact/semi/miss` 必填非负整数；`name_hit/name_miss/sample_size` 可选；其他键忽略；
- **缺失站点不写该站**（不猜、不补默认值）。

## 聚合规则（唯一实现：`pilotstd/monitor/capability_measurement.py::aggregate_status`）

| 两轮情况 | aggregate.status | unstable |
|---|---|---|
| 都 exact | exact | false |
| 一 exact 一 semi（或都 semi） | semi | true |
| 任一 miss | miss | true |
| 任一轮缺失该站 | 不写该站 | — |

写回字段：`measurement_status=measured`、`measured_at`（较晚一轮日期）、`sample_size`
（较晚一轮 `sample_size`，缺省 = `exact+semi+miss`）、`measurement_round1/2`（原始计数 +
`source=run_id`）、`measurement_aggregate={status, unstable}`；**不改路由字段/站点集**。

## 使用（维护 op，不自动执行）

```bash
# 1) dry-run（人工审阅 sites_changed/unstable/diff，不写盘）
curl -X POST /api/maintenance/ops/capability_book_apply/dry-run \
  -H "Content-Type: application/json" \
  -d '{"rounds": ["report-2026-12-05-1554", "adapter_capability_full_r2_20261206-093041"]}'

# 2) 批准后 apply（携带 plan_token + confirm=true；op 内自动备份 + 原子写 + 热加载）
curl -X POST /api/maintenance/ops/capability_book_apply/apply \
  -H "Content-Type: application/json" \
  -d '{"plan_token": "<dry-run 返回>", "confirm": true}'
```

回滚：响应 `backup_path` = apply 前的 `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`；
覆盖回能力书后，`get_routing_service()` 会按 mtime 自动重载（无需重启容器）。
