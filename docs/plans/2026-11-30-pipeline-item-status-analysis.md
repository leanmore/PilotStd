# 管道逐条状态 lane 任务包分析（颗粒度审计批次3 · D-01~D-06）

> 输入：`docs/plans/2026-12-01-granularity-acceptance-matrix.md`（docs/granularity-audit 分支）
> 批次3「下载/归档/规范化逐条状态」D-01~D-06；工作树 `feat/pipeline-item-status`（基于 origin/main 0.237.0）。
> 交付目标版本 0.242.0。**整合落定（2026-12-01）**：rebase 到 origin/main 0.242.0 后，
> 迁移号 v79 被主线 N-01 占用 → 顺延 **v80**，交付版本改 **0.243.0**（本文的 v79 即 v80）。

## 1. 问题归属

| ID | 问题 | 归属模块/文件 | 归属端点/页面 |
|---|---|---|---|
| D-01 | 归档/规范化失败类型恒 `unknown` | `pilotstd/manager/organize/organizer.py`、`facade/_organize_payloads.py`、`facade/_organize.py` | `archive_complete` / `normalize_failed` 通知明细 |
| D-02 | 收藏下载链无阶段细分/阶段时间 | `pilotstd/tasks/favorite_download.py`、`favorite_chain_processor.py`、`core/db/_migrate_v80*` | `GET /api/favorites`、收藏页 |
| D-03 | 下载失败分类生产覆盖率待验证 | `pilotstd/download/engine.py`（`_persist_task` 顺序）、`failure_queue.prepare_task_for_persist` | `task_queue.result_json` |
| D-04 | 下载队列页不展示逐条失败/原因 | `web/src/views/DownloadQueue.vue`、`docker/api/tasks.py` | `GET /api/tasks` |
| D-05 | 批级 `partial` 缺失 | `pilotstd/task/item_status.py`（派生）、`docker/api/archive.py`（收尾） | `GET /api/tasks/runs/{run_id}` |
| D-06 | 归档逐条结果非结构化 | `pilotstd/manager/organize/organizer.py`、`docker/api/archive.py` | `POST /api/archive`、归档通知 |

## 2. 类别聚合

- **状态模型类**（D-02/D-05 + 任务要求的逐条状态）：缺"一次运行 × 每条标准 × 每阶段"的事实源。
  同类潜在项：任务历史 T-01（批次4）、管道指标 T-02（批次4）——本 lane 只补 D-05 的批级派生，
  不重建任务历史表（避免与 T-01 冲突）。
- **失败分类类**（D-01/D-03）：失败出口各写各的文案。同类潜在项：查询失败 Q-03/Q-06
  （批次1）——本 lane 复用下载分类器口径，不重复建枚举。
- **逐条展示类**（D-04/D-06）：后端有数据但前端只展示计数。同类潜在项：归档回执视图、
  规范化结果页——本 lane 以统一 items 出口 + 通用明细表覆盖。

## 3. 改动面与依赖（冲突点）

| 文件/目录 | 说明 | 冲突风险 |
|---|---|---|
| `pilotstd/core/notification/` | 失败明细 4 列渲染 | **禁改**（notif-hardening 同文件）；本 lane 只备结构化数据 |
| `pilotstd/core/db/_migrate_v80_*.py` | 唯一迁移号 | 其它 lane 可能同批建迁移（N-01/T-01/T-02）；合并时按主线重排（已发生：v79 归 N-01，本 lane 顺延 v80） |
| `pilotstd/manager/facade/_organize.py` | G-010 警告档 | 只做等价替换，不增长行数 |
| `pilotstd/download/engine.py` | 逐条耗时 | G-010 基线 450，**不动**（逐条 duration 记 0，阶段时间用 `stage_history.at`） |
| `web/src/views/TaskView.vue` | G-010 警告档基线 472 | 抽出 `utils/pipelineRunView.ts` 抵消新增行数 |

## 4. 并行/串行判定

- 串行（关键路径）：迁移 v80 → 存储层 → 写入点 → API → 前端。
- 可并行：后端测试、前端组件、文档（互不依赖）。
- 与其它 lane：通知 builder（notif-hardening）串行（本 lane 只准备数据）；迁移号仲裁在整合点。

## 5. 验收方式

| 项 | 证明 |
|---|---|
| 状态机流转 | `tests/test_pipeline_item_status.py`（表驱动 12 态/阶段）+ `test_pipeline_items_api.py`（五阶段写入） |
| 失败分类 | `tests/test_archive_failure_types.py` + `test_pipeline_item_status.py`（文案/异常矩阵） |
| 批级 partial | `test_pipeline_item_status.py::test_batch_status_matrix` + `test_pipeline_items_api.py`（run 状态=partial） |
| API 契约/分页 | `test_pipeline_items_api.py`（404/422/分页/by_status 口径） |
| 前端渲染 | `DownloadQueue.test.ts`、`PipelineItemsTable.test.ts`、`PipelineBatchSummary.test.ts`、`pipelineRunView.test.ts` |
| 零回归 | 指定后端 24 个测试文件 307 passed；web 四件套；`check_all.sh --fast --guards --local` + `--ci` |

## 6. 门禁与约束预检

- G-010：新增文件均 <400 有效行；`_organize.py`/`TaskView.vue`/`engine.py` 不增长；
  超 80 行的函数拆"入口+落盘"（organizer、archive API、scan API）。
- G-013：`feat:` 带测试（6 个后端文件 + 4 个前端文件）。
- G-031：改 `pilotstd/manager/` → `docs/architecture/modules/manager.md`；改 `pilotstd/core/` →
  `docs/architecture/modules/core.md`；改 `pilotstd/download/` 未发生。
- G-040/G-047：新增文案全部走三语 i18n；内部日志逐行 `# i18n-allow`。
- G-050：写入失败一律 `safe_*` 捕获并记日志，不静默。
- G-051：`GET /api/pipeline/{run_id}/items` 只读 + admin，无审计写。
- G-052：文档只写真实端点/表名（`check_docs_drift.py --fix` 同步计数）。
- G-055：新样式只用既有令牌；不使用内联视觉字面量。
