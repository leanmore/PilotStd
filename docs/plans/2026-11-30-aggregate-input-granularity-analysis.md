# 任务包分析：聚合搜索输入形态与站点级颗粒度（2026-11-30）

> lane：`feat/aggregate-input-granularity`（worktree `C:\Temp\wt-agginput`，基线 origin/main=0.235.0，目标 0.239.0）。
> 范围：`pilotstd/query/aggregation.py`、`docker/api/query_aggregate.py`、`web/src/views/AggregateSearchView.vue` 及相关组件/类型；**不改** `pilotstd/download/`、`.github/`、其它视图。

已查阅：

- `docs/architecture/modules/query.md` §「全局聚合搜索（P0）」/「P1 加固」/「排序模型与可解释性（R7）」——现状契约；
- `docs/onboarding/08-known-boundaries.md`、`docs/onboarding/26-fix-dossiers.md`（聚合相关条目：不谎报为空、硬预算）；
- `docs/plans/2026-11-26-global-aggregate-search-plan.md` §4（前端聚合页交互）；
- `docs/reference/pre-commit-checklist.md`、`docs/governance/gates.md`（G-010/G-031/G-040/G-047/G-055/G-052、四件套）。

## 1. 问题归属

| # | 用户判断 | 归属模块/端点 | 现状证据 |
|---|---|---|---|
| 1 | 无法区分「标准号精确查询」与「名称/关键词搜索」 | `pilotstd/query/aggregation.py::AggregationService.search`（输入仅 `query` 字符串）；`GET /api/query/aggregate` | 响应只有 `query`，无形态字段；`_candidate_sites` 内部用 `parse_std_number` 隐式分流 |
| 2 | 缺每站明细（失败/原因/耗时/命中数） | 同上 + `docker/api/query_aggregate.py` | `sites[]` 有 `ok/elapsed_ms/count/error`，但 `stats` 仅计数；错误只留异常类型，无分类/脱敏摘要 |
| 3 | 空结果无法区分「没收录」vs「站点失败」 | `AggregationService.search` 的 stats 汇总 | 只有 `sites_failed` 数字，前端空态统一文案 |
| 4 | 关键词检索确认走 keyword_sites | `_candidate_sites` / `_keyword_sites` | 已有（P1），但响应未回传每站命中数（`sites[].count` 已在，未被 UI 用于「N 站命中」） |
| 5 | 硬预算不得回退 | `search()` 线程池 + `wait(timeout)` | 已有 12s 总预算 / 8s 单站 / per_site_limit=10，本次只加后处理，不得触碰 |

## 2. 类别聚合

- **A 类「输入形态」**：后端识别 + 规范化 + 响应字段；前端输入提示三语。类内同类：标准号大小写/空白变体、名称+编号混合、纯关键词（含英文关键词）。
- **B 类「站点级可观测」**：`stats.sites_detail[]`（成功/失败/耗时/命中数/错误分类/脱敏摘要）；前端站点状态摘要 + 失败可展开。
- **C 类「空结果归因」**：`all_sites_failed` / `not_found_any` / `partial_sites_failed` 三态；前端按 `reason` 分支文案与建议。
- **D 类「每条命中站点数 + 既有排序理由/可下载徽标不回退」**：纯展示增量。

类内潜在同类（不修，说明理由）：站点展示名目前无三语映射表（跨 24 站），本次以站点 id 呈现，避免引入不准确译名；如后续需要统一在设置页维护。

## 3. 改动面与依赖

