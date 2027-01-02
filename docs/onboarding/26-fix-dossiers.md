# 26 · 修复 Dossier（L3/L4）

> 目的：把选定问题细化到“可改代码”的层级。每份 dossier 只覆盖一个问题，不再全项目泛读。  
> 状态：**方案级，不是执行记录**；未改代码、未写生产。

---

## D-01 Web 下载件不进入归档

### 现象

Web 五段式执行后，下载成功的文件留在 `/standards` 根目录，不在分类目录、不在 `file_index`、不在 `standard_validity`。

### L3 调用链

| 步骤 | 代码 | 事实 |
|---|---|---|
| 下载 | `web/src/views/TaskView.vue` `postDownload(dlNums)` | `dlNums` 只取 `exact` 非采标；**2026-11-09 起不再 `.slice(0,10)`**，全部交给下载引擎分批 |
| 下载结果 | `downloadResult.value = dl` | 只用于汇总展示 |
| 规范化 | `TaskView` 用 scan.files 生成 `normItems` | 不包含下载件 |
| 归档 | `TaskView` `archiveItems = scan.files` + `normalizeResult` | **不包含 `downloadResult`** |
| API | `docker/api/archive.py` | 只接收 body `items`，每项构造 `ParsedStdInfo`，调 `mgr.archive_standards` |
| 归档核心 | `manager/facade/_organize.py::archive_standards` | 统一入口；写 `file_index`/`standards`/`standard_validity` |

### 根因

`TaskView` 的归档入参只来自扫描件 + 规范化结果；下载结果 `saved_path` 没有转成 `ParsedStdInfo` 加回 `archiveItems`。

### 改法候选

- A：下载成功后，把 `saved_path` 按 `(logical_code, number, year, part)` 构造 `ParsedStdInfo`，并入归档 items；
- B：让 `/api/archive` 支持 `source_path` 来自下载结果，并返回归档明细；
- C：下载完成后单独调用一次 `archive_standards`（会多一个批次/通知）。

### 必须先定的边界

1. 同一标准扫描件 + 下载件重复时，保留哪个？
2. 下载件已在分类目录时，是否跳过？
3. 下载失败/采标跳过是否进入归档汇总？
4. 归档失败时，下载件是否留在根目录？

### 测试

- `TaskView` 单测：`downloadResult` 进入 `archiveItems`；
- API 测试：`/api/archive` 接受下载件；
- 后端：重复/覆盖/路径校验；
- E2E：下载成功后分类目录 + `file_index` 出现。

**就绪度**：前端已实现并随 v0.171.0 部署（下载成功项进入 `archiveItems`，`TaskView.test.ts` 覆盖）；**2026-11-09（P0-01）移除 `.slice(0,10)`**，20 条 exact 全部进入下载/归档（新增用例 20 条断言）；仍待后端重复/覆盖策略确认与 Web 五段式小样本验证。

---

## D-02 Docker monitor 只 scan+archive / 空目录不清理

### 现象

监控投放文件后，无标准号文件/跳过目录留在 Inbox；空目录不清理；每文件事件扫整个目录。

### L3 调用链

| 步骤 | 代码 | 事实 |
|---|---|---|
| 触发 | `monitor/scheduler.py::_on_file(path)` | 每个文件稳定后触发 |
| 扫描 | `mgr.scan_directory(os.path.dirname(path))` | **扫整个父目录**，不是单文件 |
| 归档 | `mgr.archive_standards(scanned, word_source_root=source_root)` | 只归档解析出的条目 |
| 收尾 | 无 `organize_skipped_dirs` / `organize_fallback` / clean | `_on_file` 不调用 |
| 空目录 | `docker/api/organize.py::clean_empty_dirs` | 只有手动 `/api/clean-empty`，monitor/auto 不调用 |
| 并发 | `if self._mgr is None: self._mgr = StandardManager()` | 无锁，多个 Timer 线程可能各建一个 |

### 根因

`_on_file` 是“单文件回调 + 全目录扫描 + 只归档”，没有批次收尾/清理；`clean_empty` 是独立手动端点。

### 改法候选

- A：`_on_file` 单文件解析，不再扫全目录；
- B：保留全目录扫描，但加去抖/批次，事件合并；
- C：归档后调用 `organize_skipped_dirs` + `organize_fallback` + 空目录清理；
- D：`self._mgr` 启动时注入 + 锁，禁止懒加载竞争。

### 必须先定的边界

1. 监控是否要“查询/下载/兜底/清理”完整链，还是只整理？
2. 空目录清理是否只清 Inbox，还是标准库也清？
3. 每文件事件是否允许重复扫描？

### 测试

- `tests/integration/test_monitor_archive_e2e.py`；
- 多文件同目录并发；
- 无标准号/跳过目录/空目录；
- `auto_archive=false`。

**就绪度**：已改为 `_on_file` 按父目录去抖/加锁调用 `mgr.auto_run(source_root)`，不再自建 scan+archive；空目录清理保留（7 passed）。待部署验证。

---

## D-03 无“过期作废”/有效性不落地

### 现象

批次后 `过期作废` 目录为 0；`standard_validity` 746 未知/43 现行/14 即将实施/0 废止（prebatch）；当前 `/api/stats` expired=0。

### L3 调用链

| 层 | 代码 | 事实 |
|---|---|---|
| L1 | `validity_checker.check_standard()` | 公告缓存只信“否定”；名称关键词只作废止正证据 |
| L2 | `QueryEngine.query_standards()` | 查到则 evidence=L2；status 空按现行 |
| L3 | `standard_validity` 历史行 | 返回历史，不产生新结论 |
| 副作用 | `should_apply_side_effects` | 必须 `evidence=="L2"` 且 `validity.auto_move_expired=true` |
| 搬文件 | `_move_expired_file` | 按 code/number/year/part 找 `file_index`；失败回滚；不写废止状态 |
| 采样 | `_sample_due_standards` | `check_ratio` 线上 12；`next_check` 到期 |
| 计数 | `_finalize_validity_round` | `update_counters=true` 才加；2026-11-10 起手动 `/api/validity/run` 也传 true |

### 根因候选

1. L2 没有拿到“废止”结论（查询结果/缓存/站点）；
2. `auto_move_expired` 默认 **true**（2026-11-07 决策；旧文档误写 false）；
3. `standard_validity` 709 条畸形键，L1/L2 对不上；
4. 历史未知 → L3 自证循环；
5. 手动运行不更新 `checked_count`，看起来“没检查”。**已修（2026-11-10）**：手动 run 也传 `update_counters=True`。

### 必须先定的边界

1. 是否开启 `auto_move_expired`？**默认开启（FACTORY_DEFAULTS=true）**；只有显式 false 才关闭。
2. 废止状态集合以 `ABOLISHED_STATUSES_WITH_EXPIRED` 为准；
3. 搬文件失败是否保持原状态（当前是）；
4. 3 条无法还原的 validity 行是否保留。

### 测试

- `tests/test_validity_*`；
- L1 否定/L2 实时/L3 历史；
- 搬文件成功/失败回滚；
- 709 条修复 dry-run。

**就绪度**：v74 已随 v0.171.0 部署，`/api/health` 实测 `schema_version=74`；畸形 709→4；`auto_move_expired` **默认开启**（2026-11-07 起自动搬 + 通知；旧文档“仍未开启”已更正）。

---

## D-04 通知聚合失效 / 页面与通知不一致

### 现象

- 批次 598 次归档调用 → 1196 条通知；
- 未读数 1441 > 列表 578 > 当前用户未读 7；
- `notification_log` 最新 11/3，11/7 批次无记录；
- `archive_complete.body` 为空。

### L3 调用链

| 步骤 | 代码 | 事实 |
|---|---|---|
| 归档 | `_organize.py::archive_standards` | 每次调用 `ensure_batch_key("arch")`；每次发 `archive_complete` |
| 批次键 | notification.batch.ensure_batch_key | 外层有 `batch_scope` 才共享；monitor 没有 |
| 聚合 | `NotificationAggregator` | 5s / 50 条；`correlation_id × notify_event` |
| 零计数 | `archive_standards` | `moved=0` 仍发送 count=0 |
| 未读 | `_manager_ops.get_unread_count()` | **无 user_id 过滤** |
| 列表 | `get_logs()` | 有 user_id 过滤 |
| 全部已读 | `mark_logs_read(ids=[])` | 更新全表 |
| 日志内容 | `notification_log` | 只存 title/body，不存 blocks；archive count 在 block |

### 改法候选

- 监控/批量入口包 `batch_scope("arch")`，一次导入一个键；
- `moved=0` 不发 `archive_complete`（或显式 `scan_empty`）；
- `get_unread_count(user_id)` / `mark_logs_read(user_id)`；
- `notification_log` 增 `payload_json` 或把 blocks 摘要写入 `body`；
- 11/7 日志缺失先查清理/恢复/写库失败，不要先改聚合。

### 测试

- 500 文件批量只发 1 条；
- 多用户未读/全部已读隔离；
- 0 搬移不发；
- 日志能还原 count。

**就绪度**：未读数/全部已读已按用户修；管理员默认纳入系统通知（2026-11-07）。11/7 日志已确认存在（1277 条/1196 batch_summary），此前是用户过滤造成“看起来缺失”。

---

## D-05 路由 v2 采样为 0

### 现象

`router_v2_decisions.jsonl` 2133 条全 v1，0 条 v2。

### L3 调用链

| 路径 | 代码 | 事实 |
|---|---|---|
| 开关 | `is_v2_enabled()` | 2026-11-07 起默认 True；`ROUTING_ENGINE_VERSION=v1` 回滚 |
| 单条 | `_single._query_one()` | 先 cache lookup；命中直接 return；`preferred_site` 跳过 v2 |
| v2 记录 | `_query_one_v2()` | 命中/全失败才 `record_decision` |
| 批量 | `_mini_bucket._record_v2_hit()` | 只在 v2 开启时记录 |
| 写入 | `router_v2_metrics` | 异步 daemon；失败只 debug |

### 改法候选

- C（用户已选）：先修“缓存命中/指定站点绕过采样”的采集缺陷；
- 再在验证环境跑 ≥1000 条；
- 不直接切 v2 默认。

### 测试

- `tests/test_router_v2*`；
- 缓存命中、preferred_site、批量路径都产生/解释 v2 记录；
- 写盘 flush/失败可见。

**就绪度**：已加 `v2_skipped` 采样（cache_hit/preferred_site），26 tests passed；真实 ≥1000 条样本待验证环境。

---

