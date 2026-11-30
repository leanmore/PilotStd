# 查询输入容错 / 结果分类 / 通知区分 — 任务包分析

> lane: `fix/query-input-classification`（起点 origin/main=0.235.0；rebase 时上游已合并 0.237.0 /
> 0.239.0，按仓库 **forward-only** 版本语义实际发布 **v0.240.0**——任务包原定 0.238.0 会低于
> 已在 main 的 0.239.0，构成回退）
> 本文按 AGENTS.md §0.0 的 6 项必填分析产出；只覆盖查询 lane，不涉及 `web/`、`pilotstd/download/`、`.github/`。

## 1. 问题归属

| # | 现象 | 归属文件/函数 | 证据 |
|---|------|--------------|------|
| 1 | `TSG 气瓶安全技术规程 23-2021` 解析为 None | `pilotstd/core/std_utils.py::parse_std_number`（解析链均要求代号与编号相邻） | 实测 4 例：混合=None、纯名称=None；编号前置/后置 ✅ |
| 2 | 全角破折号 / 全角空格 | 同上；`normalize_std_code_text` 未被解析链统一使用 | 实测 `TSG 23—2021` 可过（general 分支），与名称混合则 None |
| 3 | 纯名称被当"失败" | `pilotstd/manager/scheduled_service.py::query_by_numbers`（`if p:` 静默丢弃）+ `pilotstd/query/adapters/base.py`（统一 error_message） | `scheduled_service.py:224-238` 无 else 分支 |
| 4 | 未收录/未识别都发 `query_failed`(error) | `pilotstd/manager/facade/_query_subsystem.py::_finalize_query`（`if error_message` 一律） | `_query_subsystem.py:231-248` |
| 5 | 汇总通知无分类口径 | `pilotstd/core/notification/_builders_batch.py::_build_batch_query_summary_message` | 只渲染 total/found，level 分支恒 info |
| 6 | API stats 缺四分类 | `docker/api/query.py::QueryStatsResponse` + `pilotstd/query/models.py::BatchQueryStats` | 仅 total/found/downloadable/not_found |

## 2. 类别聚合（按问题类，不按条）

- **类 A：输入形态解析**（#1/#2/#3 前半）→ 新增唯一入口 `parse_query_input()`，覆盖「纯编号 / 编号+名称 / 名称+编号 / 子类型前缀 / 多行 / 噪声前缀 / 纯名称 / 非法」；`parse_std_number` 增加"内嵌编号提取"兜底（同类潜在：公告/对账等复用同一入口，自动受益）。
- **类 B：结果四分类**（#4/#6）→ `QueryResult.result_kind`（matched/not_found/unrecognized/site_failed）+ `BatchQueryStats.from_results` 单一来源；各构造点显式标注 + 旧构造按 error_message 关键字推断（兼容）。
- **类 C：通知语义**（#4/#5）→ 只有 `site_failed` 发 `query_failed`(error)；`not_found` 进批量汇总明细；`unrecognized` 汇总为一条引导（全部未识别走 `query_empty` 引导形态，混合走 `batch_query_summary` 引导行）；level：全成功 info / 有未收录·未识别 warning / 有站点失败 error。
- **类 D：文档/契约** → API stats 四字段 + `results[].result_kind`/`input_kind` 向后兼容；三语文案；query.md 输入矩阵/分类矩阵/通知矩阵。

## 3. 改动面与依赖（共享文件=未来冲突点）

- 新增：`pilotstd/core/query_input.py`（输入解析）、`pilotstd/manager/facade/_query_notify.py`（分类→通知计划）。
- 改动：`core/std_utils.py`（+内嵌提取兜底，G-010 现 365 有效行）、`query/models.py`（result_kind/input_kind/raw_input + stats）、`query/engine/_single.py`、`query/engine/_batch_dispatcher.py`、`query/adapters/base.py`（kind 标注）、`manager/facade/_query_subsystem.py`（≤400 有效行，需净减）、`manager/scheduled_service.py`、`core/notification/_builders_batch.py`、`core/notification/_builders_task_results.py`、`core/notification/event_spec_data.py`、`docker/api/query.py`、`pilotstd/i18n/{zh_CN,zh_TW,en}.json`、`tests/test_notification_e2e.py::TRIGGER_KEYS`（字段双向一致）。
- 冲突点：`_builders_batch.py` 的 level/去重与 0.237 lane 同文件 → 本 lane 按"分类语义"改、0.237 按"文本去重/级别判定"改，rebase 后统一；本 lane 不改去重逻辑。
- 文档：`docs/architecture/modules/query.md`（G-031 `pilotstd/query/`）、`core.md`（G-031 `pilotstd/core/` + G-048 子模块数 + 事件级别）、`manager.md`（G-031 `pilotstd/manager/`）、`docs/reference/notification-user-guide.md`（级别表）、`docs/notification_event_dictionary.md` + `docs/onboarding/16-notification-matrix.md`（batch_query_summary levels 增 error）、`CHANGELOG`/`VERSION`/`pilotstd/__init__.py`。