| 文件 | 改动 | 冲突点 |
|---|---|---|
| `pilotstd/query/aggregation.py` | 接入形态/归因/明细；为满足 G-010（当前 389 有效行 ≤400）拆出数据类与纯函数 | 同文件被后端与测试引用（`AggregationService`/配置常量） |
| `pilotstd/query/aggregation_models.py`（新） | `SiteOutcome`/`AggregateItem`/`AggregateResult` 数据类 | 与 aggregation.py 同批 |
| `pilotstd/query/aggregation_input.py`（新） | 形态识别/规范化/归因/错误脱敏/明细构造（纯函数） | 与 aggregation.py 同批 |
| `docker/api/query_aggregate.py` | 响应模型新增 `query_kind`/`normalized_query`/`reason`，`stats` 放宽为 `dict[str, Any]` | 前端类型契约同步 |
| `web/src/types/api.ts`、`web/src/api/queryAggregate.ts` | 契约字段 | 前端组件/测试 |
| `web/src/utils/queryKind.ts`（新） | 前端形态提示的轻量识别（与后端同口径） | 仅聚合页使用 |
| `web/src/components/AggregateSitesStatus.vue`（新） | 站点状态摘要 + 失败展开 | 迁出 `AggregateSearchView.vue` 的失败区块，控制视图 ≤400 有效行 |
| `web/src/components/AggregateEmptyState.vue`（新） | 按 `reason` 的空态文案/建议 | 同上 |
| `web/src/views/AggregateSearchView.vue` | 搜索框形态提示、接入两组件、每条命中站点数 | 现有测试选择器（`.agg-sites-failed`/`.agg-empty`/`.agg-item`）必须保持 |
| `web/src/locales/{zh-CN,zh-TW,en}.json` | 新增形态/站点状态/归因三语文案 | 叶子键三语必须对齐 |
| `tests/test_query_aggregation.py`、`tests/test_query_aggregate_api.py` | 契约/归因/预算测试 | — |
| `web/src/**/*.test.ts` | 视图/组件/工具测试（新文件拆小，单文件 ≤400 有效行） | — |
| `docs/architecture/modules/query.md` | 契约与归因矩阵 | G-031 |
| `VERSION`、`pilotstd/__init__.py`、`CHANGELOG.md` | 0.239.0 + feat(query) | G-052/版本校验 |

## 4. 并行/串行判定

- 串行（关键路径）：后端数据类拆分 → aggregation 接入 → API 契约 → 后端测试（同一批文件，互相依赖）。
- 并行（后端契约冻结后）：前端类型/组件/视图/测试 与 文档回写 可并行。
- 本次为单 lane 执行，按「后端 → 契约 → 前端 → 文档 → 验证」串行推进，避免同文件多写者。

## 5. 验收方式

| 验收点 | 证明 |
|---|---|
| 形态识别矩阵 | 单测覆盖 number/keyword/mixed（含大小写、空白变体、名称前置/后置编号）与 `normalized_query` 规范化 |
| `sites_detail` 契约 | 单测断言键集合 `{site, ok, count, elapsed_ms, error_kind, error}`、成功站 count、失败站 error_kind/脱敏截断 |
| 三种归因 | 全失败→`all_sites_failed`、全成功 0 命中→`not_found_any`、部分失败有命中→`partial_sites_failed`、正常→空串 |
| 硬预算不回退 | 复用并保留现有硬预算用例（慢站 5s / 总预算 0.3s 必须在 ~1s 内返回） |
| 前端 | vitest：形态提示三语、站点状态摘要/展开、命中站点数、两种空态文案、部分失败提示；`type-check`/`lint`/`test`/`build` 四件套 |
| API 契约 | `tests/test_query_aggregate_api.py` 断言新字段 + 旧字段保留 + 409 不变 |
| 门禁 | `bash scripts/check_all.sh --fast --guards --local` 与 `--ci` 全绿 |

## 6. 门禁与约束预检

- **G-010**：`pilotstd/query/aggregation.py` 当前 389 有效行（警告档基线无此条 ⇒ 必须 ≤400），故拆出 `aggregation_models.py`/`aggregation_input.py`；`AggregateSearchView.vue` 当前 380 有效行 ⇒ 抽出两个子组件；测试文件拆新文件控制 ≤400。
- **G-031**：`pilotstd/query/` ⇒ 同批更新 `docs/architecture/modules/query.md`；`check_module_doc_mappings` 亦覆盖 `pilotstd/query/`。
- **G-047**：Python 侧新增日志/错误文本用英文（`# i18n-allow` 或纯 ASCII）；新增用户文案全部进 locales。
- **G-040/G-055**：Vue 不写死中文；新增样式只用设计令牌 `var(--…)`。
- **G-005/G-012**：新 Python 文件函数/类补中文 docstring 与中文注释，日志不新增无 tag 调用。
- **G-052**：文档不新增登记型计数声明（router 数/迁移数等）。
- **E-1**：改 `docker/api/` 后跑 `python scripts/generate_capabilities.py --check`（必要时重新生成）。
- **前端四件套**：`pnpm.cmd run type-check / lint / test / build`。
- **docs drift**：query.md 只引用真实端点 `GET /api/query/aggregate`；提交前跑 `python -m pytest tests/test_check_docs_drift.py -q`。