## D-06 查询缓存不新鲜

### 现象

517 条 `standard_info_cache`：496 >7 天、417 >30 天、live 517 全 stale；`get()` 不校验。

### L3 调用链

| 步骤 | 代码 | 事实 |
|---|---|---|
| 单条 | `_single._step_cache_lookup` | `use_cache` 且非 `force_refresh` 时 `cache.get()` |
| 读 | `query/cache.py::CacheRepository.get()` | 只查 `standard_info_cache` → `announcement_match` |
| 未校验 | 同上 | 无 `cached_at`/`data_state`/`source_version` 检查 |
| TTL | `active_ttl`/`inactive_ttl` | 定义但未使用 |
| 失效 | `CacheManager.invalidate_by_source` | 标 stale；`CacheRepository` 不调用 |
| 绕过 | `query.use_cache=false` / `force_refresh` | 可绕过 |

### 改法候选

- A：TTL + `data_state` 校验，过期回源；
- B：接 `CacheManager` 版本校验；
- C：显式刷新，保持现状；
- D：先做只读统计/清理。

### 测试

- 过期/未过期/stale/valid；
- `force_refresh`；
- `announcement_match` 回退；
- 性能不退化。

**就绪度**：已实现“stale 不当命中 + put 置 fresh”并随 v0.171.0 部署；**2026-11-09（P0-02）**补公告回退 TTL：`expires_at` 优先、缺失时 `cached_at + active_ttl` 兜底，`data_state='stale'` 不命中；三态测试在 `tests/test_query.py`。待观察网络回源压力。

---

## 总结

| Dossier | 就绪度 | 阻塞 |
|---|---|---|
| D-01 Web 归档 | 已修复（2026-11-07） | 同 hash 跳过；不同内容进 pending_lookup，不覆盖 |
| D-02 monitor/空目录 | 已修复（触发 auto_run 主链） | 去抖/锁 + 空目录清理；待部署 |
| D-03 有效性/过期 | 已启用（2026-11-07） | 自动搬 + 通知；并行期（新标准实施日前）只标记/通知不搬 |
| D-04 通知聚合/页面 | 未读数已部署验证；聚合待查 | 11/7 日志缺失 L4 |
| D-05 v2 采样 | 代码默认 v2（2026-11-07） | 部署后随真实查询积累 1000 条；可 env 回滚 v1 |
| D-06 查询缓存 | 已部署 | 观察回源压力 |

> 这些 dossier 已到“可以评审方案”的层级；真正改代码前，还需对每个 D 补齐“边界决策 + 失败测试 + 回滚”。

## D-04 archive_conflict 超时规则（2026-11-15，M1 #5）

- 冲突行写入 `pending_lookup`：`reason='archive_conflict'`、`match_status='conflict'`、`status='pending'`；
  来源是 `Organizer._record_archive_conflict`（目标同名但内容不同，源文件不移动）。
- **出口**：待确认页/API `resolve_pending` 人工确认（confirmed/discarded 或 resolved）。
- **超时规则（本批只文档、不做定时任务）**：
  - 冲突行创建后 **30 天**未处理 → 视为过期；处理方式：置 `status='resolved'`，并在 `resolution`
    备注 `expired_conflict`，源文件保持原位（仍可在 `_quarantine`/inbox 追溯）。
  - 责任：日常运维（季度清点）；触发做自动定时任务的条件：冲突行 >20 条，或出现超过 30 天未清的冲突。
- 当前线上冲突行 **0 条**（2026-11-15 实测）。

## D-07 设计令牌引用完整性（D1 未定义变量 / D2 默认层漂移，已修 2026-11-21）

> 编号续 D-06；本条是**已修复**的 dossier，保留根因与判据供以后排查同类问题（不是待办）。

### 现象

- 通知铃铛在四个主题下**恒为浅色**；两个页面的键盘焦点轮廓**完全不可见**（无报错、无日志）。
- 首屏（JS 注入主题前）画布与卡片层级颠倒，主题一注入又"跳"回正常。

### 根因

- **D1**：组件引用了 11 个**从未定义**的 CSS 变量（`--text-color-secondary` 12 处、`--primary-color` 4 处、`--surface-card`/`--surface-hover`/`--primary-50`/`--warn` 等）。带 fallback 的写法让它们"看起来有值"（恒为字面量），不带的写法则让整条声明在 computed-value 阶段失效——`outline: 2px solid var(--primary-color)` 即属后者。
- **D2**：令牌有**两层真相**——`style.css :root`（默认层）与 `config/themes.ts`（运行层）。两者 37 个可比对项中 35 个一致，`--bg` 与 `--surface-raised` 恰好**互换**（`#f8fafc ↔ #f1f5f9`），而 a11y 契约测试只读 `THEMES`，测不出默认层。

### 修复

- 11 个变量全部改指**已定义**语义令牌（`--surface`/`--border`/`--selected`/`--primary-bg`/`--primary`/`--text`/`--text-secondary`/`--success`/`--danger`/`--text-dim`/`--warning`），并删除死 fallback。
- 以 `themes.ts`（可切换的运行时真相）为准修正 `style.css` 默认层，并在原位写明理由与影响面。
- 提交 `53b7d3ee`。

### 验证

- 复扫 `var()` 未定义引用 = **0**；`web/src/styles/design-tokens.test.ts` 6 例锁定（含"默认层与 light 一致"、"令牌文件无颜色字面量"）。
- `theme-spec.test.ts`（30 例）与 `a11y-contrast.test.ts`（7 例）**未改动且仍绿**。
- 反向验证：注入 `var(--definitely-undefined)` 与 `--ds-bad: #ff00ff` 均报错，移除后恢复。

### 遗留

- 默认层与运行层的"双真相"结构仍在（历史原因：四主题由 JS 注入）。测试只能锁 light 主题的一致性，**其余三主题的默认值仍无人校验**——属结构性问题，未在本轮处理。

## D-08 DS 阶段三的六类「静默失效」（2026-11-22，模块一/二/三交付过程中发现）

这些问题的共同特征：**不报错、测试也绿，但功能实际是坏的**。它们不是 DS 本身的缺陷，
而是"把组件换个标签名"这件事在 Vue/PrimeVue/Qt 生态里必然会踩的坑。记录在此供后续排查对照。

### D-08-1 Options API SFC 的组件不会自动注册

- **现象**：`FileMonitor.vue` 是全仓唯一的 Options API SFC。把 `<InputText>` 换成 `<AppInput>`
  后，模板渲染成未知元素（生产环境静默失效）。
- **为什么测试没拦住**：测试用 `stubs` 兜住了组件解析，`findComponent` 照样能命中。
- **判据**：`grep -L "script setup"` 找出所有非 setup 的 SFC，逐个确认 `components: { ... }` 是否登记。
- **修法**：在该文件 `defineComponent` 里补 `components: { AppButton, AppInput, AppToggle }`。

### D-08-2 `@primevue/core` 的 `$variant` 在无插件环境崩溃

- **现象**：只测文案的 i18n 测试（不装 PrimeVue 插件）里，任何用到 `AppInput` 的页面
  抛 `TypeError: Cannot read properties of undefined (reading 'config')`。
- **根因**：`BaseInput.$variant = this.variant ?? this.$primevue.config.inputStyle` ——
  `variant` 为 null 时**无条件**读 `$primevue.config`。
- **修法**：四个渲染分叉统一传 `variant="outlined"`（非 null 即短路）。
- **边界**：`password + toggleMask` 走 PrimeVue `Password`，其 `mounted()` 读
  `this.$primevue.config.locale.passwordPrompt`，**与 variant 无关**，故该形态必须有插件
  （生产 `main.ts` 恒装，不构成实际缺陷）。

### D-08-3 固定 `setTimeout` 睡等在并行下必 flake

- **现象**：`NotificationConfig.test.ts` 的「渲染总开关」单跑必绿、全量并行偶发 5s 超时。
- **根因**：`await new Promise(r => setTimeout(r, 10))` 固定睡 10ms，全量并行时 jsdom 环境加载
  把这 10ms 挤爆，断言在 DOM 还没渲染完时执行。
- **修法**：改 `vi.waitFor(() => expect(...))` 轮询，既消除 flake 又不放宽断言
  （超时仍由 vitest 的 testTimeout 兜底）。

### D-08-4 测试 stub 未随组件改名 → 断言静默失效

- **现象**：模板 `<DataTable>` → `<AppTable>` 后，测试里 `stubs: { DataTable: Stub }` 不再命中，
  `findComponent(Stub)` 恒为空、断言全红（或者更糟：断言写成 `.not.toBeUndefined()` 之类时静默通过）。
- **判据**：替换组件标签时，`grep` 测试文件里被替换的组件名，逐个确认 stub 键同步。
- **同类变体**：`SystemResources.test.ts` 的 `findAllComponents(StubCard)` 断言「3 张卡片」，
  改 `AppCard` 后必须改查 `StubAppCard`，否则恒为 0。这类「断言目标与 stub 绑定」的失败
  最容易被误读成组件 bug。

### D-08-5 `shallowMount` 把封装组件整棵子树 stub 掉，测的是替身不是实现

- **现象**：`NotificationLogsView.test.ts` 用 `shallowMount`，`AppTable` 被 stub 后
  `<Column>#body` 插槽里的 `channelLabel` / `eventLabel` / `errorTypeLabel` **完全不执行**，
  于是"文案翻译"类断言全部失效 —— 等于把要测的东西测没了。
- **为什么危险**：任何"替身里硬编码单元格内容"的写法都能让测试变绿，但它测的是替身。
- **修法**：改用 `mount` + 真实 PrimeVue 插件，让 AppTable 走真实渲染路径。

### D-08-6 scoped 样式对 PrimeVue/Qt 渲染出的内部节点不生效

- **Vue 侧**：`AdapterStatusCard.vue` 的 `.adapter-table` 直接选 `th`/`td`，改 AppTable 后这些节点
  由 PrimeVue 渲染、**不带本组件的 `[data-v-*]` scope 属性**，规则全部失效（表格变回 Aura 默认）。
  修法：用 `:deep()`。
- **Qt 侧**：`QTableWidget` 的 item 委托**不合成**半透明背景 —— 把 rgba 直接写进 `::item` 会渲染成
  明显偏深的主色（同样的 rgba 在 QLabel 上却是正确的近白色）。修法：用 `_composite()` 按 `surface`
  预合成 `#rrggbb`（四主题实测与合成值逐位一致）。
