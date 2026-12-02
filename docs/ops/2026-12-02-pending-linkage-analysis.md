# 待确认数据关联与 Web 卡片分析（2026-12-02，0.255.0）

> 范围：`pending_lookup` 的**读侧语义**、待确认行的关联链路、434/811 漂移的处置策略。
> 依据：生产只读取证（2026-12-02，见 §1）+ 代码检索（路径:行号见文内）+ 既有文档。
> **本批不改 schema、不自动改任何 pending 行**；批量核销策略**不实施**（见 §5，待独立维护 op 审批）。

## 1. 生产取证（只读）

| 指标 | 值 | 来源 |
|------|----|------|
| `pending_lookup` 总行数 | **1467** | 生产只读 SQL |
| `status='pending'` / 已核销 | **811** / 656 | 同上 |
| Web 首页「抓取待处理」卡片显示 | 811（=全部 pending） | `GET /api/pending` |
| pending 中 `source_site` 为空 | **688/811** | 生产只读 SQL |
| pending 中「标准号在 `file_index` 已有同号文件」 | **434/811** | 同号键判据（见 §4.2） |
| 卡片每屏实际渲染 | 6 条（无分页/无 `total` 契约） | `PendingItemsCard.vue`（改前 `items.slice(0, 6)`） |

> 结论先行：**卡片把 811 条全量拉取后只显示 6 条**，且 688 条「来源未知」被前端兜底显示成
> `STD`（不是来源站，误导）；434 条「本地已有同号文件」的行在 UI 上完全不可见——这正是
> `data_reconcile` 组 2 定义的「未闭环」漂移，但周巡检只报告、不修复。

本 lane 的行级样本未从生产导出（只读窗口未开、lane 无 DB 挂载）；§4.1 给出**可复现 SQL**，
运维按同一判据即可取样本与计数。展示层样本由新的
`GET /api/pending?limit=6`（每行带 `in_local_index` / `source_known` / `reason_key`）与
`GET /api/pending/stats`（四计数）直接给出。

## 2. 数据关系图（`pending_lookup` 的进入与退出）

```
                        ┌──────────────────────── 写入（pending 增加）────────────────────────┐
公告匹配/批次落库 ──────┐│                                                                          │
  announcement_record ──┴┴─► (匹配不确定? stage=pending) ──┐                                      │
                                                            │                                      │
查询未匹配（_finalize_query）                               ├──► pending_lookup(status='pending')   │
  QueryResult not_found/older/newer/code_only/mismatch ─────┤        │  reason=stage_status         │
  → QueryClassifier.classify → pending_list → record_pending┘        │  （'pending'/'file_missing'…）│
                                                                     │                              │
归档同名不同内容（organizer/persist_ops.record_archive_conflict）──►│  reason='archive_conflict'   │
  same name + different content → 不移动源文件                        │                              │
                                                                     │                              │
                        └───────────────────── 核销（pending 减少）──▼──────────────────────────────┘
待确认页重查成功（POST /api/pending/requery 命中）  ──► resolve_pending_by_numbers('confirmed')
归档成功同键核销（_organize.py::_resolve_archived_pending）──► status='resolved'（源文件仍在则不核销）
人工标记缺失（POST /api/pending/mark-missing / 每日 pending_missing_check）
                                                    ──► 只改 reason='file_missing'（不删行、不改 status）
重新查询次数耗尽（increment_requery_count ≥3）       ──► mark_manual_required → status='manual_required'

关联表（只读视图，不改 pending 状态）：
  pending_lookup.standard_number ──(归一化代号+编号)──► file_index ──► 磁盘文件（归档/下载结果）
  pending_lookup.file_path       ──(路径同一)─────────► file_index.file_path（组 2a 判据）
  收藏下载链 done / 有效性检查     ──► file_index 为**写侧终点**；pending 的「本地已有」即索引命中
```

要点：

