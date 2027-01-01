# 功能接入/改造设计说明：本地任务历史时间与运行维护标签 query

> 按 `docs/templates/feature-intake.md` 填写；覆盖 GOV-01、GOV-02 两项开放问题。

## 基本信息

| 项 | 内容 |
|---|---|
| 任务/问题 | GOV-01：TaskView 本地历史 `time` 存格式化字符串，切换语言旧记录不重绘；GOV-02：MonitorTasksView 标签用 `history.replaceState` 写 URL，不响应后续 router query |
| 日期/负责人 | 2027-01-01 / 本轮执行 |
| 涉及端 | [x] Web [ ] Win [ ] 通知 [ ] API/CLI [ ] 仅文档/治理 |
| 预计发版口径 | Web 行为修正；不改后端/API/存储 key；`refactor(web)`，不触发版本 bump |

## 1. 目标与非目标

- 目标：
  - GOV-01：新历史记录存 ISO 时间点；列表和详情按当前 `vue-i18n locale` 显示，切换语言后同一实例立即重绘；旧格式记录原样显示，不误解析、不迁移。
  - GOV-02：`/monitor/tasks` 的当前标签由 router query 派生；按钮点击写 query；后续 query 变化（含侧栏 path-only 链接）即时同步。
- 可观察结果：
  - 同一语言切换后 ISO 历史时间变为新语言格式；旧记录保持原样；
  - 点击标签后 URL `?tab=` 更新；外部 query 变化时面板与 `aria-selected` 同步；
  - 刷新/深链 `/monitor/tasks?tab=schedule` 与旧 `/scheduler` 跳转保持可用。
- 明确不做：
  - 不迁移、不重写旧 `pilotstd_tasks` 数据；不解决 `steps[].summary` 的创建时语言快照（属另一决策）；
  - 不改 `SettingsView` 的同类 query 模式（不在本轮范围）；
  - 不新增页面/标签/路由，不改 `/scheduler` 重定向配置，不改 API/后端/存储结构。

## 2. 现有能力与入口盘点

| 能力 | Web 现有入口 | Win 现有入口 | 后端 API/CLI | 备注 |
|---|---|---|---|---|
| 本地任务历史 | `/task` 的 `TaskHistoryList` 与详情标题 | 本地任务中心有独立实现 | 无（localStorage `pilotstd_tasks`） | GOV-01；列表组件实际在 `web/src/views/TaskView/TaskHistoryList.vue` |
| 运行与维护标签 | `/monitor/tasks?tab=schedule\|health\|queue\|maintenance`；旧 `/scheduler` 重定向 | 无对应界面（GOV-05） | 调度/任务/维护只读与复用接口 | GOV-02；侧栏“运行与维护”链接为 path-only `/monitor/tasks` |
| 入口地图 | `docs/reference/ui-surface-map.md` 已登记 `/monitor/tasks?tab=` 与 `/scheduler` 语义 | — | — | 本轮无新入口，不改地图 |

## 3. 入口决策

- [x] **复用**现有入口/组件，不改结构：仍是 `/task` 与 `/monitor/tasks`，只修正状态/显示。
- 唯一主入口不变；旧 `/scheduler` 兼容跳转保留。
- 设置页不涉及；运行状态/操作仍归“运行与维护”。
- Win 端无对应界面已登记 GOV-05；本轮不假装两端对齐。

## 4. 影响面

| 面 | 是否影响 | 具体文件/路由/页面/接口 | 处理 |
|---|---|---|---|
| Web 页面/组件 | 是 | `TaskView.vue`、`TaskHistoryList.vue`、`TaskView/historyTime.ts`（新增）、`MonitorTasksView.vue` | 最小改动，复用现有组件 |
| Win 页面/对话框 | 否 | 无 | 不触碰 |
| 通知/消息 | 否 | 无 | — |
| API/CLI | 否 | 无 | 不改接口 |
| 数据/Schema/迁移 | 否 | localStorage `pilotstd_tasks` 同一 key/数组；仅新记录 `time` 值改 ISO | 不迁移旧值；旧值原样显示 |
| 权限/审计/任务历史 | 否 | 页面仍 admin-only；路由守卫不变 | 不绕过权限 |
| 文档/入口地图 | 是 | 开放项台账 GOV-01/02；编码规范日期规则已存在；本轮运行观察记录 | 关闭/更新状态，保留边界 |

