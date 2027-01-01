# 功能接入/改造设计说明：缓存配置与缓存维护归属收口（GOV-04）

> 按 `docs/templates/feature-intake.md` 填写；对应治理开放项 GOV-04（设置/运维信息架构收口）。
> 依据入口地图原则：**设置只放配置与偏好；运行状态、任务队列、执行历史、受控维护操作属于运行与维护**。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | GOV-04：设置 → 系统仍保留“缓存管理”，同时含容量配置、使用量/状态/明细与“立即清理”操作，未按“设置只放配置”拆分 |
| 日期/负责人 | 2027-01-01 / 本轮执行（GOV-04） |
| 涉及端 | [x] Web [ ] Win [ ] 通知 [ ] API/CLI [ ] 仅文档/治理 |
| 预计发版口径 | Web-only 信息架构/组件重构；不改后端、API、权限、审计与存储 key；不修改 VERSION/CHANGELOG，合并后随主线下一版本生效，本 PR 不单独发版 |

## 1. 目标与非目标

- 要解决的问题：
  - 设置 → 系统里的 `CacheManager.vue` 同时承担“容量配置”（配置/偏好）与“统计 + 立即清理”（运行状态/受控操作）两种职责，违反入口地图第 3 条和第 10 行原则；
  - 缓存容量配置与缓存维护操作混在同一屏，设置页出现运行状态与破坏性按钮。
- 成功的可观察结果：
  - 设置 → 系统只显示缓存**容量上限单选（50 / 100 / 200 MB）**；读取走 `GET /api/cache/config`，选择后保存走 `PUT /api/cache/config`；不再显示使用量、状态统计、各表明细，也没有“立即清理/刷新统计”按钮；
  - 运行与维护 → 维护操作标签（`/monitor/tasks?tab=maintenance`）在 `MaintenanceOpsCard` 旁并列显示缓存维护区块：使用量/上限、valid/stale/refresh_pending 状态、各表明细、`立即清理`（`POST /api/cache/cleanup`）与`刷新统计`（`GET /api/cache/stats`）；保留“清理完成”成功提示（3 秒复位）与失败错误 toast；
  - 不新增路由/标签/页面；不改变 `/api/cache/cleanup` 的 admin + 审计约束；
  - 三语文案不丢、不硬编码中文；相关测试、入口地图、开放项台账同步。
- 明确不做：
  - 不改后端 API、权限、CSRF、审计、`CacheManager` 后端类或数据库/schema；
  - 不新增路由、导航标签、页面、卡片以外的入口；不把缓存统计或清理复制到设置页；
  - 不改 `settings.cache.*` 现有三语文案含义（`usage/status/valid/stale/refreshing/rows/stale_rows/max_size/cleanup_now/refresh_stats/cleaned/save_failed/cleanup_failed` 沿用原 key 与含义，部分 key 改由维护区块消费）；
  - 不改变 `auto_cleanup`/`cleanup_ratio` 的配置语义（设置页本来也未展示；本次仍只展示容量上限）；
  - 不改 Win 端（入口地图已登记“未见对应 Win 设置页入口”，GOV-05 另行开放）；
  - 不顺手清理 `TaskManager`/`MaintenanceOpsCard` 等其它维护入口。

## 2. 现有能力与入口盘点

| 能力 | Web 现有入口 | Win 现有入口 | 后端 API/CLI | 备注 |
|---|---|---|---|---|
| 缓存容量配置（50/100/200 MB） | 设置 → 系统 → “缓存管理”内的容量单选 | 未见对应 Win 设置页入口 | `GET /api/cache/config`、`PUT /api/cache/config`（admin） | 保留在设置；本次只渲染容量配置 |
| 缓存使用量/状态/各表明细 | 同上（与配置混在同一组件） | 未发现 | `GET /api/cache/stats`（admin） | 属运行状态，迁入运行与维护 → 维护操作 |
| 缓存立即清理 | 同上“立即清理”按钮 | 未发现 | `POST /api/cache/cleanup`（admin + `CACHE_CLEANUP` 审计） | 属受控操作，迁入运行与维护 → 维护操作；后端约束不变 |
| 受控维护操作 | `/monitor/tasks?tab=maintenance`（`MaintenanceOpsCard`） | 未发现 | `/api/maintenance/ops` | 与缓存维护并列，不合并实现 |
| 入口地图 | `docs/reference/ui-surface-map.md` 第 29 行“缓存管理/清理”与第 48 行说明 | — | — | 本次拆分该行并更新说明 |