- `pending_lookup` 是**过程表**：只存写入时刻字段，不承担「当前是否仍有待确认风险」的实时判定；
  实时判定分散在 `file_index`（索引命中）、收藏下载终态、有效性检查三处 ⇒ 读侧必须**计算**。
- 进入 pending 的三个来源语义不同：查询未匹配（`reason` 多是阶段键 `pending`）、
  公告/归档冲突（`archive_conflict`）、文件丢失标记（`file_missing`）。三者不能用同一处置动作。

## 3. 本批实现的读侧契约（`GET /api/pending` 富化）

实现：`pilotstd/manager/pending_service.py::enrich_pending_items()`，
接口：`docker/api/pending.py::get_pending(limit)` + `GET /api/pending/stats`。

| 字段 | 类型 | 语义 | 判据 |
|------|------|------|------|
| `in_local_index` | bool | 该标准号在 `file_index` 是否已有文件 | 归一化代号 + 编号键空间命中（复用 `monitor/reconcile_checks.py::_index_match_keys` / `_announce_match_key`，即 matcher 写 `matched`、data_reconcile 组 4 的同口径），**不做** `LIKE` 前缀粗匹配（`GB/T 1234` ≠ `GB/T 12340`） |
| `source_known` | bool | `source_site` 非空即来源已知 | 空串 ⇒ 前端三语显示「未知来源」，不再兜底 `STD`（文案由 Web i18n 本地化，manager 只给机器值） |
| `reason_key` | str | `reason` 的机器键归一 | 显式业务键 `file_missing` / `archive_conflict` / `no_file` 原样保留；否则 `in_local_index=True` 时补 `already_local`，其余返回原 `reason`（阶段键 `pending` 等）。**不覆盖原 `reason` 列** |
| `age_days` | int | 距 `created_at` 天数 | ISO 8601 解析；坏值/空值 0 |

**只读保证**：计算字段不落库；`status` / `reason` 不被修改（`tests/test_pending_enrich.py` 断言）。
**无 N+1**：索引键空间一次批量读取（30 条 pending 也只 1 次 `file_index` 查询 + 1 次 pending 查询）。

### 3.1 434 的两种判据不要混淆

- `data_reconcile` 组 2a（`check_pending_not_closed`，`pilotstd/monitor/reconcile_checks.py:109`）
  的现有判据是**路径同一**：pending 行自己的 `file_path` 出现在 `file_index.file_path` 集合里。
- 生产「434/811 已有同号文件」是**标准号键**判据（本批 `in_local_index` 采用）：
  同代号同编号的任意索引行都算，即使 pending 记录的路径与索引路径不同（inbox 副本 vs 归档件）。
- 两者都指向「未闭环」；键判据更宽、更接近用户问题（"本地库里有没有这个标准"）。
  本批**不改 monitor 行为**，差异在本文记录；后续若要让周巡检也按键判据计数，需另立
  monitor 变更（G-031 同步 monitor 文档）。

## 4. 434 漂移：分类、样本与原因

### 4.1 可复现 SQL（只读；生产/运维按此取样本与计数）

```sql
-- ① pending 全量 + 是否有同号索引文件（与 in_local_index 同口径的 SQL 近似：代号去斜杠+编号）
SELECT pl.standard_number, pl.source_site, pl.reason, pl.file_path, pl.created_at,
       EXISTS (SELECT 1 FROM file_index fi
               WHERE REPLACE(UPPER(fi.logical_code), '/', '') = REPLACE(UPPER(pl.standard_number), '/', '')
                 AND fi.number = CAST(/* 人工按编号拆分 */ 0 AS INTEGER)) AS hit_approx
FROM pending_lookup pl
WHERE pl.status = 'pending';

-- ② 路径同一判据（data_reconcile 组 2a 口径），用于和键判据对比
SELECT pl.standard_number FROM pending_lookup pl
WHERE pl.status='pending' AND TRIM(pl.file_path) <> ''
  AND pl.file_path IN (SELECT file_path FROM file_index);

-- ③ 来源未知计数
SELECT COUNT(*) FROM pending_lookup
WHERE status='pending' AND TRIM(COALESCE(source_site,'')) = '';

-- ④ file_missing 计数（可被 fix_safe 修的对象）
SELECT COUNT(*) FROM pending_lookup WHERE status='pending' AND reason='file_missing';
```

