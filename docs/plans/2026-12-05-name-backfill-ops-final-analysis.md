# 0.267 名称回填运维收口 —— 任务包分析（lane `fix/name-backfill-ops-final`）

> 依据：AGENTS.md §0.0/§0.1（先分析后动手）。范围严格限定用户拍板三件事（A 手动触发任务历史、
> B 分部语义回退不依赖 `file_index`、C 3 条脏数据清洗维护 op）+ D 版本/门禁/文档。
> 工作目录 `C:\Temp\wt-0267`（基于 origin/main `d8ce4c9e` = 0.266.0，schema 83）。

## 1. 问题归属

| # | 问题 | 归属模块/入口 | 关键文件 |
|---|------|---------------|----------|
| A | 手动触发 `POST /api/validity/name-backfill/run` 执行成功但不落 `task_execution_history` manual 行 | docker 手动触发 → api/validity.py → docker/name_backfill_trigger.py → docker/scheduler.py 的 `_backfill_validity_names(trigger="manual")` → `pilotstd/core/task_status.observe_task_run` → `pilotstd/core/task_history.write_execution_record` | `docker/name_backfill_trigger.py`、`docker/name_backfill_trigger.py`、`docker/scheduler.py:337-357`、`pilotstd/core/task_status.py:331-353`、`pilotstd/core/task_history.py:56-118` |
| B | 分部回退只认 `file_index`/`standard_validity` 已有分部行；生产无 `GB/T 713/985` 分部分行 ⇒ 不触发；且不允许把「第1部分…」名称直接写成基号名称 | `pilotstd/core/validity_checker_support.make_part_lookup` + 回填链路 `pilotstd/core/validity_name_backfill.py`；schema `standard_validity` | `validity_checker_support.py`、`validity_name_backfill.py`、`db/_constants.py`、新增 `db/_migrate_v84_*.py`、新增 `validity_part_family.py` |
| C | 3 条脏数据（` 19001-2020` 前导空格、`WORD 3503-2017`、`WORD 3543-2017`）需要可回滚清洗 | 受控维护操作框架 `pilotstd/monitor/maintenance_ops.py` + 新增 op 实现；API 复用既有 `POST /api/maintenance/ops/{op_id}/dry-run|apply` | 新增 `pilotstd/monitor/validity_dirty_cleanup.py`、`maintenance_ops.py` 注册 |
| D | 版本/门禁/文档 | VERSION、CHANGELOG、`docs/architecture.md`、`docs/architecture/modules/{core,maintenance,monitor}.md`、`08/26/27`、runbook、capabilities | 见 §3 |

## 2. 类别聚合

- **类 A「观测落库可靠性」**：不只名称回填——所有 `observe_task_run`/`capture_task_error` 的写库失败
  都只 `logger.exception` 吞掉（`task_status._record`），且 `task_history._get_db()` **每次写库新建
  `Database`**（每次跑 pragma + 迁移 checksum 校验 + 新开连接）。同类潜在点：maintenance op 的
  dry-run/apply、backup_drill 手动入口、cron 全部任务；本次在唯一写入口修复，类内全覆盖。
- **类 B「分部系列可推导性」**：`make_part_lookup` 只认 DB 实证分部；同类点是 `_single_retry`
  的正常查询回退（保持不扩，避免放大全量查询请求）。本次只在**回填链路**加「有界 `.1` 语义候选
  + 族名推导 + 来源标记」，normal-query 行为不变（用户边界：不盲拼任意 part 数量）。
- **类 C「脏数据清洗」**：用户列举 3 条是样本；plan 用**模式识别**（前后空格 / `WORD ` 前缀 /
  代号缺失且仅数字）扫全表，任何命中都进计划并逐行列出，不猜标准号、不改其他行。
- **D「版本面」**：迁移 v83→84、schema 计数、模块文档、capabilities 重生成、门禁链。

## 3. 改动面与依赖（共享文件 = 未来冲突点）