- 现有代码：`web/src/components/CacheManager.vue`（同时含统计、明细、容量、清理、刷新）、`web/src/views/settings/SettingsTabSystem.vue`（设置 → 系统，仅渲染 `CacheManager`）、`web/src/views/MonitorTasksView.vue`（维护标签当前只渲染 `MaintenanceOpsCard`）。
- 相关测试：`web/src/components/CacheManager.test.ts`、`web/src/views/settings/SettingsTabSystem.test.ts`、`SettingsView.test.ts`、`SettingsTabsI18n.test.ts`、`web/src/components/MonitorTasksView.test.ts`、`web/src/components/__new16_17.test.ts`。
- 相关 i18n：`settings.system.cache_title`（设置区标题）、`settings.cache.*`（统计/容量/清理/错误提示），以及 `monitor_tasks.*`（页面与标签）。
- 审计/权限入口：`.github/scripts`/后端 `docker/api/cache.py` 的 `@require_role("admin")` 与 `write_audit("CACHE_CLEANUP", ...)` 不动；前端只调用既有端点。

## 3. 入口决策

- [x] **升级**现有入口/组件，使其承载新能力；不新开页面/标签/路由。
- 具体拆分：
  - `CacheManager.vue` 拆为两个组件，旧组件删除（无独立路由/书签，不需要兼容跳转）：
    - `CacheConfig.vue`：设置 → 系统（配置）；
    - `CacheMaintenance.vue`：运行与维护 → 维护操作（统计 + 立即清理）。
  - 设置 → 系统继续用既有折叠区 `settings.system.cache_title`（“缓存管理”）承载 `CacheConfig`；折叠状态 key `cacheManager` 保持，避免已有用户偏好失效。
  - 维护操作标签在 `MaintenanceOpsCard` 下方并列 `CacheMaintenance`；二者职责不同：前者是受控维护操作（干跑/计划令牌/apply），后者是缓存统计与缓存清理；不互相吞并。
- 唯一主入口：
  - 缓存**容量配置**唯一入口：设置 → 系统；
  - 缓存**运行状态与清理操作**唯一入口：`/monitor/tasks?tab=maintenance`。
- 旧入口处理：`CacheManager.vue` 无独立 URL，仅被 `SettingsTabSystem` 引用；拆分后全库无 `CacheManager.vue` 引用。没有旧路由需要保留；页面内旧的缓存统计/清理位置直接移除。
- 设置页只放配置：设置页不再有使用量、状态统计、各表明细、立即清理、刷新统计；只留容量上限单选。
- Win 与 Web：Win 未发现对应缓存设置/运维界面，沿用地图登记“未见对应”。本次只做 Web，不伪造对齐。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web 页面/组件 | 是 | 新增 `web/src/components/CacheConfig.vue`、`CacheMaintenance.vue`；删除 `CacheManager.vue`；改 `SettingsTabSystem.vue`、`MonitorTasksView.vue` | 最小拆分；样式走现有 `App*`/token |
| Win 页面/对话框 | 否 | 无 | 不触碰 |
| 通知/消息 | 否 | 无 | — |
| API/CLI | 否 | `GET/PUT /api/cache/config`、`GET /api/cache/stats`、`POST /api/cache/cleanup` 均复用，无新增/修改 | 后端、权限、审计零改动 |
| 数据/Schema/迁移 | 否 | 无 | 无迁移 |
| 权限/审计/任务历史 | 否（前端归属变化） | `/monitor/tasks` 仍 admin-only；`/api/cache/cleanup` 仍走 admin + `CACHE_CLEANUP` 审计 | 不绕过、不新增权限分支 |
| 文档/入口地图 | 是 | `docs/reference/ui-surface-map.md`（缓存行、说明）、`docs/plans/2027-01-01-cache-ownership.md`（本文件）、`docs/plans/2027-01-01-governance-open-items.md`（GOV-04 移入已清）、`docs/reference/ui-system.md`（CacheManager 名称）、`docs/architecture/modules/monitor.md`（维护标签含缓存维护） | 与代码/测试同批 |
| 基线 | 需核对 | `scripts/design_token_baseline.json`（旧 `CacheManager.vue` 2 条）、`scripts/intent_comment_baseline.json`（旧 `CacheManager.vue` 1 条） | 删除已不存在的旧文件条目；新增组件优先写 why 注释/用 token，不增加豁免 |

## 5. 文案与 i18n

- 现有 `settings.cache.*` 文案**全部复用、含义不变**：
  - 配置：`max_size`（缓存大小上限）、`save_failed`（保存缓存配置失败）；
  - 维护：`usage`、`status`、`valid`、`stale`、`refreshing`、`rows`、`stale_rows`、`cleanup_now`、`refresh_stats`、`cleaned`、`cleanup_failed`。
- 新增标题/说明（三语同提交）：
  - `monitor_tasks.cache.title`：缓存维护 / Cache Maintenance / 快取維護；
  - `monitor_tasks.cache.subtitle`：用于说明该区块为运行状态与管理员受控清理（三语）。
