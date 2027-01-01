# 功能接入/改造设计说明：设置页 Schema 布局通用化

> 按 `docs/templates/feature-intake.md` 填写；这是 GOV-08 的事前承载物，不是事后说明。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | LLM 设置页的专用布局（分组/条件显示/折叠）没有升级到通用设置渲染器，形成“为单个 Tab 另起专用组件”的设计债 |
| 日期 | 2027-01-01 |
| 涉及端 | [x] Web [ ] Win [ ] 通知 [ ] API/CLI [ ] 仅文档/治理 |
| 预计发版口径 | Web 前端重构；不改变版本、不改后端；`refactor(web)`，不触发版本 bump |

## 1. 目标与非目标

- 目标：把“字段分组、条件显示、可折叠高级项”升级为 `SettingsTabSchema` 的通用声明式能力；让 LLM 设置重新走通用渲染器，删除专用 `SettingsTabLlm.vue`。
- 可观察结果：LLM 设置首屏、OpenAI 条件参数、高级设置折叠、三语切换、既有其它设置 Tab 全部保持行为；仓库不再需要为单个 Tab 复制布局实现。
- 明确不做：不改后端设置 Schema/API/配置键；不改变任何 LLM 配置语义/默认值/保存逻辑；不顺手改缓存管理归属；不新增页面/卡片/路由。

## 2. 现有能力与入口盘点

| 能力 | Web 现有入口 | Win 现有入口 | 后端 API/CLI | 备注 |
|---|---|---|---|---|
| 通用 Schema 设置渲染 | `SettingsTabSchema.vue`：flat `.form-grid` 字段列表 | 本地设置 UI 独立实现 | `GET /api/settings/schema`、`GET/PUT /api/settings` | 无分组/条件/折叠能力 |
| LLM 设置布局 | `SettingsTabLlm.vue` 专用组件（`/settings?tab=llm`） | Win 无该设置入口 | 同上 | 读写复用 `DynamicSettingField` + `settingsConfig`，仅布局专用 |
| 字段渲染/读写 | `DynamicSettingField.vue` | Win 本地渲染 | 同上 | label/help/placeholder/options 已走三语约定 |

- 入口地图：现有 LLM 页是 `SettingsTabSchema` 的专用替代，不是新能力；本轮不改入口地图，只把专用布局收回通用渲染器。
- 相关任务/历史：GOV-08（本轮补登开放项台账）；上一轮 LLM 设置简化（PR #284）。

## 3. 入口决策

- [x] **升级**现有 `SettingsTabSchema`，不新开页面/卡片/组件：
  - 增加声明式布局配置：字段组、条件可见性、可折叠高级组、说明/提示文案 key；
  - `SettingsView` 将 `llm` 映射回 `SettingsTabSchema`；
  - 删除 `SettingsTabLlm.vue` 及其专用测试文件（测试迁移到通用渲染器用例）。
- 唯一主入口仍是 `/settings?tab=llm`；不新增用户入口，不改变路由。
- 设置页只放配置的归属不变；LLM 设置仍属设置页（模型接口配置，不是运维操作）。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web 页面/组件 | 是 | `SettingsTabSchema.vue`（通用布局引擎）、`SettingsView.vue`（映射/tabKey）、`SettingsTabLlm.vue`（删除）、相关测试、样式 | 升级通用渲染器并迁移测试 |
| Win 页面/对话框 | 否 | 无 | 不假装 Win 有 LLM 设置界面；入口地图已有边界 |
| 通知/消息 | 否 | 无 | — |
| API/CLI | 否 | 不改 `/api/settings*` | 保持接口和保存语义 |
| 数据/Schema/迁移 | 否 | 不改 `settings_schema_llm.py` / `settings_schema.py` | 字段与三语 key 继续有效 |
| 权限/审计/任务历史 | 否 | 不改 settings API 写审计与权限 | 保持 |
| 文档/入口地图 | 是 | `ui-components.md`、`coding-standards.md` 里“专用布局”示例；`governance-open-items.md` 的 GOV-08 | 改成“声明式布局优先；只有无法声明时才允许专用组件”；GOV-08 关闭 |

## 5. 文案与 i18n

- 复用现有 `settings.llm.*` 与 `settings.schema.llm` 三语 key，不新增用户可见文案。
- 通用布局配置只存文案 key（`descriptionKey`/`labelKey`/`noteKey`/`advancedLabelKey`/`advancedHintKey`），不在组件中写死文案。
- 验收：中文/英文/繁体标签与帮助正常；切换语言立即生效；不出现后端中文元数据。