- 共享：`pilotstd/core/db/_constants.py`（+1 版本、+1 注册导入）、`pilotstd/core/task_status.py`、
  `pilotstd/core/task_history.py`、`pilotstd/core/validity_name_backfill.py`、
  `pilotstd/monitor/maintenance_ops.py`、`docs/architecture/modules/core.md`（G-048 计数）、
  `docs/onboarding/18-schema-migrations.md`（G-052 迁移数 39→40）、capabilities registry。
- 新增（无冲突）：`pilotstd/core/validity_part_family.py`、`pilotstd/core/task_history_fallback.py`、
  `pilotstd/core/db/_migrate_v84_validity_std_name_source.py`、
  `pilotstd/monitor/validity_dirty_cleanup.py`、测试 5 个文件、runbook。
- 依赖：B 的 v84 必须先于 `write_std_name(source=...)` 与新迁移测试；C 依赖框架既有注册顺序；
  A 独立。三者串行实现（同一 worktree 单写者），文档/D 在最后一次性整合。

## 4. 并行/串行判定

- 本 lane 单写者：B → A → C → D 串行（共享 `core` 文档/门禁，避免自冲突）。
- 可与其它 lane 并行的部分：无（用户已限定本 lane 范围；文档冲突只在本分支解决）。

## 5. 验收方式

| # | 判据 |
|---|------|
| A | 真实后台线程经 `trigger_name_backfill_now()` 后 `task_execution_history` 出现 `task_name='validity_name_backfill', trigger='manual'` 行（counts/summary 与 cron 同口径）；写库失败时：重试 → 新连接直写 → 落补偿 spool + ERROR（非静默），`flush_execution_record_spool()` 可补写；cron 行 trigger 仍 `cron`；异常/导入失败路径也有 manual error 行；测试断言不用 skip/xfail |
| B | 族名剥离（第1部分 / 第N部分 / 多语 / 无后缀 / 尾部仅“第N部分”）；`.1` 候选命中→写族名+`std_name_source='sub_part_inferred'`；命中但族名不可推导→不写、`sub_part_name_unresolvable`；未命中→`index_missing_part`，两者都进 stats 与 task summary；迁移 v84 幂等/旧库升级/回滚 SQL；GB/T 713 用生产真实名称字符串（不联网） |
| C | plan 只命中 3 条模式（含真实脏值字符串）、正常标准号 0 命中；apply 只删计划行、幂等、审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` + 自动备份 + 单事务；dry-run 输出 id/原值/动作供用户批准 |
| D | VERSION 0.267.0、CHANGELOG、schema 84；ruff/mypy/G-010/G-012/G-013/G-031/G-047/G-048/G-052/docs drift；`check_all --fast --ci` 通过；不写生产 |

## 6. 门禁与约束预检

- **G-010**：`docker/scheduler.py` 已 495 有效行（警告档基线 496）——本 lane **不增长**该文件
  （A 的修复落在 task_status/task_history 新模块）；`validity_name_backfill.py` 390 行，增量控制在
  警告档且不超 500；新增逻辑拆到 `validity_part_family.py`、`task_history_fallback.py`、
  `validity_dirty_cleanup.py`（新文件，<400）。
- **G-012**：新 SQL 列必须真实存在（v84 列 `std_name_source`）；注释中文 + 密度。
- **G-013**：`fix:` 带测试（A/B 均有新增测试）。
- **G-031**：改 `pilotstd/core/` → `docs/architecture/modules/core.md`；改 `pilotstd/monitor/` →
  `docs/architecture/modules/monitor.md`/`maintenance.md`；`docs/architecture.md`/`08`/`26`/`27` 同批。
- **G-047**：新增 Python 代码里的用户可见中文走 i18n 或行内 `# i18n-allow`；新文件默认英文日志。
- **G-048**：`docs/architecture/modules/core.md`「子模块数」随新增 `.py` 同步。
- **G-052**：`18-schema-migrations.md` 迁移数 39→40、`04-data-model.md`/`architecture.md` schema 83→84；
  新增 op 无新路由（复用既有 ops 端点）⇒ 不新增 API 路径。
- **G-055 前端**：无前端改动。
- 迁移 checksum：只**新增** v84 迁移文件，不改历史迁移源码（P-106）。
