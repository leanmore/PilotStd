# 未结事项交付报告（2026-12-07，0.273.0 本地集成）

> 状态：**本地集成完成，未 push、未构建生产镜像、未部署**。总账见
> `docs/plans/2026-12-07-open-items-ledger.md`；触发项取证手册见
> `docs/ops/2026-12-07-open-items-trigger-runbook.md`。

## 一、范围

按用户 2026-12-07 总账 16 项 + 补充遗漏执行；不再使用“暂缓/后续观察/等需求”，
每项写清“谁/何时/怎么算完”。生产写入与 push 遵守签字边界。

## 二、结果

| # | 事项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 下一轮测量全链路 | 完成 | `scripts/ops/run_capability_measurement_round.py`：raw/`--live`→转换→upload→dry-run→`--apply --confirm` 才写→health 版本核对；默认绝不 apply |
| 1a | 测量脚本原生时间戳 | 完成 | artifact 顶层 `started_at/finished_at`；converter 优先原生，仅历史回退 filename+elapsed |
| 1b | 自动写回审批三档 | 完成 | 默认 dry-run；`--apply` 缺 `--confirm` exit 2；`--apply --confirm` 才用 op token |
| 2 | 能力书 30 天陈旧告警 | 完成 | `/api/health` 的 `capability_book.measured_at/age_days/stale`；`stale=true` → **207/degraded** |
| 3 | 备份保留最近 5 份 | 完成 | DB `BACKUP_KEEP=5`；能力书 `.bak` bootstrap + op apply 后**立即**裁剪；迁移快照不删 |
| 4 | GB/T 713.7-2023 去向 | 完成（在盘） | `Y:\standards\GBT 713.7-2023 …pdf` 1,547,184B / SHA256 `F1D6B7BC…`；`file_index` 无行（未索引） |
| 5 | Win 主题令牌 | 完成 | 生成器 legacy 回滚受控校验；`COLOR_SCHEMES` 为生成物派生 |
| 6 | Win 路由日志写程序目录 | 完成 | `router_v2_metrics.log_path()` 由 `host_paths.log_dir` 派生；只读 U 盘回退 `%APPDATA%` |
| 7 | Win 能力书版本比对 | 完成 | `platform/capability_book_bootstrap.py` 与 Docker 同规则；跨实现矩阵 35 例 |
| 8 | Win 语义色/布局硬编码 | 完成 | 四主题×20 键逐键=Web 令牌；布局走生成 `QSS_DIMS` |
| 9 | Win 文件监听只更新索引 | 完成 | `archive_callback` + 去抖/环终止/逐条 reason；`watchdog.auto_archive` |
| 10 | `/api/auto` 反代根路径 | 完成 | `X-Forwarded-Prefix`/`PILOTSTD_ROOT_PATH` + Web `VITE_BASE_PATH`；24 例 + 子路径构建 |
| 11 | 非 GB 下载适配器 | 完成 | `cqis_download` 真实下载 `DB50/T 950-2026` 218,475B/%PDF |
| 12 | 待确认 421 条 | 完成（说明保留） | 安全子集 dry-run **0 条可清**；421 分解 92/239/4/77/9；未写库 |
| 13 | D-03 新失败样本 | 触发即做（未触发） | 最近失败仍为 2026-12-02 `reason_code=auth/no_adapter`；不拿历史样本冒充新触发 |
| 14 | T-02 stage_metrics | 完成（历史取证） | `pipeline_runs id=118` `stage_metrics` 非空（scan/query/download/normalize） |
| 15 | cron↔cron 真重叠 | 触发即做（未触发） | 最近 skipped 仍为 2026-12-06 单飞锁 manual/cron（id=157463），无 cron↔cron |
| 16 | 单飞锁多副本 | 触发即做（未触发） | 当前单容器；多副本出现时按运行手册取证 |

## 三、验证

- `check_all.sh --fast --ci`：**exit 0**；
- 全量非 GUI pytest（线程超时、CI ignore 集）：**9462 passed / 23 skipped / 0 failed**（19m12s）；
- integration GUI：**1350 passed**（11m04s）；
- Web：type-check 通过、lint 0 error、vitest **1475 passed**、build 成功；
- 新增/相关跨 lane 测试：**289 passed**。

## 四、未完成 / 边界

1. **未 push、未构建生产镜像、未部署**；生产仍 v0.272.0；
2. #4 移动文件到规范目录并重扫 `file_index` 是生产写操作，需窗口（不改变“在盘”结论）；
3. #13/#15/#16 等待自然触发，按运行手册只读取证；
4. 集成分支 `release/open-items-0.273.0`，`VERSION=0.273.0`；push/合并/发版需用户签字。

## 五、下一步

1. 用户批准后 push → PR → CI 全绿合并 → 发布 v0.273.0；
2. 用户部署；部署后只读验证 health/ops/查询/聚合/启动日志；
3. 触发项出现时按运行手册执行并回写总账 J 节；
4. #4 写窗口另行安排。
