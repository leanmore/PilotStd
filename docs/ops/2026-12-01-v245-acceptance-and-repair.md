# v0.245 生产验收与数据修复执行记录（2026-12-01）

> 只读验收 + 一次受控维护操作（用户批准）。环境：`http://192.168.1.18:9028`；
> 凭证按 `config/docker_creds.json` 行读取；生产数据修复经 0.236 维护框架执行（自动备份+双审计）。

## 1. 版本与 Schema

| 项 | 值 |
|---|---|
| `/api/health` version | `ed8c27cc`（0.245.0） |
| schema_version | **81**（v79 通知 level / v80 pipeline_items / v81 任务链路） |
| 状态 | ok |

## 2. 查询：输入容错 + 结果四分类（实测 API）

输入：`["TSG 气瓶安全技术规程 23-2021", "GB/T 35081-2018", "气瓶安全技术规程"]`，带 `run_id`：

```json
{"total":3,"found":1,"not_found":1,"unrecognized":1,"failed":0}
```

| 输入 | 输出 | result_kind |
|---|---|---|
| `TSG 气瓶安全技术规程 23-2021` | `TSG 23-2021`（规范化） | matched |
| `GB/T 35081-2018` | — | not_found（未收录，不报 error） |
| `气瓶安全技术规程` | 原文保留 | unrecognized + name_only（引导名称搜索） |

> 0.246 起行级 `input_kind/raw_input` 全量回填（当前 matched/not_found 行为空，已排入下一个小版本）。

## 3. 聚合搜索（实测）

- `query_kind=number`；`stats.sites_detail` 3 站明细；
- 首条 item 内联：`downloadable=true`、`download_type=full_text`、`requires_hcno=true`；`rank_reason=active/downloadable`；
- 硬预算行为未回退。

## 4. 通知（生产抽样 50 条）

| 指标 | 结果 |
|---|---|
| body 空 | **0 / 20**（API 默认 20 条） |
| body 首行=标题 | **0** |
| level 分布 | info 12 / warning 2 / error 6 |
| 新文案示例 | `announcement_check_complete`：`通知投递：成功 0 · 警告 1 · 失败 0 / 公告抓取：新增 0 条` |
| N-05 脱敏 | 12-01 起新行 `error_msg LIKE '%bot%:%'` → **0** |

> `auto_backup` 失败提示仍见 warning（历史回填行）；0.246 起新行按三态（error/warning/info）产出。

## 5. 任务 / 链路可观测

- `/api/monitor/task-health`：18 任务，无 overdue/连续失败；
- `/api/monitor/pipeline-runs` 可读；`/api/pipeline/{run_id}/items` 可读（旧 run 无 items 属历史）；
- 备注：`pipeline_runs.stage_metrics` 需自动管道（定时扫描/批量）自然运行后复核；近 2 天生产仅 1 条自动 run，待下一周期补齐证据。

## 6. 数据一致性修复（apply 已执行，用户批准）

**dry-run**：`planned_items=11 / planned_updates=12`（favorite_done_path 10、favorite_orphan_record 1），unresolved=0。

**apply 结果**：

| 项 | 值 |
|---|---|
| applied_rows | **12** |
| before → after | 11 → **0** planned items |
| 备份 | `/app/data/backups/pilotstd_maintenance_data_repair_20261201_183131.bak` |
| 审计 | `audit_log_id=11903`（包络 + 事务内域审计） |
| 任务留痕 | `maintenance_op_apply` success（/monitor/tasks 可见） |
| 耗时 | 1975ms |
| 复跑巡检 | planned=0；仅剩 1 条 observe-only（`GB/T 713.7-2023` 索引漂移，需人工确认文件位置） |

**461 处不一致处置结论**：450 为 checker 口径误报（0.234 修正后真实只剩 1 条观察项）；10 条收藏路径 + 1 条公告外键已自动修复。未删除任何行、未改业务状态。

## 7. 企微菜单（A-27）

真机截图证据（前序轮次）：地址栏 `http://192.168.1.18:9028/pending?from=wecom&menu=pending`，参数可读、页面正确打开。
**运维规则**：升级/改菜单配置后必须「PUT 清快照 + POST sync」且以 `changed=true` 作为下发成功判据。

## 8. 遗留与下一步

| 项 | 状态 | 下一步 |
|---|---|---|
| `input_kind/raw_input` 行级缺失 | 已修（0.246 待部署） | 部署后抽样复核 |
| `auto_backup` 失败级别 | 已修（0.246 待部署） | 部署后等下一次备份触发复核 error |
| Q-07 名称查询引导 | 已实现（0.246 待部署） | 部署后验证可点击链接 `/aggregate?q=` |
| Telegram token 轮换 | 操作卡已交付（docs/ops/2026-12-01-telegram-token-rotation.md） | 用户执行后复核 error_msg 无明文 |
| D-03 下载失败原因生产覆盖 | 代码已实现 | 等新失败样本自然出现后抽样 |
| T-02 链路阶段指标 | 代码已实现 | 等自动管道下一周期运行后复核 stage_metrics |
| GB/T 713.7-2023 索引漂移 | 观察 | 人工确认文件是否改名/丢失 |