- **Qt 侧另一坑**：窄列（如 34px 的序号列）在 `QHeaderView::section { padding: 10px 14px }` 下会
  **整列渲染为空白**（省略到 0 像素）。修法：item/表头水平内边距交给 Qt 委托默认，只保留竖直内边距，
  行高/表头高用 `setDefaultSectionSize` / `setFixedHeight` 显式设（QSS 的 `::item padding` 只影响
  `sizeHintForRow()`，不改 `rowHeight()`）。

## D-09 API/ASME 编号识别与表示层六类缺口（2026-11-25，批次10 / P1-7.1 收口）

**现象**（依据 `docs/plans/2026-11-25-p1-api-refresh.md` §2/§3）：16 条任务样本 A+B 双通道仅 7/16
全对、40 条历史样本 21/40；查询 target 仅 4/16 生成期望 designator/productcode；有效性登记对
ASME/BY 系列与 BPVC 键全被拒。

**六类根因 → 修法**：

1. ASME 系列词污染 A 代号（`ASME PTC 4-2013`→`ASMEPTC/4`）：新增 `core/std_utils_asme.py`，
   系列词落 `num_prefix`；`core/std_utils.py` 解析链改用 `_try_parse_asme_series`。
2. B 通道无年份硬拒（`API STD 610`/`ASME BPVC Section II Part D` MISS）：`validate_result` 对
   国外/国际代号允许 `year=0`。
3. 多字母/连字符后缀与联合标准（`6D`/`5CT`/`2A-WSD`/`938-C`/`579-1`/`A112.18.1/CSA`）：
   A 通道重写 `_try_parse_api_typed`；B 通道扩 `_NUM` + `extract_number` + `regex_typed_no_year`。
4. 表示层/键畸形（`ASME BB16.5-2020`、`API SPEC 6DD-2021`、BPVC 下载件 `ASME 8.1-2025.pdf`、
   validity 拒绝合法键）：新增 `core/std_number_format.py` 作唯一实现，`CANONICAL_KEY_RE` 放开。
5. 前端 year 真值门丢件（`TaskView.vue` 的 `f.year`）：抽 `resolveScanFields`，后端字段优先、
   `year=0` 不回落不丢件。
6. 查询 target 拼接错/BPVC 变体用卷号当分册：新增 `build_query_target` 统一构造，
   `build_code_variants` 增加 `part`；`num_suffix` 从扫描解析一路透传到适配器。

**验证**：16 条样本 A+B 全对 16/16（修前 7/16），40 条样本 40/40（修前 21/40）；
查询 target 期望命中 15/16（剩余 1 条为联合标准 `ASME A112.18.1/CSA B125.1`，字段无法表达联合段）。
**门禁**：G-010（`std_utils.py` 498→464，`file_utils.py` 453→448，告警档文件不增长）、
G-013（新增 4 个测试文件 + 前端测试）、G-031（core/scan/parser/query/manager 五份模块文档同批）。

## 企微通知排版崩坏 + web_base_url 无入口（2026-11-26，借鉴 MoviePilot 重构）

**现象**：企微通知在微信插件端显示「暂不支持此消息类型」；卡片/markdown 排版崩坏；
所有消息带「未配置站内访问地址」提示。

**根因**：
1. 应用消息优先发 `template_card` / `markdown` —— 微信插件端不支持这两种应用消息类型；
2. `notification.web_base_url` **没有 API/UI 读写入口**（只有 config.json 默认值），用户配置后
   发送侧仍读不到 → 永远降级为「无链接」提示。

**修复（对照 MoviePilot `app/modules/wechat/wechat.py`）**：
默认改发 `msgtype=text`（`title\nbody`、空行折叠、末尾 `点击查看：{url}`、2048 字节分段、
端点带 `safe/enable_id_trans/enable_duplicate_check`）；`markdown`/`card` 变显式选项；
`web_base_url` 接入 `GET/PUT /api/notification/config` + 设置页输入框（三语）。

**回归**：`tests/test_notification_wechat_card.py`（25 例）、`tests/test_notification_api.py`（4 例）、
`useNotificationConfig.test.ts`（web_base_url 读写）。

## D-10 通知正文（body）为空：细节只在 blocks（2026-11-29，v0.232.0）

**现象**：生产 v0.227 只读实测，近 7 天 `notification_log` 按事件统计 `body=''`：
`announce_fetch_summary` 16/16、`announcement_fetch_complete` 16/16、`scan_empty` 14/14、
`notification_delivery_failed` 3/3、`auto_backup` 2/2、`scan_complete` 2/2、`batch_download_complete` 2/4；
同批 `archive_complete` 0/20（已显式设置 body）。通知日志/导出与 body-fallback 渠道只剩标题。

**根因**：52 个构建器中只有 3 个设置 `NotificationMessage.body`，其余把细节放在 `blocks`；
而日志落库、导出、仅正文渠道读的是 `body`。这是**内容载体约定不一致**，不是某个 builder 的笔误。

**修法（类内一次覆盖，不逐改 30+ 构建器）**：
1. `renderer_base.py` 新增 `text_body()`（用私有 `_BodyRenderer` 从 blocks 渲染纯文本，列表块只取前 4 条）、
   `truncate_body()`（≤6 行 / ≤2000 字符，超行给「另有 N 行」提示，空行不计入预算）、
   `ensure_body()`（保留构建器显式 body，只做长度收敛）。
2. 构建出口 `manager._build_message()` 统一调用 `ensure_body()`；落库出口 `NotificationOps.log()`
   在 body 空时用 `text_body()` 回退——两条出口都是单点，未来新增构建器自动获得正文。
3. `aggregate_buffer._build_summary()` 多条路径改用条目 body 首行，避免聚合后 body 只剩标题、counts 被吞。

**判据（可复用）**：任何"只填 blocks"的新构建器，都应经 `_build_message` 断言 body 非空且含关键数字；
若直接在别处构造 `NotificationMessage` 并落库，`log()` 的兜底是第二道防线。

**概念约束（用户裁定）**：颗粒度（正文信息量）与防打扰（同质重复条数）分开配置、分开验证；
静默只影响"是否发"，聚合后的那一条仍须细节完整。见 `docs/reference/notification-user-guide.md` §五。

**回归**：`tests/test_notification_body_granularity.py`（22 例：14 事件表驱动 / 静默与聚合不损颗粒度 / 落库回退与上限）。

## D-11 公告聚合摘要口径混排 + 通知日志列表无法预览正文（2026-11-30，v0.233.0）

**现象**：生产企微实证，一次手动公告检查（检查汇总 + 逐站汇总同属日常桶）聚合后正文：
`公告检查完成 / 日常汇总：2 条通知 / 成功 2 · 警告 0 · 失败 0 / • 来源：手动 / • 总计: 0`。
`2 条通知` 是**聚合条数**、`总计 0` 是**公告新增数**，两套口径混排且无标签，用户读成"总量 0"；
同时 Web 通知日志列表只有标题列，正文要点必须点开详情才能看到。

**根因**：
1. `format_daily_aggregated` 的头行是"聚合 N 条"，明细行逐条取条目正文首行——公告族的两个事件各贡献
   一行无标签计数，口径直接相邻；
2. 公告构建器把"来源"单独占一行、把多类计数挤在一行，聚合时只能被截成首行；
3. 日志列表接口一直返回 `body`，但页面没有对应列。

**修法（只改模板与排版，不改聚合策略/时间窗/频控）**：
1. 摘要第 1 行固定为投递口径 `通知投递：成功 X · 警告 Y · 失败 Z`（三数之和＝聚合条数），删除头行
   `日常汇总：N 条通知`；公告族事件折叠成**一条**语义段（构建器正文首行已写成 `公告抓取：新增 N 条`）；
   其余条目仍按"非 info 优先"列首行。逐站/分类明细不丢——blocks 仍全量合并。
2. 构建器：检查汇总来源并入标题（`公告检查完成（来源：手动）`），正文 `公告抓取：新增 N 条` + 分类行；
   逐站汇总统计行 `总计: N` → `公告抓取：新增 N 条`。三语 i18n 同步。
3. Web 日志列表新增「内容摘要」列：`body` 首个非空行 ≤40 字符 + 省略号，悬浮 `title` 看全文（≤200 字符），
   空正文显示 `—`；详情弹窗不变。

**判据（可复用）**：聚合摘要里不同口径的数字**不得相邻且无标签**；每个数字必须能回答"这是哪一层的计数"。
日志列表的预览列只能做摘要（完整正文归详情），两者不能互相替代。

**回归**：`tests/test_notification_granularity.py`（日常桶语义段折叠 / 无"总计"行）、
`tests/test_notification_body_granularity.py`（公告聚合端到端：标题带来源 + 两语义段 + ≤6 行 + blocks 不丢）、
`web/src/views/NotificationLogsView.test.ts`（摘要截断 / 悬浮全文 / 空 body / 三语）。

## D-11 周巡检 461 处告警：checker 口径漂移 + 收藏路径/孤儿引用（2026-11-30，v0.234.0）

**现象**：生产 v0.232 `data_reconcile_alert` 周巡检报告 461 处：收藏下载已完成但本地路径无效 10、
收藏下载引用公告不存在 1、近期公告命中标准在文件索引无对应 450；库体积 268.45 MB。

**根因（三类，证据见 `docs/ops/2026-11-30-data-integrity-remediation.md`）**：

1. **450 是 checker 口径漂移（449 误报 + 1 真）**：`matched=1` 由 matcher 按"代号+编号（含任意年份/
   被代替号回退）"写入，旧 4b 却按 `(代号,编号,分部,年份)` 精确键比对 → 273 分部命名差异、
   159 新版未下载、17 被代替号命中全部误报；真漂移 1 条为 `GB/T 713.7-2023`（11-20 有匹配、11-28
   重扫后索引无该行，需人工确认文件去向）。
2. **10 条 `done` 路径悬空是"写入时快照未回填"**：下载链路写 `file_index.file_path` 当时的路径，
   扫描/归档按 `normalize_std_filename`（NFKC + 压缩空白）改名后未回填 favorite 表；10/10 均有唯一
   索引文件，只是旧命名（空白/全角括号/解析残留前缀）。
3. **1 条孤儿引用是去重迁移未保护引用**：`_migrate_v72_announcement_dedupe.py` 删了破折号写法的重复行
   2074014、保留归一写法 2074035，未改指 `favorite_downloads.record_id` / `user_favorites.record_id`。

**修法**：

- checker 4b 对齐 matcher（`monitor/reconcile_checks.py::check_announce_missing_file` 改键口径 +
  `superseded_by` 回退），加两条口径测试；生产复算 450 → 1。