- 设置 → 系统沿用 `settings.system.cache_title`（“缓存管理”）；不改 `settings.cache.*` key 或文案。
- 单元/模板不写死中文或英文文案；数字单位 `MB` 是既有容量档位显示，沿用拆分前写法。`Table` 名称（`standard_info_cache` 等）是后端表标识，不是可见中文文案。
- 是否需要先写文案 key：是；先在三套 `web/src/locales/*.json` 登记/核对 key，再写模板。

## 6. 数据、API 与可观测性

- `CacheConfig.vue`：`onMounted` 调 `GET /cache/config`（`routeTag: '/settings'`）读取当前 `max_size_mb`；单选变更时 `PUT /cache/config` 仅提交 `{ max_size_mb: number }`，成功后重新读取配置；保存失败弹 `appToast.error({ key: 'settings.cache.save_failed', detail })`。加载失败沿用拆分前静默口径（保持默认值，不打断设置页），注释写明 why。
- `CacheMaintenance.vue`：`onMounted` 调 `GET /cache/stats`（`routeTag: '/monitor/tasks'`）；`立即清理` 调 `POST /cache/cleanup`，成功后显示 `cleaned` 3 秒并重新拉统计，失败弹 `settings.cache.cleanup_failed`；`刷新统计` 重新调 `GET /cache/stats`。统计加载失败沿用拆分前静默回退初始值，注释写明 why。
- 端点、参数、响应结构、权限、审计完全复用；不改后端。清理仍只经 `MaintenanceOpsCard` 之外的既有 `/api/cache/cleanup`，其 admin 与审计约束由后端负责；前端隐藏入口不作为安全边界。
- 回滚：单提交回退即可恢复 `CacheManager.vue`；无数据/迁移变化；拆分期间无持久化状态变化。

## 6.5 非功能、安全与无障碍

- 性能：无新增轮询；`CacheMaintenance` 仅在维护标签挂载时请求一次统计；`CacheConfig` 仅在设置系统标签挂载时请求一次配置。
- 安全/权限：页面和 API 仍 admin-only；清理按钮不新增绕过路径；错误提示不包含敏感内容（沿用 `detail` 文案）。
- 无障碍/语义：维护区使用既有 `AppCard`、`Tag`、`ProgressBar`、`AppButton`；按钮保持 `AppButton` 类型（清理 `danger`、刷新 `secondary`），设置容量单选沿用 `AppInput bare type=radio` 结构；不新增键盘/焦点交互。
- 设计令牌：使用现有 token/`App*`；不新增硬编码视觉字面量；删除旧 `CacheManager.vue` 的基线条目，不增加新豁免（若实现确有需要，按 G-055 规则人工评审后同步）。

## 7. 验收与验证

- 真实路径（需 admin）：
  - 设置 → 系统：只看到缓存容量上限单选，无使用量/状态/明细与立即清理/刷新统计；读取 `/api/cache/config` 显示当前值；选择 200 MB 后 `PUT /api/cache/config` 保存成功；模拟保存失败看到错误 toast；
  - `/monitor/tasks?tab=maintenance`：并列看到维护操作与缓存维护；使用量/上限、valid/stale/refresh_pending、三表行数与待刷新数来自 `/api/cache/stats`；`刷新统计` 重新读取；`立即清理` 调用 `/api/cache/cleanup` 后显示清理完成并刷新统计，失败显示错误 toast；
  - 切换 zh-CN / en / zh-TW，两个区块文案随语言切换；
  - 清理仍为 admin 且写审计（后端既有测试覆盖，不改）。
- 测试：
  - 删除/迁移 `CacheManager.test.ts` 为 `CacheConfig.test.ts` + `CacheMaintenance.test.ts`；
  - 更新 `SettingsTabSystem.test.ts`（真实 `CacheConfig` 下只有配置、无统计/清理）、`SettingsView.test.ts`（stub 与系统 Tab 契约）、`SettingsTabsI18n.test.ts`（`CacheConfig` 文案切换）、`MonitorTasksView.test.ts`（维护标签同时挂载 `MaintenanceOpsCard` 与 `CacheMaintenance`，真实组件统计/清理可见）、`components/__new16_17.test.ts`（新文件失败分支仍 toast）；
  - 三语 key 对齐/切换断言。
- 门禁：Web 四件套（type-check/lint/test/build）+ G-010/G-040/G-047/G-055/G-064/G-054（如涉及）+ 完整 `check_all.sh --fast --guards --ci`。
- 真实浏览器截图/e2e：仓库当前无缓存页 e2e；本次以真实页面手工核对 + 组件/视图测试为准，不伪造 e2e。

## 8. 事前门禁预检与发版