> ① 的编号拆分由 Python 侧 `parse_std_number` 完成；运维取样本时直接用
> `GET /api/pending?limit=0`（每行已带 `in_local_index`）或 `GET /api/pending/stats`（四计数），
> 不要在生产手写 SQL 复刻归一化规则。

### 4.2 分类计数与结构样本

| 分类 | 计数（2026-12-02） | 结构样本（判据复现方式） | 解释 |
|------|-------------------|--------------------------|------|
| pending 总数 | 811 | `GET /api/pending/stats` 的 `total` | 卡片应显示的总数 |
| 已在本索引（同号键） | 434 | `in_local_index=true`；`reason_key=already_local`（无显式原因时） | 本地库已有该标准号文件；pending 可能是 inbox 副本/归档冲突/旧路径残留 |
| 来源未知 | 688 | `source_known=false`（`source_site=''`） | 写入侧未记录来源站；前端曾显示 `STD`（误导） |
| `file_missing` | 见 stats | `reason_key='file_missing'` | 有路径但文件已不在；`mark_missing_files` 的幂等对象 |

**为什么 434 不能直接核销**（风险分析）：

1. **同号 ≠ 同一份文件**：`file_index` 命中只证明「库里有同号文件」，不证明 pending 行对应的
   inbox 副本/冲突件已被人工看过；同号可能是被代替版本、分部标准、不同来源的重复副本。
2. **pending 的进入原因不同**：`archive_conflict` 行需要人工决定保留哪一份；
   `file_missing` 行恰恰需要补文件，而不是"已处理"。
3. **自动核销会丢待办**：`status` 一旦改 `resolved`，待确认页不再出现该行，
   原来「待确认副本」的处置动作失去入口（先例：`_resolve_archived_pending` 只在**归档成功**
   后才按同键核销，并保留"源文件仍在则不核销"的保护）。
4. **可观测性**：434 是可解释的漂移，不是错误数据；先展示 + 计数，才能让人按行判断。

### 4.3 三种候选策略（本批只做 A）

| 策略 | 做法 | 优点 | 风险/成本 | 结论 |
|------|------|------|-----------|------|
| **A. 展示标记 + 只读统计**（本批已实现） | `in_local_index`/`source_known`/`reason_key`/`age_days` 计算字段 + 卡片「本地已有」徽标 + `GET /api/pending/stats` | 零数据写入、可随时回滚；用户看到"本地已有"再决定 | 不减少 pending 数量（811 仍在） | **✅ 先行（推荐）** |
| **B. 批量标记 `already_local`** | 维护 op 把 434 行的 `reason` 改成 `already_local`（或新增标记列） | 周巡检可据此区分 | 覆盖 `archive_conflict` 等原语义；若以 `status=resolved` 核销则**丢待办**；需 schema/迁移或语义改判；审批 + dry-run 成本高 | **❌ 本批不做**；如做只能"加标记、不改 status"，且必须保留原 reason |
| **C. 人工确认（逐行/批量审批）** | 待确认页逐行「确认已有本地文件」→ `resolve_pending_by_numbers('confirmed')`；或单独维护 op（dry-run + 审计 + 审批窗口） | 语义正确、可审计；复用既有核销路径 | 需 UI/审批链；需定义"确认"证据（同号文件路径展示） | **⏭ 后续维护 op（待审批）** |