- 新增离线干跑修复工具 `scripts/ops/data_reconcile_repair.py`（默认干跑 / `--apply` 双闸
  `--yes` / 单事务 / 审计 / 幂等 / 未决不外改），A 类改指唯一索引路径、B 类双表同事务改指存活行；
  C 类只观察不修复。本 lane **未执行 apply**。
- 库体积：主表 23.4 万行 + 两张迁移列级备份约 46.7 万行，未达 warn 阈值，删除备份需用户确认。

**回归**：`tests/ops/test_data_reconcile_repair.py`（7 例）、`tests/test_monitor_data_reconcile.py`
（4b 口径 2 例 + 原四组正反例/通知/cron/API 权限）。

**遗留**：去重/归档链路仍缺"引用保护 / local_path 回填"的代码级修复（本批只修数据与 checker 口径）；
`GB/T 713.7-2023` 需人工确认。

---

## D-04 运维无容器通道时的受控远程修复（v0.236.0）

### 现象

0.234 的修复工具只能在容器内 `python scripts/ops/data_reconcile_repair.py --apply --yes`；
运维方没有 NAS 的 Docker/SSH 通道，生产 93 项可修漂移无法落地，人工进容器又是用户明确拒绝的路径。

### L3 调用链

| 步骤 | 代码 | 事实 |
|---|---|---|
| 契约 | `pilotstd/monitor/maintenance_ops.py::MaintenanceOp` | op_id/风险/是否写库/是否需备份/是否支持干跑/超时；本批只注册 `data_repair` |
| 干跑 | `POST /api/maintenance/ops/{op_id}/dry-run` → `plan_fn` → `_issue_token` | 只读连接生成计划；签发绑定 `plan_hash` 的 600s 一次性令牌；落 task history |
| 执行 | `POST .../apply {plan_token, confirm:true}` → `_peek_token` → 单飞锁 → 重算计划比对哈希 → 备份 → `apply_fn` 单事务 → 域审计 → after 复核 | 任一环节失败即拒/回滚；包络审计 `MAINTENANCE_OP_APPLY(_FAILED)` |
| 同源 | `pilotstd/monitor/data_repair.py` | CLI 与 op 共用同一实现，杜绝两套逻辑 |

### 判据（就绪度）

- dry-run 计数与 2026-11-30 生产快照一致（93 项 / 94 行 / 1 未决 / 1 观察）；
- apply 前自动备份文件存在；apply 后 `counts.planned_updates == 0`（幂等收敛）；
- `audit_logs` 同时有包络审计与域审计；`/monitor/tasks` 有 `trigger=manual` 记录；
- 令牌过期/篡改/一次性/计划漂移/并发全部被 409 拒绝。

### 边界

- 令牌/锁进程内；多副本需持久化（见 `08-known-boundaries.md`）。
- 备份恢复本身仍需文件系统通道（NAS 管理界面/SMB），框架只保证"备份可下载 + 审计可追溯"。

## D-12 标准查询汇总「级别误报 + 标题重复」（2026-11-30 真机，v0.237.0）

> 编号续 D-11（本文件存在两条 D-11，历史遗留，不回溯重编）。

**现象（用户真机截图，企微纯文本）**：

```
标准查询完成
⚠️ 警告
标准查询完成
查询完成，共 8 条结果
点击查看：http://192.168.1.18:9028/notification-logs
```

查询正常完成（8/58 条结果）却显示 `⚠️ 警告`，且 `标准查询完成` 出现两次、级别行夹在中间。

**根因（两条，均已本地复现）**：

1. **级别错误**：`_builders_batch._build_batch_query_summary_message` 把 `pending`
   （= 需人工确认的标准数，**不是失败**）当作失败映射为 `warning`；
2. **标题重复**：`aggregate_buffer._build_summary` 单条聚合把 `BlockRenderer.render(msg)`
   （含 `⚠️ 警告` 前缀 + 标题行）直接当 `body`；企微纯文本路径 `_format_app_text`
   按「title + body」拼接 ⇒ 标题两次、级别行夹在中间。截图首行/第三行同标题即此路径实证。

**修法**：

- builder 级别改按**失败语义**判定：`failed_items` 非空 / `failed`>0 ⇒ warning；
  `found==0 且 total>0`（全失败/异常）⇒ error；否则 info（**pending>0 也是 info**）。
  pending 只加正文明细行「其中 N 条需人工确认」（三语 i18n）。
- `_build_summary` 单条摘要优先用条目 `body`（构建出口 `ensure_body` 已生成），
  无 body 才用 `renderer_base.text_body()`（不含标题/级别）；不再用含标题的 `render()` 全文。
- `WechatChannel._format_app_text` 兜底去重：剥正文首部标题行（含 `##`/`**` 装饰）与
  `level_prefix()` 级别行，级别行（warning/error）只在标题后出现一次；info 不出现；
  正文为空才回退 `text_body()`；链接「点击查看」去重保持。

**回归**：`tests/test_notification_query_level_text.py`（级别矩阵 8 例 + 精确文本 +
聚合摘要不含标题 + webhook markdown 标题一次 + app 去重回归 + scan_empty/announcement 不被破坏）；
`tests/test_notification_core.py::test_batch_query_summary_pending` 断言语义同步更新。

**遗留**：真实生产版本需在下个版本窗口发布后才消除；`pending` 的「需人工确认」明细与
`query_failed` 单条失败事件仍是两条独立事件，用户需同时看汇总与失败明细。

## D-13 通知正文（body）重复标题 / 级别前缀：契约缺位（2026-11-30，v0.240.0）

**现象（生产取证，近 30 天 `notification_log`）**：`body` 首行以 `title` 开头的条数：
`batch_summary` 1238、`security_alert` 253、`daily` 39、`task_result` 24、`anomaly_alert` 14、
`favorite_created` 2、`scan_empty` 2。实例（`batch_query_summary`）：

```
body == "⚠️ 警告\n标准查询完成\n\n查询完成，共 367 条结果"
```

⇒ 通知日志「内容摘要」列重复显示标题、markdown 渠道标题出现两遍、历史数据继续脏。

**根因**：0.237.0（D-12）只修了两个**产生点**——聚合单条摘要不再用含标题的 `render()`、
企微 app 文本路径自行去重；但 **body 契约本身**仍允许标题/级别前缀进入正文。任何新的旁路
（聚合摘要复用渲染结果、历史行补发/重试、直连渠道的安全告警）都会把重复标题写回日志。

**修法（唯一出口 `ensure_body`，不改渠道发送语义）**：

- `renderer_base.plain_heading()`：标题等价形式归一化（`#`/`##` heading、`**`、`*`），
  与渲染器标题形态一致；`channels/wechat.py` 的 app 文本去重改为复用（消除两套判定）。
- `renderer_base.strip_duplicate_lead(body, title, prefix)`：剥正文**首部**与标题相同（可连续多行）、
  与 `level_prefix(level)` 相同的行；级别前缀行在正文中一律删除（级别由渲染层在标题后只补一次）；
  **只剥整行相同内容**，不做子串匹配（标题是正文前缀时保留，防吞业务正文）。
- `ensure_body()`：剥净后为空 → 三语 `notification.body.title_only_fallback`（「详情见通知记录」/
  「詳情見通知記錄」/「See the notification log for details」）兜底，**永不为空、绝不回退标题**；
  只记 `logger.debug`（`# i18n-allow`），不影响发送。
- **三处出口统一执行**：构建出口 `manager._build_message`、发送出口 `_dispatcher.send_now`
  （覆盖聚合摘要/静默补发/渠道重试）、落库出口 `NotificationOps.log`；直连旁路
  `security_notifier._build_security_message` 与回调重试 `callback_service` 各自显式过闸。

**全量复核（AGENTS §0.0"同类问题"要求）**：用最小合法载荷遍历全部 47 个 EVENT_SPECS 构建器，
**0 个**构建器显式 body 以 title 开头（重复标题全部来自渲染/聚合/历史旁路）⇒ 无需逐个改构建器；
修复前 21 个契约用例红（含 7 类已知命中事件），修复后 71 例全绿。

**回归**：`tests/test_notification_body_contract.py`（表驱动 47 构建器 + 已知命中 7 类精确断言 +
标题等价形式/幂等/过度剥离边界 + `NotificationOps.log` 落库 body + `_dispatcher.send_now` 发送出口）；
同步两条 0.237.0 遗留旧断言（`test_aggregate_buffer.py::test_build_summary_single_item_renders_blocks`
原断言"摘要含标题"、`unit/core/notification/test_message_builders_snapshot.py::test_batch_query_summary_with_results`
原断言 `pending→warning`）——二者在 origin/main 上本就红，属被 0.237.0 修复的缺陷行为。

**遗留**：历史脏数据**不回填**（见 `08-known-boundaries.md`）；级别前缀剥离按"消息当前级别"判定，
info 消息里历史残留的 `⚠️` 行不属本契约范围；真实生产需下个版本窗口发布后才消除。

## 查询输入分类 / 结果分类 / 通知区分（v0.240.0，2026-11-30）

**现象（生产真机）**：输入 `TSG 气瓶安全技术规程 23-2021` → 通知「…查询失败：未找到匹配结果」。
`parse_std_number` 实测：编号前置 `TSG 23-2021` ✅、编号后置名称 ✅、**名称+编号混合 / 纯名称 ❌ None**
（解析链要求代号紧邻编号）；`POST /api/query` 路径 `query_by_numbers` 对解析失败项 `if p:` 静默丢弃，
结果数组比入参短，API 无法区分「未识别」与「未收录」。

**根因**：① 输入解析只有严格语法、无「编号被名称/噪声包住」的容错入口；② 结果没有分类，
`_finalize_query` 把任何 `error_message` 一律当失败逐条发 `query_failed`(error)——
站点「未收录」与输入「未识别」都被报成"标准查询失败"；③ 汇总通知只有 total/found，缺分类口径。

**修法**：
- 新增 `pilotstd/core/query_input.py`（`parse_query_input`/`split_query_inputs`，四形态 +
  NFKC/全角/噪声/多行），`std_utils.parse_std_number` 增加同一套三级容错兜底；
  `query_by_numbers` 改用该入口并**按原顺序回填**未识别结果（`result_kind`/`input_kind`/`raw_input`），
  引擎条目元组修正为七元组且代号用 `raw_code`（保留 `GB/T` 斜杠、`TSG Z` 分类字母）。