- 预计触发：G-010（新组件/视图行数）、G-040/G-047（三语与模板字面量）、G-055（设计令牌，需删旧基线）、G-064（新分支 why 注释，需删旧基线条目）、frontend type-check/lint/test/build、G-054（新组件未登记则按现状；旧 `CacheManager` 不在基线）、docs 相关门禁与测试基线。
- 无后端/schema/权限/API 变更；不改 `VERSION`；`refactor(web)` 提交不触发版本 bump；本 PR 不 push/merge/开 PR（由 root 统一处理）。
- 预计 1 个提交可完成，完整可合并；不单独发版。

## 9. 收口

- **实现与设计说明的差异**：
  - 无范围变化；按第 3 节拆分，未新增路由/标签/页面，未改后端/API/权限/审计。
  - `CacheConfig.vue` 读取 `GET /cache/config`（`routeTag: '/settings'`），保存成功后重新读取配置以与服务端一致；加载失败保持拆分前静默回退（默认 50 MB），保存失败保留 `settings.cache.save_failed` toast。
  - `CacheMaintenance.vue` 接受可选 `routeTag`（默认 `/monitor/tasks`），`MonitorTasksView` 传入 `ROUTE_TAG`；`GET /cache/stats`、`POST /cache/cleanup` 与拆分前一致；清理成功“清理完成”提示 3 秒复位、失败 toast 保留。
  - 新增 `monitor_tasks.cache.title` / `.subtitle` 三语 key；`settings.cache.*` 原 key/文案语义未改，设置区标题 `settings.system.cache_title` 保留（减少既有文案/偏好 churn；`system_sections.cacheManager` 偏好键也保留）。
  - 同步更新 `docs/reference/ui-system.md`（C4/radio 说明改名）与 `docs/architecture/modules/monitor.md`（维护标签含 `CacheMaintenance`、旧“设置→系统管理→维护操作”位置改为 `/monitor/tasks?tab=maintenance`）；`docs/reference/settings-ui-spec.md` 经检索无 CacheManager 引用，无需改。
  - 删除旧 `web/src/components/CacheManager.vue` 与 `CacheManager.test.ts`；删除 `scripts/design_token_baseline.json` 中旧 `CacheManager.vue` 2 条、`scripts/intent_comment_baseline.json` 中 1 条（G-055 counts C 567→565；未新增基线条目）。
  - 基线删除触发 G-031 `scripts/` → `docs/governance/gates.md` 联动：在 G-031 节补本次同步登记，并联动 `docs/governance/README.md`（门禁脚本与规则未改）。
- **验证结果（2027-01-01 本地执行）**：
  - 目标 vitest：7 文件 61 例全部通过（`CacheConfig` 6、`CacheMaintenance` 7、`SettingsTabSystem` 4、`SettingsTabsI18n` 11、`SettingsView` 10、`MonitorTasksView` 15、`__new16_17` 8）。
  - 全量前端：`npx vitest run` → **189 文件 / 1626 例全部通过**；`npx vitest run --coverage` 通过全局阈值；`python scripts/check_gui_coverage_ratchet.py` → PASS（4 个登记文件无回退；新增组件行覆盖 100%）。
  - `npx vue-tsc -p tsconfig.app.json --noEmit` → 通过；`npx eslint src` → 0 error（既有 warning 若干）；`npx vue-tsc -b && npx vite build` → 成功（`✓ built in 5.22s`）。
  - `python scripts/check_design_tokens.py` → PASS（仅剩既有 TaskManager STALE 10 条）；`python scripts/check_g_064_intent_comments.py --base-ref origin/main` → 0 违规；`python scripts/check_g_010_code_size.py` → PASS。
  - `bash scripts/check_all.sh --fast --guards --ci` → **exit 0**（G-040/G-047/G-055/G-064/G-027/docs 同步等通过；日志 `D:\PilotStd-tmp\cache-ownership-20270101-local-gate.txt`）。
- **未验证项**：本 worktree 未启动本地/验证后端，**真实浏览器打开 `/settings?tab=system` 与 `/monitor/tasks?tab=maintenance`、点击容量单选/清理/刷新统计、切换三语并刷新/深链**未在本轮执行（避免写生产/启动服务）。已由组件测试、`MonitorTasksView`/`SettingsView` 集成挂载测试和构建验证覆盖 UI 行为；真实后端页面需 root 在验证环境按第 7 节跑一次，或给出窗口后执行。
- **需要 root 处理**：本 branch 仅本地 commit，未 push/merge/PR、未改 VERSION；与第 4 轮 REL-01 的合并冲突由 root 处理（本 PR 只新增 GOV-04 已清行、移除 GOV-04 开放行，未改其它 GOV 行/表格结构）；如批次收口需要，root 再补 `27-implementation-log` / `testing-baseline` / 运行观察记录（GOV-01/02 PR 也未改 27/testing-baseline）。