## 6. 数据、API 与可观测性

- 复用现有 API、注入的 `settingsConfig`/`settingsSchema` 和 `DynamicSettingField` 读写。
- 不改保存逻辑：`SettingsView.extractTabConfig` 仍返回 `llm` 全部键；布局的隐藏字段不丢值。
- 不涉及数据迁移、任务历史、权限/审计。
- 回滚：单提交回退前端改动即可恢复专用组件。

## 6.5 非功能、安全与无障碍

- 不改变 API/鉴权/密钥掩码/保存语义。
- 折叠按钮保留 `aria-expanded`、`aria-controls` 和可点击键盘按钮；隐藏高级项用 `v-if` 减少 Tab 停靠点（保持现行为）。
- 布局配置不引入运行时网络/数据请求；不改变首屏字段数量。

## 7. 验收与验证

- 行为：
  - Mock 模式只显示启用 + 运行方式；
  - OpenAI 兼容模式才显示服务地址/模型/API Key；
  - 高级设置点击后才出现；
  - 切换语言后标签/帮助/按钮实时切换；
  - 未加入布局配置的新字段仍作为兜底字段渲染（避免字段突然消失）。
- 回归：其它 Schema Tab（storage/query/scan/ocr）仍然平铺；`settings` 保存语义与现有测试通过。
- 真实路径：`/settings?tab=llm` 的前端组件路径用真实 `DynamicSettingField` + PrimeVue 挂载测试；后续 E2E/PR CI 再验证。
- 测试：迁移/补充 `SettingsTabSchema` 的布局测试、LLM 行为测试、i18n 切换测试、注入响应式测试。

## 8. 事前门禁预检与发版

- 预计触发：G-055（样式令牌）、G-040/G-047（i18n 硬编码）、G-064（分支意图注释）、G-010（行数控制）、frontend tests/typecheck/lint/build。
- 不发布：`refactor(web)` 不改 VERSION；PR 合并后 main CI 不应产生新 tag/Release。

## 9. 收口（2027-01-01）

- 实现与决定的差异：**无范围外变化**。按第 3 节决定升级 `SettingsTabSchema`、删除 `SettingsTabLlm.vue`、将 `llm` 映射回通用渲染器；未改后端 Schema/API/配置键/保存逻辑，未改路由，未改入口地图（无新入口）。
- 实现结果：
  - 新增 `web/src/config/settingsTabLayouts.ts`：声明 `fields` / `text` / `advanced` block、`visibleWhen`（`equals` / `notEquals`）、文案 key；布局只存 key，不写死文案。
  - `SettingsTabSchema.vue`：按布局渲染字段组、条件块、可折叠高级项；未登记布局的 Tab 保持平铺；布局漏写的字段自动追加为普通字段兜底；条件判断优先读配置值，缺值回退 schema 默认值。
  - `SettingsView.vue`：`llm` 映射回 `SettingsTabSchema`，并把 `llm` 加入 `tabKey` 传递列表。
  - 删除 `SettingsTabLlm.vue`（115 行）与其专用测试；新增 `SettingsTabSchema.llm.test.ts`（7 用例）覆盖 Mock 首屏、OpenAI 条件显示、高级折叠、provider 默认值、三语切换；`SettingsTabSchema.test.ts` 增加“无布局平铺”“漏写字段兜底”用例（8 用例）。
- 事后验证：
  - 目标 vitest：`SettingsTabSchema.llm.test.ts`、`SettingsTabSchema.test.ts`、`SettingsView.test.ts`、`SettingsView.locale.test.ts`、`SettingsTabsI18n.test.ts` → 5 文件 37 用例全部通过，其中新增/迁移后的 LLM 行为 7 用例通过。
  - 四件套（type-check / lint / test / build）与完整门禁见 PR 与本地门禁日志。
- 规则/承载物更新：`coding-standards.md` 第 6 条改为“声明式布局优先，专用组件是最后手段”；`ui-components.md`、`settings-ui-spec.md` 同步为 `settingsTabLayouts.ts` 声明式布局；开放项台账补登并关闭 **GOV-08**。
- 运行观察：本轮是本轮“运行循环”要求的第一个**全新功能试点**——事前填写了本 intake、检查了入口地图（结论为无新入口，不改地图）、事中遵守声明式布局与 i18n key-first、事后跑目标测试与门禁；是否真的减少返工、事前承载物是否有效，见下一份运行观察记录，不以“填了模板”直接写“有效”。
- 仍开放：GOV-01/02/03/04/05/06/07 按台账顺序继续；不因本轮关闭 GOV-08 而忽略。