- `QueryResult.result_kind` 四分类 + `BatchQueryStats{found,not_found,unrecognized,failed}` 单一来源；
  `_query_notify.py` 产出通知计划：只有 `site_failed` 发 `query_failed`(error)，`not_found`/`unrecognized`
  进汇总明细或引导通知；级别 info/warning/error 按「说明性缺口 vs 站点故障」分档。
- API：`stats` 增 `unrecognized`/`failed`，`results[]` 增 `result_kind`/`input_kind`/`raw_input`（向后兼容）。

**回归**：`tests/unit/core/test_query_input_parse.py`、`tests/unit/manager/test_query_result_classification.py`、
`tests/unit/core/notification/test_query_notification_classification.py`、
`tests/unit/manager/facade/test_query_finalize_notifications.py`、`tests/integration/test_query_input_e2e.py`、
`tests/test_docker_api.py::test_query_stats_four_categories_and_result_kind`。

**证据**：`TSG 气瓶安全技术规程 23-2021` → `mixed_with_name` + 解析为 `TSG 23-2021`；
全未识别 → 单条「标准号未识别」引导；未收录 → warning 汇总（不再红色 error）。

**回滚**：还原本 lane 提交即可（无 DB schema 变更、无生产库写入；API 新增字段均向后兼容）。

**遗留**：`download_by_numbers` 同样对不可解析输入 `if p:` 静默丢弃，本 lane 未扩围（下载 lane 独立改造）；
站点适配器内部 `error_message` 仍以中文文案为准，分类优先显式标注、其次关键字推断。

## CI 失败可取证 + 两个适配器测试去环境依赖（lane ci-failure-forensics，2026-12-01）

**现象**：main push 的 `test-backend` 连续 3 次失败（run 46440842346 / 46444140818 / 46446438080 等），
check-run 注解只有测试名（`::error title=Pytest failure::<nodeid>`），无断言消息/行号；重试步骤
（只重跑失败用例）也失败。典型失败：
`tests/test_adapters.py::TestBaseQueryWithStrategy::test_query_with_strategy_no_results`、
`tests/test_e2e_adapters.py::TestAllSitesCooled::test_all_sites_cooled_returns_graceful`。
本地（Windows + `CI=true` + `-n auto`，单文件/双文件）均通过。

**根因（两层缺陷叠加）**：

1. **可诊断性缺口**：失败摘要只写 nodeid、重试步骤不产 junit、junit 文件不上传 ⇒ check-run 注解与
   artifact 两处都拿不到断言内容；Actions job 日志 API 需 `actions:read`（本仓 token 拿不到，404）
   ⇒ 失败 run 实际上「零信息」。这是发版被阻塞时无法定位的直接原因。
2. **两个用例真实出网**（与进程级污染无关，故「只重跑失败用例」兜不住）：
   - `test_query_with_strategy_no_results` 把 mock 打在 `HbbaAdapter._session.post` 上，而
     `pilotstd/query/network.py::safe_post` 实际走 `session.request("POST", ...)` ⇒ mock 失效；
     实测该用例发出 4 次真实 POST（本地 CI=true 探针），CI 离线环境每次都要 DNS + 重试 `sleep(1)`。
   - `TestAllSitesCooled` 用空 `SiteRotator`（`list_sites()==[]`）替换引擎轮转器 ⇒ 循环没有冷却
     任何站点，「全部冷却」是假前提；随后对真实站点批量查询（探针实测 6 次真实 GET），在 CI 的
     60s 单测超时预算内累积成确定性红。

**修法**：

| 层 | 改动 |
|---|---|
| 取证 | 首跑/重跑 junit 固定 `/tmp/junit-full.xml`、`/tmp/junit-retry.xml`；新增 `if: always()` 上传 artifact `pytest-junit-failures`（`if-no-files-found: ignore`） |
| 注解 | `scripts/ci_failed_nodes.py` 新增 `failure_details()`/`format_annotation()`（断言首行 + file/line + 转义），摘要输出 `::error file=...,line=...::<nodeid>: <消息>` 限 20 条；重跑仍失败→error、重跑通过→warning |
| 测试 | `TestBaseQueryWithStrategy` 每个测试 fresh adapter + session 的 `request`/`post` 双入口 mock，并断言 mock 命中；`TestAllSitesCooled` 改为「替身适配器 + 本测试私有 SiteRotator（无 db）」、pin v1 路由验证冷却语义，断言「全部冷却时零查询请求 + 可读 error_message」；删除其 `if not rotator: self.skipTest(...)` 假绿守卫 → 跳过普查基线 60→59（`tests/test_skip_census.py` 同步） |

**回归**：`tests/test_ci_failed_nodes.py`（+8 例）、`tests/test_ci_workflow_contract.py`（+2 例）、
`tests/test_ci_backend_flake_guard.py`（+1 例）；两个目标测试 hermetic 后单跑 4 例 1.5s
（改造前同条件约 14s 出网等待），两文件 `-n auto` 125 passed / 15 skipped。

**证据**：GitHub REST API check-run annotations（失败 run 只到 nodeid）；本地探针（模拟 socket guard）
计数 4 次 POST / 6 次 GET；junit 文件属性 `failures=2` 与注解解析。

**回滚**：还原本 lane 两个 commit 即可（纯 CI 配置 + 测试，无产品代码/DB 变更）。

**遗留**：① v2 路由（默认）不消费 rotator 冷却状态，`TestAllSitesCooled` 的「全部冷却」语义
由 v1 路径 pin 住验证（v2 行为属产品决策，本 lane 不改）；② 注解只带断言首行，完整 traceback
需下载 artifact（artifact 保留 7 天）；③ 本地全量套件在 Windows 上有两个与本 lane 无关的既有红
（`tests/test_cqis.py` 日期相关、`test_ci_failed_nodes.py::test_end_to_end_with_real_pytest_junit`
高并发下的内层 pytest 环境问题），不影响 CI Linux full 层。

## D-14 查询结果输入元数据缺失 / auto_backup 级别口径 / 名称查询内联入口（v0.246.0，2026-12-01）

**现象（生产 v0.245 实测）**：① `POST /api/query` 输入 `TSG 气瓶安全技术规程 23-2021` →
结果行 `standard_number=TSG 23-2021`、`result_kind=matched`，但 `input_kind=""`、`raw_input=""`，
只有 unrecognized 行有值；② `notification_log` 的 `auto_backup` 历史行正文含「❌ 错误 /
备份可恢复性校验未通过」但 `level=warning`；③ 查询页没有名称查询入口（0.245 因 G-010 行数门禁
只落了文档矩阵 + `/aggregate?q=` 深链）。

**根因**：① `query_by_numbers` 只在自建占位行写输入元数据，命中/未收录/站点失败行直接返回引擎
对象、从未按输入下标回填；② `auto_backup` 是 `info/warning/error` 三态事件，但规格只声明
`("info","error")`、构建器也没有 warning 分支，历史行级别是 v79 按类别 `anomaly_alert` 的保守
回填值；③ `TaskView.vue` 有效行 463 / 警告档基线 472，内联引导若塞在页面里会触发"警告档不允许
增长"。

**修法**：
| 层 | 改动 |
|---|---|
| 查询元数据 | 新增 `pilotstd/query/result_meta.py`（唯一实现）：`apply_number_input_meta`（按原输入下标）、`apply_pipeline_input_meta`（按条目下标，长度不等跳过）、`apply_guidance`（未识别行文案 + `/aggregate?q=<原文 URL 编码>` 深链）；`query_by_numbers` / `_finalize_query` / `docker/api/query.py` 三处接线；`QueryResult` 增 `guidance`/`guidance_url` |
| 通知级别 | `_build_auto_backup_message` 迁入新增 `_builders_auto_backup.py`（守 G-049，348/350），三态：失败/校验未通过 error、成功但有告警（非致命错误文本/大小无法读取/耗时异常）warning、成功 info；演练 `ok=false` 仍 error；规格级别闭集扩为 `info/warning/error`、payload 增可选 `elapsed_ms`；三语文案 4 键 |
| 名称入口 | 新增 `web/src/components/NameSearchGuidance.vue`（只对 name_only/unrecognized 行、同原文去重、最多 3 条），`TaskView.vue` 仅 +2 行接入；Web 三语 `task.name_search.*` |

**回归**：`tests/unit/manager/test_scheduled_service_query_stats.py::TestQueryInputMeta`、
`tests/integration/test_query_input_e2e.py`（混合输入/四类行元数据）、`tests/test_docker_api.py`
（四分类行字段 + guidance 深链编码）、`tests/test_backup_drill.py::TestAutoBackupLevelMatrix`
（表驱动三态 + 演练一致性 + 三语）、`tests/test_notification_level_matrix.py`（规格闭集）、
`web/src/components/NameSearchGuidance.test.ts`（文案/深链 URL 编码/去重上限）、
`web/src/views/AggregateSearchView.test.ts`（中文 `?q=` 深链解码后检索）。

**回滚**：纯增量字段与分支，可按 fix 单独 revert；`auto_backup` 构建器再导出保证旧导入面无损。
无 schema/迁移变更。

**遗留**：历史 `notification_log` 行不回填（级别推断值，见 `08-known-boundaries.md`「自动备份通知
历史级别边界」）；管道查询 `raw_input` 回显规范编号（无用户原文）；`elapsed_ms` 生产者（调度器）
暂未传参，传入即生效。

## D-15 Win 端五个真实 bug 热修（v0.249.0，2026-12-01，Win B0）