## 4. 并行/串行判定

- 与 0.237（`_builders_batch.py`）**串行**：同文件，按任务包约定 0.237 先合并后 rebase（当前 origin/main 仍 0.235.0，本 lane 先落地分类语义）。
- 与 web lane **完全并行**（本 lane 只改后端契约，`results[].result_kind` 向后兼容）。
- 本 lane 内部：模型→引擎标注→门面通知→构建器→API→文档 串行（共享类型定义）。

## 5. 验收方式（可量化）

- 解析矩阵（≥14 例）：`parse_query_input` 的 kind/parsed/normalized/original 断言；多行 3 条逐条 kind。
- 分类矩阵：mock 引擎返回 matched/not_found/site_failed/unrecognized → `resolved_kind()` 与 `BatchQueryStats` 四计数断言。
- 通知矩阵：直接调构建器断言 body 行/级别；门面链路断言"site_failed 才发 query_failed"、"全成功无 error/warning 混用"。
- API：`POST /api/query` 响应 `stats.unrecognized/failed` 与 `results[].result_kind`。
- e2e：名称+编号混输经 `ScheduledService.query_by_numbers` → 命中（mock 适配器链路）。
- 门禁：`python -m pytest tests/test_query*.py tests/test_std*.py tests/test_notification*.py -q` 全绿；`bash scripts/check_all.sh --fast --guards --local` 与 `--ci` 全绿。

## 6. 门禁与约束预检

| 门禁 | 预检结论 / 动作 |
|------|----------------|
| G-010 | `std_utils.py` 365 有效行（+≤12 安全）；`_query_subsystem.py` 390（**净减**，通知逻辑外移 `_query_notify.py`）；`_builders_batch.py` 302 ≤380；新文件均 <400；单函数 ≤80 行 |
| G-013 | 提交为 `fix(query):`，同批 staged `tests/**`（规则 0） |
| G-031 | 两套映射都要：check_g_031（query/adapters→query.md、core→core.md、manager→manager.md）+ check_module_doc_mappings（query→query.md、core→core.md、manager→manager.md） |
| G-047 | 新增中文文案全部进 `pilotstd/i18n/*.json`（三语齐备），代码只留 `t()` 键；新日志用英文键值风格或既有中文 `# i18n-allow` 例外 |
| G-048 | `pilotstd/core/` 新增 1 个 .py ⇒ core.md「子模块数」152→153 同批 |
| G-049 | `_builders_batch.py` ≤380、`_builders_task_results.py` 不在上限表但 G-010 341<400 |
| G-052 | 文档只引用真实 `/api/query`；事件/模块计数不新增（**不新增事件**，复用 batch_query_summary/query_empty/query_failed，避免事件计数与 e2e 闭包大改） |
| G-045 | event_spec `payload_keys` 与 `tests/test_notification_e2e.py::TRIGGER_KEYS` 同批；builder t() 键三语齐备；`send_event` 字面量仍留在 `_query_subsystem.py`（e2e 互斥断言的正则） |
| G-050 | 不新增 `except: pass` / `except → 返回默认`；失败通知发送沿用既有 try/except + warning 日志 |
| G-055 | 无 web 视觉字面量 |
| G-012 | 新文件补中文注释；注释密度基线内 |
| capabilities | 改 `pilotstd/core`、`docker/api` ⇒ `python scripts/generate_capabilities.py` 同批 |

## 7. 裁定与已知边界

- **与 0.237 的合并（已执行）**：origin/main 已含 0.237.0（查询汇总级别 + 企微文本去重），本 lane
  rebase 后按任务包口径合并——级别采用四分类语义（站点失败 error / 未收录·未识别 warning），
  保留 0.237 的「pending 不升级级别、只进明细」与企微文本去重；0.237 的级别矩阵测试同步更新为
  合并口径（未收录 warning 用例替代原"部分失败 warning"用例），旧载荷"全未查到"仍为 error。
- **不新增通知事件**：`unrecognized` 引导复用 `query_empty`（全部未识别）/`batch_query_summary`（混合），避免事件计数、e2e 闭包、三处矩阵文档的连带重写；语义由 level + 正文承载。
- `name_only` 在结果层归入 `unrecognized`（四分类闭集），另以 `input_kind="name_only"` 供前端给"使用名称搜索"引导。
- 全未命中仍发 `query_empty`（与 batch summary 互斥口径不变）；混合未收录进 `batch_query_summary` 明细。
- 遗留：`download_by_numbers` 同样静默丢弃不可解析输入，本 lane 不扩围（下载 lane 有独立改造），在 27-implementation-log 登记。