## 5. 文案与 i18n

- 不新增用户可见文案；复用现有 `task.*`、`monitor_tasks.*` 三语 key。
- 日期格式不写入语言包，Web 端继续使用 `Date#toLocaleString(locale)`（与现有 Web 日期规则一致）。
- 是否需要先写文案 key：否（无新可见文案）。

## 6. 数据、API 与可观测性

- 不新增 API/字段；不写后端。
- GOV-01 新记录写入 `new Date().toISOString()`；显示期 `formatHistoryTime(value, locale)`。
- GOV-02 标签状态直接来自 `route.query.tab`；`selectTab` 用 `router.replace`（保留其它 query/hash，不污染历史）。旧书签/刷新仍可用。
- 回滚：单提交回退即可；新 ISO 记录在旧代码下会原样显示（不崩溃、不丢数据），旧记录仍为旧格式。

## 6.5 非功能、安全与无障碍

- 无新增网络请求/依赖；路由守卫继续生效。
- 标签仍保留 `role="tab"`、`aria-selected`、`data-testid`；`router.replace` 不新增历史条目。
- 旧数据坏值/非法值显示原文或空串，不 Render 错误；无 `Invalid Date`。

## 7. 验收与验证

- 真实路径：
  - `/task` 运行后 `localStorage.pilotstd_tasks[0].time` 为 ISO；切换语言后 ISO 行与详情标题重绘；旧 fixture 仍原样显示。
  - `/monitor/tasks` 初始读取、点击标签写 URL、外部 router query 变化、深链、旧 `/scheduler` 重定向。
- 测试：
  - 新增 `historyTime.test.ts`；扩展 `TaskHistoryList.test.ts`、`TaskView.test.ts`；
  - 迁移 `MonitorTasksView.test.ts` 到 memory router 并补响应式 query/URL 用例。
- 门禁：Web 四件套 + G-010/G-040/G-047/G-055/G-064/G-054（如涉及覆盖率基线）；完整本地门禁。

## 8. 事前门禁预检与发版

- 预计触发：G-010（行数）、G-040/G-047（i18n）、G-055（样式 token，无新视觉字面量）、G-064（分支意图注释）、frontend type-check/lint/test/build、G-054（TaskHistoryList 覆盖率基线）。
- 不改 VERSION；预期合并后不产生新 tag/Release。

## 9. 收口

- **实现与设计说明的差异**：无范围变化。按第 3 节复用现有入口/组件；未新增文案/API/路由；未迁移旧数据。
- **实现结果**：
  - GOV-01：`historyTime.ts` 严格识别带时区 ISO；新记录写 `new Date().toISOString()`；列表与详情标题按当前 locale 显示；旧格式/非法值原样保留。
  - GOV-02：`activeTab` 改为 `route.query.tab` 派生 computed；点击用 `router.replace` 并保留其它 query/hash；非法值回退健康；测试迁移到 memory router。
- **验证**：目标 vitest 5 文件 53 用例全部通过（`historyTime` 8、`TaskHistoryList` 7、`TaskView` 13、`MonitorTasksView` 14、`router` 11）；`vue-tsc`、ESLint 0 error、`vite build` 通过；完整本地门禁 `check_all.sh --fast --guards --ci` → **exit 0**（G-064 0 违规；日志 `D:\PilotStd-archive\web-task-history-monitor-query-20270101-local-gate.txt`）。
- **承载物更新**：新增第二轮运行观察 `docs/plans/2027-01-01-governance-review-02.md`；根据观察把“删除已跟踪文件后先 `git add -A` 再跑门禁”前移到 `task-lifecycle.md` 环境前置（治理 README 已同步）；开放项台账关闭 GOV-01/02。
- **尚未完成/边界**：旧历史记录无法解析，保持原格式；`steps[].summary` 仍是创建时语言快照；`SettingsView` 的同类 query 模式未在本轮改动；Win/通知无样本。