**来源**：`docs/plans/2026-12-01-win-web-alignment-assessment.md` §九（7 条真实 bug）中的前 5 条；
本批只修缺陷，不做能力对齐，不改 Web/docker，无 schema/迁移。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| BUG-1 | 归档后工作表格状态不变、完成弹窗恒「已归档 0 个/跳过 0 个」、任务中心 0/0（文件实际已移动） | `facade/_organize.py::archive_standards()` 接收 `on_result` 却从未调用；UI `_archive_results` 只由该回执填充 | organizer 结束后按 `result["items"]` 回放回执（源路径/标准号匹配输入下标；去重项→跳过）；回执文本收敛到新 `facade/_receipts.py`；自动管线回执下标映射回原始 `parsed` 下标；UI 三态统计 `(saved, failed, skipped)` |
| BUG-2 | 切暗夜黑/护眼绿/科技蓝后窗口变深，但按钮/表格/弹窗/输入框仍浅色 | 五个 `Base*` 的 `theme` 默认硬编码 `"light"`，全仓零调用点传参；`_apply_theme` 只套全局 QSS（控件级 QSS 优先） | 新增 `ui/theme_state.py` 进程级当前主题（配置中文名↔令牌主题键唯一映射）；`Base*` 构造默认跟随、新增 `set_theme()`；`refresh_open_widgets()` 重套已打开控件 |
| BUG-3 | 被代替/过期标准「生效状态」列不着红 | `query_flow_engine._STATUS_COLOR_MAP` 仅 6 键；`_query_ops` 另有第二份 if/elif 映射 | 映射以 `Status` 枚举为键覆盖 9 态（被代替/过期→danger 红，与 Web `stdStatus.ts` 同口径）；不可下载覆盖排除废止族；`_query_ops` 消费引擎单一映射 |
| BUG-4 | 归档完成后任务中心最新一条业务名是「扫描」 | `_register_task("保存", ...)` 的 `type_map` 无「保存」键 → `TaskType.SCAN` | 新增 `TaskType.ARCHIVE`，「保存」→ ARCHIVE；任务中心业务名取既有 i18n 键 `task_save`（保存/儲存/Save） |
| BUG-5 | 对库中已存在的标准再下载 → 汇总显示「失败 1」（实际已存在跳过） | `download_stream` 对 SKIPPED 统一写「采标受限」并一律记 `skipped_exists`；UI 用总数减法推失败数 | 门面按引擎 `error_message` 区分「已存在/采标」并分别计数与回执；UI 汇总分列成功/失败/两种跳过；任务中心失败只计真失败；通知 `skipped`=两者之和（既有载荷契约） |

**同批收口（BUG-6，评估报告建议）**：删除 UI 侧重复 `upsert_file_index` 与
`determine_status_label`（归档器已用 `normalize_status_for_write` 单一写点写 file_index；
旧 UI 映射把 即将实施/过期 归成「现行」）。

**回归**：`tests/unit/manager/facade/test_archive_receipt_contract.py`（真实 `OrganizerService` + 临时文件
端到端，替换旧「替身自回调」掩盖契约的写法）、`tests/gui/test_archive_receipt_ui.py`、
`tests/gui/test_theme_follow.py`、`tests/gui/test_query_flow_engine.py`（表驱动全枚举）、
`tests/gui/test_task_center_dialog.py`、`tests/gui/test_download_summary_three_states.py`、
`tests/unit/manager/facade/test_download_handler.py`、`tests/unit/manager/facade/test_auto_handler.py`、
`tests/test_task.py`。

**回滚**：按 bug 单独 revert；新增 `theme_state.py` / `_receipts.py` 为叶子模块，无 schema/迁移；
`TaskType.ARCHIVE` 为纯增量枚举值（task_queue.task_type 为 TEXT，旧行不受影响）。

**遗留**：主题切换的"旧控件"处理为**重套样式**（`refresh_open_widgets`）而不是重建窗口——
全局 QSS（`themes.py COLOR_SCHEMES`）仍是第二份色值来源，非 `Base*` 控件只随全局 QSS 变化，
令牌化留待 B5；回执文本仍是文本契约（机器键化留待 B3 逐条状态接线）；下载 `download_batch`
路径（`download_by_numbers`）因引擎 `_collect_batch_stats` 只在 `pilotstd/download/` 内，
本批未改（受改动范围约束），其 `skippedAdopted` 统计仍不区分已存在/采标。

## D-16 Win B1 查询语义对齐（v0.250.0，2026-12-02）

**来源**：`docs/plans/2026-12-01-win-crossplatform-alignment-whitepaper.md` §十二 B1；
`docs/plans/2026-12-01-win-web-alignment-assessment.md` §二 2.1/2.2、§九 BUG-7。
**范围**：Win 消费共享四分类 + 输入容错接入解析链 + 扫描期索引写点收敛；不改 Web/docker、
不改共享分类实现、无 schema/迁移。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | Win 查询完成只看到「已查询/空白」；站点网络失败被折叠进「待确认」且无原因；看不到输入形态/原始输入 | `_query.py::on_query_result_ready` 只写 9 个单元格，不读共享 `result_kind/input_kind/raw_input/guidance`；汇总按 `next_action` 7 桶，`effect_status` 为空的路由进 pending | 新增 `query_result_semantics.py`（分类/计数只消费共享 `resolved_kind()` + `BatchQueryStats.from_results()`）；工作状态列按四分类显示、新增「输入形态」列、两列 tooltip 带原始输入/原因/引导；汇总弹窗顶部四类计数 + 站点失败单列原因 + 未识别单列引导 + B2 占位说明；`on_query_finished` 把结果交给 `QuerySummaryHandler.set_query_results()` |
| 2 | 名称+编号混输文件名（`TSG 气瓶安全技术规程 23-2021.pdf`）扫描静默丢；CSV 同形态行进失败清单 | Win 解析链走 `StandardParser.parse`（严格通道要求代号紧邻编号），0.241 容错只在 `std_utils.parse_std_number` | `StandardParser.parse()` 严格通道全失败后回退 `parse_std_number`（唯一实现），命中用规范编号构建 `ParsedStdInfo`；`raw_filename`/`source_name` 保留原串供展示，`std_name` 不写混输串；纯编号/名称-only 行为不变 |
| 3 | 单文件扫描后 `file_index` 被写成「现行」，但尚未查询有效性；后续查询失败/未归档时留下错误状态 | `_scan.py::_scan_single_file` 扫描成功即 `upsert_file_index(..., Status.ACTIVE)`（P3，BUG-7） | 删除扫描期写入；file_index 单一写点归 organizer（查询/归档结果到达后按真实状态写入，B0/BUG-6 已收口）；扫描只登记工作区 |

**回归**：`tests/gui/test_query_result_semantics.py`（四分类/计数/文案/tooltip/三语键）、
`tests/gui/test_query_four_kinds_ui.py`（mock manager 返回 4 类结果 → 表格/汇总）、
`tests/unit/scan/parser/test_tolerant_input.py`、`tests/gui/test_scan_input_tolerance_and_state.py`
（单文件扫描/CSV 容错 + 扫描后 file_index 无记录）、`tests/gui/test_query_flow_engine.py`
（四类工作状态 + 输入形态列）、`tests/gui/test_table.py`（11 列）。

**回滚**：三个改动可分别 revert；新增 `query_result_semantics.py` / `query_result_kind_panel.py`
为叶子模块；列新增是纯增量（`_add_table_row` 补空单元格），无 schema/迁移。

**遗留**：① 聚合搜索窗口（名称查询入口）属 B2，本批只给文字引导与占位说明，不新开窗口；
② 名称列在网站未返回名称时回显扫描原串（`source_name`），若上游解析器未来补名称提取可去掉；
③ 查询汇总的空桶（归档/下载等 next_action 分栏）与四分类面板并存，后者不替代前者；
④ mock 环境下个别行可能停留在「查询中...」（既有后端链路问题，非本批引入）。


## D-17 Win 网络底座四缺口（2026-12-02，v0.252.0，Win B0.6）

**现象（修复前）**

1. Win 失败下载只写 `task_queue` 永不重试：retry drain 只有 Docker 调度器调用（P0 行为缺口）；
2. 断网/站点全挂时查询直接报错：请求前只「命中缓存」，失败后不回退旧值；
3. 用户看不到整体网络状态（只能看到零散站点失败），无法判断「是我断网还是站点挂了」；
4. `query/defense_probe_report.py` 反向 `import docker.manager`（Core→Server 宿主越界，V2）。

**修法**

| # | 修法 | 文件 |
|---|---|---|
| 1 | Win retry drain：QTimer 60s 调 `download_engine.retry_pending()`，离线暂停、恢复补一次、启动延迟首个 tick | `ui/runtime/retry_drain.py`、`main_window/parts/_network_ops.py` |
| 2 | 三态 `NetworkStateService`（Qt/socket 探测 + 站点反馈 + 订阅广播） | `platform/network_state.py` |
| 3 | 离线策略纯函数 + 离线下载本地排队（data 目录 JSON，500/24h） | `platform/offline_policy.py`、`platform/offline_queue.py`、`handlers/download_offline.py` |
| 4 | stale 缓存回退：`QueryResult.cache_state/cached_at` + 失败回退旧值（只读、不改命中语义） | `query/models.py`、`query/engine/_single.py`、`query/engine/_stale_cache.py`、`_report.py` |
| 5 | 统一网络错误分类（异常/状态码/文案 → reason + 可重试），与下载链 reason 单向对齐 | `core/network_errors.py` |
| 6 | V2：去 docker import，`manager_provider` 注入（默认 None 离线安全） | `query/defense_probe_report.py` |
| 7 | UI 接线：三态横幅/状态栏/恢复 Toast/离线排队/离线公告跳过；i18n 三语 | `ui/widgets/network_banner.py`、`main_window/parts/_network_ops.py`、`handlers/*`、`i18n/*.json` |

**回归守护**：`tests/unit/platform/test_network_state.py`（状态机/探测/订阅/TTL）、
`tests/unit/platform/test_offline_policy.py`（行为矩阵）、`tests/unit/platform/test_offline_queue.py`（持久化/上限/TTL/坏文件）、
`tests/unit/ui/test_retry_drain.py`（fake timer/离线暂停/恢复/异常兜底）、
`tests/unit/query/test_stale_cache_engine.py`（命中/回退/过期标注/force_refresh/无缓存）、
`tests/unit/core/test_network_errors.py`（分类表 + 与下载链口径对齐）、
`tests/unit/query/test_defense_probe_no_docker.py`（AST 无 docker import + provider 注入）、
`tests/gui/test_network_banner.py`（横幅三态/重试/离线排队/恢复）。

**回滚**：网络底座均为新增模块；退化为现状只需不创建服务/不启动 drain（或后续
`network.offline_mode_enabled=false` 开关），stale 回退由 `use_cache` 控制，V2 注入默认 None 不影响既有传参路径。

**遗留**：多实例并发写同一张离线排队文件（后续接入单实例锁/文件锁）；离线排队 UI 未提供逐条取消；
OCR 模型下载离线排队仅策略层判定（UI 入口未接）；`QNetworkInformation` 在不同 Qt/Windows 版本的行为需真机回归。

## D-18 Web 通知颗粒度：有效性报告重复/级别误报 + 扫描原因误报 + 名称缺口（v0.254.0，2026-12-02）

