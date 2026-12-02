# 任务包分析：待确认数据关联 / Web 卡片（lane `feat/pending-linkage-quality`）

> 2026-12-02，0.255.0。执行者：pending-linkage lane。基线 `origin/main` = 0.250.0；
> 独立 worktree `C:\Temp\wt-pending`（未改主工作区）。本文件是 AGENTS §0.0 要求的
> 《任务包分析》；最终分析结论见
> [docs/ops/2026-12-02-pending-linkage-analysis.md](../ops/2026-12-02-pending-linkage-analysis.md)。

## 1. 问题归属

| # | 问题 | 归属模块/文件 | 端点/入口 |
|---|------|---------------|-----------|
| 1 | 待确认行显示不了「本地索引已有同号文件」 | `pilotstd/manager/pending_service.py`（读侧计算字段） | `manager.get_pending_items()` |
| 2 | 来源站点为空被前端兜底成 `STD`（误导） | `web/src/components/dashboard/widgets/PendingItemsCard.vue` + `docker/api/pending.py`（`source_known`） | `GET /api/pending` |
| 3 | `/api/pending` 返回全部 811 行，卡片只显示 6 条 | `docker/api/pending.py`（`limit` / `total`） | `GET /api/pending?limit=6` |
| 4 | 卡片 `onMounted` 只请求一次（非活数据）、失败不保留旧数据 | 同上 Vue 组件（30s 轮询 + `visibilityState`） | — |
| 5 | 行 `cursor: pointer` 但无导航 | 同上 Vue 组件（跳 `/pending`，路由在 `web/src/router.ts`） | — |
| 6 | 434/811 pending 已有同号索引文件（漂移未闭环），`data_reconcile` 只报告不修复 | `pilotstd/monitor/data_reconcile.py`（**只读分析，不改行为**） | `GET /api/monitor/data-reconcile/report` |

## 2. 类别聚合

按**问题类**归并（非逐条）：

- **类 A：待确认行的读侧语义缺失**（1、2、6）——根因是 `pending_lookup` 只存写入时刻过程字段，
  读侧没有「本地索引是否已有同号文件」「来源是否已知」的机器值；`reason` 又混用了阶段键
  （`pending`）与业务键（`file_missing` / `archive_conflict`）。类内潜在同类：`age_days`
  （长期滞留无法分组）、`GET /api/pending/stats`（运维无只读计数口径）。
- **类 B：卡片消费契约不足**（3、4、5）——根因是 `/api/pending` 没有分页/总数，组件按
  「一次性快照」实现；同类问题在其它 dashboard 卡片（SystemLogCard 等）已用轮询，本卡是漏网。
- **类 C：漂移处置策略未拍板**（6）——`data_reconcile` 组 2a 只报告；本批**不自动核销**，
  只给只读标记 + 统计 + 三策略分析，批量核销留待独立维护 op 审批。

## 3. 改动面与依赖

| 改动 | 文件 | 共享/冲突点 |
|------|------|-------------|
| 读侧富化 + 统计纯函数 | `pilotstd/manager/pending_service.py` | manager 模块 → G-031 同步 `docs/architecture/modules/manager.md` |
| API 兼容扩展 + stats | `docker/api/pending.py` | 新增 1 条 GET 路由 ⇒ G-052 数字声明（47 router / 153 路径 / 170 route×method） |
| 卡片重写 | `web/src/components/dashboard/widgets/PendingItemsCard.vue` + `.test.ts` | G-055 只允许 `var()` 令牌；G-012 i18n 三语 |
| 类型/API 封装 | `web/src/types/api.ts`、`web/src/api/query.ts` | 与 `PendingView.vue` 共用 `PendingItem`（只加可选字段，不改旧语义） |
| 文档 | `docs/ops/2026-12-02-pending-linkage-analysis.md`、`docs/architecture/modules/manager.md`、`docs/index.md`、`docs/onboarding/03/19/20`（数字声明） | `docs/index.md` 受 G-037 触发对齐约束 |
| 版本 | `VERSION`、`pilotstd/__init__.py`、`CHANGELOG.md` | 0.250.0 → 0.255.0 |