**推荐**：先落 A（展示 + 统计），观察 1~2 个周期后再评估 C 的批量确认入口；
B（批量改标记/核销）**不实施**，避免把"库里有同号文件、inbox 还有待确认副本"误判为已处理。
后续若做 C，验收至少包含：dry-run 计数 = stats、审计记录每次核销、源文件仍存在时拒绝核销、
回滚脚本/备份。

## 5. Web 卡片行为变化（0.255.0）

| 项 | 改前 | 改后 |
|----|------|------|
| 请求 | `GET /api/pending`（全量 811 行） | `GET /api/pending?limit=6`；响应 `total` 显示总数 |
| 来源标签 | `source_site \|\| 'STD'`（未知显示 STD） | `source_known=false` → 三语「未知来源」；已知显示站点名 |
| 本地已有 | 不可见 | `in_local_index=true` → 三语「本地已有」徽标（success 令牌） |
| 行点击 | 仅 `cursor:pointer`，无导航 | 点击/回车跳 `/pending`（路由见 `web/src/router.ts`），可键盘聚焦 |
| 刷新 | `onMounted` 一次 | 30s 轮询；`document.visibilityState='hidden'` 暂停、回前台立即刷新；卸载清理 |
| 失败 | 空态/重试（轮询无感） | 首次失败整卡错误态 + 重试；已有数据时**保留上次数据** + 顶部「刷新失败」提示 |
| 防御 | — | 后端 `limit` 失效/旧后端时前端再按 6 条兜底，`total` 用全量条数兜底 |

## 6. 遗留与后续

1. **批量核销策略待批**（§4.3 B/C）——本批不实施，需独立维护 op + 审批窗口；
2. `data_reconcile` 组 2a 仍是**路径判据**；若要按「同号键」计入周巡检漂移，需另立 monitor 变更；
3. 688 条「来源未知」的**写入侧**根因未修（`record_pending` 取 `found_source_site`，查询未匹配时为空）；
   本批只在读侧如实标注，不虚构来源；
4. 生产 `pending_lookup` 中 `reason` 混用阶段键（`pending`）与业务键（`file_missing`/`archive_conflict`）
   属既有语义债；本批用 `reason_key` 归一但不改原列，彻底收敛需数据治理批次。

## 7. 变更与回滚

- 代码：`pilotstd/manager/pending_service.py`（读侧富化，纯计算）、`docker/api/pending.py`
  （`limit`/`total` 兼容扩展 + `GET /api/pending/stats` 只读）、
  `web/src/components/dashboard/widgets/PendingItemsCard.vue`（卡片）。
- 数据：**零写入**（无 schema/迁移/UPDATE）。
- 回滚：回退本批 commit 即可；`/api/pending` 旧调用方（不传 `limit`）行为不变，
  新增字段对旧消费方是附加键（Win `PendingQueryDialog` 读取同一 manager 数据，不受影响）。

## 8. 关联测试

- 后端：`tests/test_pending_enrich.py`（富化字段/判据/无 N+1/只读/stats 权限）、
  `tests/test_pending_resolved_name.py`（`total` 兼容扩展）。
- 前端：`web/src/components/dashboard/widgets/PendingItemsCard.test.ts`（14 例：limit/total、
  未知来源、本地已有、点击/回车、轮询、隐藏暂停、卸载清理、失败保留旧数据）。
- 门禁：`bash scripts/check_all.sh --fast --guards --local`、`--ci`；前端四件套。

## 9. 已查阅文档

- `docs/onboarding/04-data-model.md` §5「看待确认」（`pending_lookup` 查询口径）；
- `docs/onboarding/02-file-journey.md`「查询」段（pending 写入/核销）；
- `docs/architecture/modules/manager.md`（A-46 文件缺失判定 / NEW-04 批量查重 / pending 核销）；
- `pilotstd/monitor/data_reconcile.py` 模块文档（四组关系、组 2a、`fix_safe` 边界）；
- `docs/reference/ui-system.md`（设计令牌约束，G-055）。