**来源**：生产 Web 通知复核——`notification_log` id=5368/5370（`validity_batch_report`，
`aggregated_count=2`，body 两段报告且后段重复前段）+ `scan_complete`（804 文件 / 757 成功 /
29 无法识别，PDF/DOC/DOCX 全写"文件格式无法识别"）+ 用户指出变更明细只有裸标准号。
**范围**：`pilotstd/core/_validity_pipeline.py`、`notification/_builders_validity.py`、
`manager/facade/_scan.py`、新增 `scan/filename_classifier.py`、迁移 v82；不改 docker/web/
platform/ui；无新 API。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | 一条有效性通知里出现两份报告：先"检查总数 28 / 变更 10"、后"检查总数 68 / 变更 18"，后段重复前段全部 10 条变更 | `_apply_validity_result` 每 10 条变更发一次 `validity_batch_report`；终态报告同 event_type → 聚合器 `_send_merged` 拼接两条 body（id=5368/5370 `aggregated_count=2`） | 删除中间进度通知，**一轮 1 条终态报告**；进度改每批 info 系统日志 + 任务中心；`change_detail` 按标准号去重并保留顺序（pipeline + builder 双保险） |
| 2 | "未知 → 现行/即将实施"这类**正常变更**也显示 ⚠️ 警告；`failed=0` 仍有警告感 | 构建器 `level = warning if (changed>0 or failed>0)`——把"有变更"当失败，违背 N-02 | 级别：`failed==0 → info`、部分失败 `warning`、全部失败 `error`；`changed` 不参与；标题按失败数参数化（无失败中性标题）；`event_spec` levels 补 error |
| 3 | 文案"检查总数：N"易被读成库内快照总量 | 中间进度与终态共用同一模板，`count` 含义随发送点变化 | 改"本轮检查：N 个标准 / 本轮变更：C 条，失败 F 条"，明确轮次口径 |
| 4 | 扫描结果把 PDF/DOC/DOCX 的未识别原因全写成"文件格式无法识别" | `_scan.py:69/:158` 两处 `failed_files` 原因硬编码 | 新增 `scan/filename_classifier.py` 纯函数（格式不支持/公告·文号/非标准资料/缺年份/标准号无法识别）；两条扫描路径共用；`failed_files` 仍只保留 path/reason |
| 5 | 变更明细 `GB 50517-2010 — 未知 → 现行` 只有裸标准号，无名称 | `_std_name` 只查 `announcement_record`；`check_standard()` L2 丢弃查询结果名；`standard_validity` 无名称列（生产 1196 行中 146 行四源无名称） | 名称回退链 announcement → file_index → download_queue → standards → 本轮 L2；构建器兜底"（名称未获取）"；`check_standard()` L1/L2/L3 回传名称；`update_status()` 补写 `std_name` |
| 6 | 名称缺口会反复出现（每次都要查四张表） | `standard_validity` 是有效性域唯一状态表，却没有名称列 | 迁移 v82：增 `std_name TEXT NOT NULL DEFAULT ''` + 四源保守回填（只填空、不覆盖非空、幂等）；`CURRENT_SCHEMA_VERSION` 81→82 |

**回归**：`tests/test_validity_notification_granularity.py`（级别矩阵/去重/名称兜底/聚合 body
不重复/单轮单条）、`tests/test_scan_failure_classifier.py`（生产 10 文件表驱动 + 两条路径）、
`tests/test_migrate_v82_validity_std_name.py`（列/四源回填/不覆盖/幂等）、
`tests/test_validity_checker_full.py::test_no_intermediate_batch_report`。

**回滚**：①通知侧改动可分别 revert（pipeline/builder 两文件）；②迁移 v82 只加列 + 保守回填，
回滚需新增迁移（P-106 不改已执行迁移），旧代码不读该列不受影响；③分类器是新叶子模块，
删除后恢复旧硬编码原因即可。

**遗留**：见 `27-implementation-log.md` 本批"遗留/风险"（长检查过程可观测性、名称回退查询
成本、146 行四源全空、分类只依据文件名）。

## D-19 有效性名称回填「队头饥饿」（v0.261.0，2026-12-03，迁移 v83）

**来源**：生产 `task_execution_history`（v0.259.0 已部署）——`validity_name_backfill` 连续三轮
（00:47 / 02:21 / 05:29 UTC）`processed_count=50, succeeded_count=0, failed_count=0,
skipped_count=50`、`summary="处理 50 条，全部成功"`、约 7 分钟/轮；`standard_validity` 现状
364 empty / 832 filled（生产只读确认）。
**范围**：`pilotstd/core/validity_name_backfill.py`、`pilotstd/core/task_status.py`（summary 参数）、
`pilotstd/core/db/_migrate_v83_name_backfill_rotation.py`（新迁移）、`pilotstd/i18n/*.json`（1 键）；
不改 docker/web/ platform/ui；无新 API。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | 名称回填每轮 7 分钟、任务历史连续多轮 `succeeded=0, skipped=50`，补名数长期不涨 | 选行 `ORDER BY last_checked_at NULLS FIRST, created_at ASC LIMIT 50`，且**只有查到名称才出队**；队头 50 条旧行 L2 无名称 → 每轮重复同一批（队头饥饿），其余 364 条空名行轮不到 | 迁移 v83 增 `name_backfill_attempted_at`；每条尝试（found/missing/failed/不可解析/空号）本轮结束批量推进；两阶段选行（未尝试优先 → 循环后 attempted_at 最久优先重试） |
| 2 | 任务历史摘要「处理 50 条，全部成功」与实际「一条没补到」矛盾，无法据此判断效果 | `build_summary` 按 `failed==0` 落 success 模板；`skipped=missing` 但摘要不提补名数 | `mark_task_counts` 增可选 `summary`；回填器用 i18n 模板「处理 N 条：补名 X / 无名称 Y / 失败 Z / 剩余 R」；计数严格守恒（`skipped=missing`，失败单列） |
| 3 | 失败/不可解析的行可能永远占队头 | 旧逻辑失败不写任何标记 | 失败/不可解析/空标准号同样推进 `attempted_at` |

**回归**：`tests/test_migrate_v83_name_backfill_rotation.py`（注册/列可空/幂等/旧库升级/表缺失/
PRAGMA 失败）、`tests/unit/core/test_validity_name_backfill_rotation.py`（120 条 50/50/20 三轮
不重复、循环后重试、未尝试优先、补名不覆盖、dry_run 不写、失败推进）、
`tests/unit/core/test_validity_name_backfill.py`（两阶段 SQL/摘要口径）、
`tests/test_task_history_partial.py`（显式摘要覆盖/不掩盖异常）、
`tests/test_docker_scheduler.py`（严格守恒计数口径）、`tests/test_migrations_latest_schema.py`。

**回滚**：回退代码即可恢复旧选行；`name_backfill_attempted_at` 列保留无害（NULL 等价「从未尝试」）。
**不要删列**：SQLite 旧版本不支持 `DROP COLUMN`，删列需重建表且有数据风险。回退后若需止血，
把 `validity.name_backfill_enabled` 置 `false`。


## D-20 名称回填 found=0（L2 入参编码错误，v0.262.0，2026-12-04）

**来源**：生产 v0.261.0（schema 83）`task_execution_history` 实证——轮转已生效
（`name_backfill_attempted_at` 已推进 150 行、每轮换批），但连续多轮 `found=0 / missing=50`，
364 条空名不降。抽样：`GB/T 5293-1999`、`GB/T 3104-1982`、`GB/T 50392-2016`、`GB/T 7724-2008`
经正常查询 API 都能拿到名称 ⇒ 排除网络/站点。
**范围**：`pilotstd/core/validity_checker_support.py`（公共 helper）、
`pilotstd/core/validity_name_backfill.py`、`pilotstd/core/validity_checker.py`；
`docker/name_backfill_trigger.py`（新模块，手动触发）、`docker/scheduler.py`（`trigger` 参数透传）、
`docker/api/validity.py`（`POST /api/validity/name-backfill/run`）。无 schema 变更。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | 回填连续多轮 `found=0 / missing=50`，空名数不降 | `_query_standard_name` 传 `parsed["code"]`（`GBT`）+ 6 元组；适配器拼 `GBT 5293-1999` 匹配不到站点 `GB/T 5293-1999`。对照 `manager/scheduled_service.query_by_numbers` 注释/实现：必须 `raw_code` + 7 元组 | 抽 `build_l2_query_item(parsed)`（`raw_code` 优先、缺失回退 `code`；7 元组带 part/prefix/suffix）；回填改用它 |
| 2 | 有效性 L2 校验命中率被同一编码缺陷压低（状态判定证据变少） | `ValidityChecker._check_l2` 同款 `parsed["code"]` + 6 元组（同类缺陷） | `_check_l2` 改用同一 helper（同类复核） |
| 3 | 部署后要等 6h 才能验证 found 是否恢复 | 只有定时任务入口 | 新增 `docker/name_backfill_trigger.py`（后台单飞）+ `POST /api/validity/name-backfill/run`（admin + CSRF，进行中 `started=false`）；台账触发方式记 `manual` |

**同类复核**：全仓 `query_standards([(` 手写元组点——`manager/scheduled_service.query_by_numbers`
（生产正常查询，已是 raw_code + 7 元组）、`validity_checker._check_l2`、`validity_name_backfill._query_standard_name`；
其余适配器 `query_standards(standard_number: str)` 是站点级实现，不涉及该元组口径。修复后 core 内
不再有手写 6 元组调用点。

**回归**：`tests/unit/core/test_l2_query_item.py`（helper 契约 + `_check_l2` 捕获入参）、
`tests/unit/core/test_validity_name_backfill.py`（raw_code 命中 found=1；对照 `GBT` 必 missing）、
`tests/test_docker_name_backfill_trigger.py`（单飞/异常释放锁）、
`tests/test_api_validity_name_backfill_run.py`（admin/CSRF/401/403/进行中 started=false）。

**回滚**：回退代码即可（无 schema 变更、无数据修复）；手动触发 API 一并消失，定时任务恢复旧行为。

## D-21 Win 视觉令牌第二色源（主题/QSS 漂移 + 内联硬编码色，v0.263.0，2026-12-04）