**明确不改**：`pilotstd/ui/`（Win lane 并行）、`pilotstd/core/config*`、`pilotstd/core/notification/`、
`pilotstd/monitor/data_reconcile.py` 行为、schema/迁移（不新增表/列）、不自动改数据。

## 4. 并行/串行判定

- 本 lane 与 Win lane、其它 Web/文档 lane **并行**（独立 worktree / 独立分支），无共享写文件；
- lane 内：后端富化（`pending_service`）→ API（依赖富化字段）→ Web（依赖 API `total`/字段）
  是**串行关键路径**；文档与版本号可在实现后并行写；
- 门禁/测试在整合点跑一次（本 lane 独立跑完 fast+guards+local 与 ci 等价项）。

## 5. 验收方式

| 项 | 可量化判据 |
|---|---|
| 富化字段 | `tests/test_pending_enrich.py`：`in_local_index` 同号 True / 前缀不同编号 False / 代号不同 False；`source_known`；`reason_key`（`file_missing`/`archive_conflict` 不被覆盖，`already_local` 仅在有索引时出现）；`age_days`；索引键空间**只查 1 次** |
| API | `?limit=2` ⇒ `items=2` 且 `total=全量`；不传 `limit` ⇒ 全量（旧调用不变）；`/api/pending/stats` admin 200 四计数、普通用户 403 |
| Web | vitest 14 例：`limit=6`+`total`、未知来源三语、本地已有徽标、点击/回车跳 `/pending`、30s 轮询、隐藏暂停、卸载清理、失败保留旧数据 |
| 数据安全 | 富化前后 `pending_lookup.status/reason` 不变（测试断言）；无 schema 迁移；无自动 resolve |
| 门禁 | `check_all.sh --fast --guards --local` 与 `--ci` 全绿；前端四件套全绿；ruff/mypy 全绿 |

## 6. 门禁与约束预检

- **G-010**：`pending_service.py` 现 ~292 有效行，预估 +~70 → <400（不触警告档）；单函数 ≤80 行；
- **G-012**：新增注释/日志为中文，SQL 无新列；**G-013**：新增/修改测试同批（非 `fix:` 也带）；
- **G-031 双映射**：`pilotstd/manager/` → `docs/architecture/modules/manager.md`（同批更新；
  提交前用 `DOCS_SYNC_RANGE` 分别跑两个映射脚本）；
- **G-047**：新增 Python 中文日志加 `# i18n-allow`（内部运维日志）；Web 文案全部进三语 locale；
- **G-052**：新增 `GET /api/pending/stats` 后，`docs/onboarding/{03,19,20}` 的「唯一 `/api` 路径 /
  route×method」数字声明必须同步（`check_docs_drift.py --fix`）；文档里不得写不存在的端点；
- **G-055**：卡片新增样式只用 `var(--token)`（含 `var()` 的声明被门禁排除），不新增硬编码视觉字面量；
- **前端四件套**：`pnpm.cmd run type-check / lint / test / run build`；
- 其它：不触碰 `pilotstd/ui/`、config、notification、monitor 行为；不建 PR、不合并，只 push 分支。

## 备注：已查阅文档

- `docs/onboarding/04-data-model.md` §5「看待确认」（`pending_lookup` 查询口径）；
- `docs/onboarding/02-file-journey.md`「查询」段（pending 写入/核销链路）；
- `docs/architecture/modules/manager.md`「待确认清单的文件缺失判定」、NEW-04 批量查重、A-46；
- `pilotstd/monitor/data_reconcile.py` 模块文档（四组关系 / 组 2a 路径判据 / `fix_safe` 边界）；
- `docs/reference/ui-system.md`/`ui-components.md`（卡片/令牌约束，经 `scripts/audit_design_tokens.py` 口径确认）。