**来源**：Win 端硬编码数据审计（2026-12-04，A 类 P0 视觉令牌第二色源；审计件在独立分支，
未随本批合并）。
`pilotstd/ui/themes.py` 手写全局 QSS 配色（4 主题 × 20 键、76 hex / 4 rgba），与 Web 生成的
`THEME_COLORS`（43 键/主题）仅 5 键重名、四主题实测 5 处漂移；另有约 22 处控件内联写死色值
（`query_flow_engine` 状态色 `#008000/#0000ff/#ff0000/#808000`、网络横幅、设置页提示、
待确认对话框、状态栏、进度条等）。用户可感知：改主题后状态色/横幅/提示不跟随，且与 Web 端不一致。
**范围**：`scripts/gen_win_tokens.py`、`pilotstd/ui/tokens_generated.py`、`pilotstd/ui/themes.py`、
新增 `pilotstd/ui/theme_tokens.py`、`pilotstd/ui/__init__.py`、`pilotstd/core/selfcheck.py`、
`desktop/PilotStd.spec` + 新增 `desktop/PilotStd.manifest`、约 10 个 UI 文件内联样式、
`web/src/config/themes.ts` / `styles/design-tokens.css` / `style.css`、新增 G-058 门禁。无 schema 变更。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | 切主题后菜单/工具栏变、状态色/横幅/提示不变 | 全局 QSS 与控件内联样式各写死一份色值；内联样式优先级更高且不随主题 | 新增 `theme_tokens.token_color/qss_color/qss_foreground/qss_badge`，全部内联样式改为按当前主题取语义令牌 |
| 2 | 同一主题 Web 与 Win 主色/边框不一致（经典白 `#6366f1` vs `#5c5ef2` 等 5 处） | `themes.py COLOR_SCHEMES` 是手写第二色源，与 `themes.ts` 漂移 | 生成器按 `QSS_KEY_TO_TOKEN` 从 Web 主题令牌生成 `QSS_COLOR_SCHEMES`（4×20），`themes.py` 只保留 QSS 结构模板 |
| 3 | 状态色红/绿刺眼、白底对比度不足 | 用了 Web `success/danger/info`（fill 基色）当文字色（白底对比度 3.76/2.28） | 状态着色改用 `successText/dangerText/infoText/warnText`；补四主题对比度契约（文字对 surface ≥4.5:1） |
| 4 | 改 Web 主题后 Win 无感；QSS 字体栈与 Web 无共同来源 | QSS 20 键有 3 键（gridline/hoverBg/logBg）Web 无同名令牌（surface_alt 与 surfaceRaised 四主题逐键相等）；字体族写死在 `themes.py` | Web 四主题补 3 键（值与旧 QSS 逐键一致 ⇒ 视觉零变化），surface_alt 直接映射 surfaceRaised；`design-tokens.css` 补 `--font-family-*`（`style.css --sans/--mono` 改别名），生成器输出 `QSS_FONTS` |
| 5 | 125%/150% 缩放与混合 DPI 下界面糊/错位 | 仓库无 Windows manifest ⇒ Qt 走 per-system DPI 近似 | 新增 `desktop/PilotStd.manifest`（PerMonitorV2 + true/pm + longPathAware）+ spec `EXE(manifest=...)`；manifest 进包、`--selfcheck` 读回校验 |
| 6 | 改完下一个人又把 hex 写回来 | 无 Win 侧视觉字面量门禁（G-055 只扫 web/src） | 新增 G-058（AST 扫 `pilotstd/ui` + `main.py` 字符串常量；允许清单仅生成产物；不设基线 A=0），接入 `check_all --fast` / CI / gates.md / README |

**同类复核**：全仓 `pilotstd/ui/**` + `main.py` 的 hex/rgba 命中已从 25 处字面量降到 **0**
（G-058 实测），生成模块 `tokens_generated.py` 为唯一允许项；`Base*` 控件原本已令牌化，未回退。

**回归**：`tests/test_win_tokens_sync.py`（生成幂等/QSS 键空间/回滚快照）、
`tests/test_win_theme_contrast.py`（四主题文字色 ≥4.5:1，20 例）、
`tests/gui/test_themes.py`（生成链/回滚开关/模板无字面色值）、`tests/gui/test_theme_follow.py`（不回归）、
`tests/gui/test_network_banner.py`（横幅主题跟随）、`tests/gui/test_query_flow_engine.py`（状态色主题跟随）、
`tests/test_check_win_visual_literals.py`（门禁 13 例）、`tests/test_selfcheck.py`（自检 5 例）。

**回滚**：① 配色：`PILOTSTD_LEGACY_QSS=1` 用 v0.262.0 手写快照（保留一版，0.264.0 删）；
② 整批：revert 提交并重跑 `gen_win_tokens.py --check`；③ 系统级显示：仅应急回滚 manifest
（同时回滚 selfcheck 检查）。详见 `docs/ops/2026-12-04-win-visual-regression-rollback.md`。

## D-22 手动触发名称回填不落任务历史（v0.267.0，2026-12-05）

> **2026-12-06 复核（重要）**：生产最终历史中 manual 行**存在**（151827/151841/151852 等），
> 当时查不到是读取时机过早/观测未覆盖后续行；**根因未证实**。本 dossier 的缓存/兜底链修复
> 按**防御性保留**，不得再作为“已证实根因”引用；边界见 `08-known-boundaries.md` 同条。

**来源**：生产 v0.266.0（schema 83）12-05 06:44 本地快照——触发前
`task_execution_history` 最大 id=151500（cron partial）；06:40:21 起 4 次
`POST /api/validity/name-backfill/run` 均返回 `{"started": true}`，06:40–06:52 空名计数
29→16→13→12（说明确实跑了），但再次查询**最大 id 仍是 151500，没有任何 manual 行**；
同时段 app.log 只有「名称回填手动触发已启动」、无异常日志。已知 manual 行在 12-04（v0.262.0）
曾正常写入。证据等级中高：NAS 06:55 后不可达，06:42 之后日志缺失。

**根因**：
1. `pilotstd/core/task_status.py::_record()` 对 `task_history.write_execution_record()` 的异常
   只 `logger.exception` **静默吞掉**——没有重试、没有补偿、失败不可见；
2. `pilotstd/core/task_history.py::_get_db()` **每次写库新建 `Database`**（`__init__` 跑
   `PRAGMA journal_mode` + 迁移 checksum 校验 + 新开连接），后台线程/网络卷（WAL/锁抖动）上
   比调度器复用的长连接脆弱——与「同一轮 `write_std_name` 用长连接成功、历史行缺失」一致；
3. 手动入口 `_run_once()` 的 `from .scheduler import ...` 在 try 之外，导入失败时线程直接退出，
   同样无任何 manual 记录。

**范围**：`pilotstd/core/task_status.py`（显式 db + 失败 ERROR）、`pilotstd/core/task_history.py`
（Database 缓存 + 返回是否落库 + 兜底链接线）、新增 `pilotstd/core/task_history_fallback.py`
（独立连接直写 + spool + 补写）、`docker/name_backfill_trigger.py`（导入/调用失败同步兜底行）。
无 schema 变更。

| # | 现象（用户可见） | 根因（证据） | 修法 |
|---|---|---|---|
| 1 | 手动回填跑成功但任务历史查不到 manual 行 | 写库异常被 `logger.exception` 吞掉；每次写库新建 Database 的初始化路径在后台线程更脆弱 | 兜底链：Database 缓存 → 独立连接直写 → spool + ERROR；`write_execution_record` 返回是否落库 |
| 2 | 失败后完全没有痕迹，无法排障 | 无 spool/无 ERROR、内存缓存也不标记 | ERROR 留痕 + `<data_dir>/task_history_spool.jsonl` 可追溯/补写；缓存标 `history_write_ok=false` |
| 3 | 导入失败时「started=true 却永远无行」 | 导入在 try 之外、线程顶层无兜底 | `_run_once` 导入/调用失败同步补 `trigger=manual` error 行 |

**同类复核**：`capture_task_error` / `observe_task_error`（全部 cron 任务）与 maintenance op
dry-run/apply、backup_drill 手动入口都走同一 `_record`/`write_execution_record` 入口，
本次在唯一入口修复 → 类内全覆盖；cron 行为不回归（测试断言 `trigger=cron`、计数口径不变）。

**回归**：`tests/test_manual_backfill_history.py`（8 例：真实后台线程 manual 行 / cron+manual
同口径 / spool 与直连兜底 / 线程内失败非静默 / 调度器异常与导入失败兜底行 / API 读取）。

**回滚**：回退三个 core 文件 + `docker/name_backfill_trigger.py`；spool 文件只含待补写执行历史行，
可人工删除；无数据/迁移影响。

## D-23 分部族名回填 + 脏数据清洗（v0.267.0，2026-12-05，迁移 v84）

**来源**：用户拍板三件事（不写「第1部分…」到基号行 / 手动触发必须落历史 / 3 条脏数据先 dry-run）；
生产剩余空名 12 条中 `GB/T 713-2023`、`GB/T 713-2025`、`GB/T 985-2008` 属分部类（`file_index` 无
分部分行 ⇒ v0.265 DB 已知分部回退不触发），另有 3 条无意义脏记录。

**B 分部族名回填**：新增 `pilotstd/core/validity_part_family.py` + 迁移 v84
`standard_validity.std_name_source TEXT`（可空/不回填）。仅「基号无 part + 语义白名单代号族」试
唯一 `.1` 候选；命中后剥离名称尾部「第N部分…」得族名，写 `std_name` +
`std_name_source='sub_part_inferred'`；推不出族名不写（`sub_part_name_unresolvable`）、候选未命中
记 `index_missing_part`，两者进 stats 与任务摘要。回滚 SQL 见 `core.md` 与运行手册。

**C 脏数据清洗**：新增维护 op `standard_validity_dirty_cleanup`
（`pilotstd/monitor/validity_dirty_cleanup.py`）：plan 识别前后空白 / `WORD ` 非法前缀 / 代号缺失
仅数字，列出 `id/原值/模式/动作`；apply 只删计划行、自动备份、审计
`STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE 同事务、幂等；**不自动 apply**，dry-run 待用户批准。
**后续（2026-12-06 09:37）**：生产已签字执行：`planned_deletes=3`、`applied_rows=3`、1196→1193；
备份 `pilotstd_maintenance_standard_validity_dirty_cleanup_20261206_093735.bak`、`audit_log_id=12668`；
复验 planned=0、三 id 查无（`docs/ops/2026-12-06-nas-recovery-verification.md` §三）。

**回归**：`tests/unit/core/test_validity_part_family.py`（32 例）、
`tests/test_migrate_v84_std_name_source.py`（6 例）、
`tests/test_validity_dirty_cleanup_ops.py`（23 例）、
`tests/unit/core/test_validity_name_backfill.py`（19 例，含 `.1` 有界候选调用次数）。

**回滚**：B 回退代码 + `UPDATE standard_validity SET std_name='',std_name_source='' WHERE
std_name_source='sub_part_inferred'`；C 用 apply 响应 `backup_file` 恢复备份。
