# 前端 UI 组件规范

## 技术栈

- Vue 3 + Composition API
- TypeScript 严格模式
- PrimeVue 组件库

## Token 语义基线（背景选择）

> 来源：日志栏主题化修复（2026-08）暴露的 `--p-surface-0` 语义陷阱。

| Token | 语义 | 适用场景 |
|---|---|---|
| `--bg` | 页面画布色（canvas） | **与页面背景无缝融合**的组件（内容流内嵌面板，如日志栏） |
| `--p-surface-0`（= 项目 `--surface`） | 卡片/面板表面色（surface） | **需要视觉抬升**的卡片/弹窗/浮层 |

规则：
- 凡与页面背景无缝融合的组件，一律用 `--bg`（深色下 surface 色比画布色浅一档，误用会造成"浮起"层级倒挂）
- 需要视觉抬升的卡片/弹窗，才用 `--p-surface-*`
- 禁止在背景上使用硬编码 hex 值（如 `#1a1a2e`），一律走 Token

## 组件复用原则

1. 新建组件前，必须搜索 `src/components/` 确认是否已有可复用组件
2. 禁止在多个页面中复制粘贴相同的 UI 逻辑
3. 通用组件放 `src/components/common/`，业务组件放对应模块目录

### 入口复用先于新组件

- 新增页面/卡片/对话框前，先读 `docs/governance/task-lifecycle.md`，填写 `docs/templates/feature-intake.md`，并查 `docs/reference/ui-surface-map.md`；确认没有现有主入口可复用/升级/合并。
- 设置页只放配置与偏好；运行状态、任务队列、执行历史、受控维护操作应归入运行与维护主入口，不因“在页面上能看到”就复制到设置。
- 合并不是删除兼容性：旧路由/书签至少保留跳转与说明，删除/迁移方式写进入口地图。

## 状态展示规范

- 同一数据源的状态标签，全局只允许一个展示入口
- 附件区域：无附件时必须使用 `v-if` 彻底隐藏操作按钮，禁止使用 `disabled`
- 空状态：仅展示提示文本，禁止渲染无效的操作元素

### 下载状态（`favorite_downloads.status`）

- 映射（文案键 + 颜色分级 + 未知值兜底）只有一处事实源：`web/src/utils/downloadStatus.ts`；页面禁止内联 `status === 'done' ? ...` 之类的判断
- 渲染只有一处入口：`FavoriteStatusTag.vue`（收藏页状态列与公告详情页收藏列共用）
- 数据库枚举 6 值：`pending` / `downloading` / `archiving` / `done` / `failed` / `abandoned`；表定义无 CHECK，未知值必须回退显示原文而非空白
- 第 7 个展示项 `download_status === null`（收藏已存在但队列行缺失，历史遗留）显示"**未加入队列**"（`download.status.notQueued`），属前端兜底而非数据库枚举。措辞刻意区别于"已入队"：这类行不会自动流转，说"待下载"会误导（第三轮 #18 B）

## 导航与布局

- 返回按钮使用次级文本色（令牌 `--text-secondary`，勿写字面量），hover 时高亮
- 页面元素左边缘与导航对齐，保持统一页边距
- 卡片之间保持 `mb-4` 以上的呼吸间距

## API 类型约束

- 前端 API 类型定义必须与后端 Schema 保持一致
- 新增接口时，必须同步更新 `src/types/api.ts`

## Schema 设置页的声明式布局、渐进披露与 i18n

- 设置页由 Schema 驱动的 Tab 默认走 `SettingsTabSchema` + `DynamicSettingField`：字段值、默认值和写回语义只有一处，布局组件不得复制一套输入控件语义。
- 字段多或分成“基础/高级”时，优先在 `web/src/config/settingsTabLayouts.ts` 用**声明式布局**（`SettingsTabLayout` 的 `fields` / `text` / `advanced` block、`visibleWhen` 条件、`advancedOpen` 折叠）表达，由 `SettingsTabSchema` 渲染；LLM 设置已从专用组件迁回该通用渲染器。未登记布局的 Tab 保持平铺；布局漏写的字段会自动追加为普通字段，避免后端新增字段消失。
- 渐进披露只影响视图：先展示启用与运行方式，连接参数仅在需要时显示，高级数值项默认收起且用 `v-if` 不渲染；隐藏/收起不改写或清空 `settingsConfig` 里的已有值。条件判断优先读配置值，缺值时回退 schema 默认值。
- 设置字段的可见文案一律走 i18n：标签 `settings.<key>`、帮助 `settings.<key>_help`、占位 `settings.<key>_placeholder`、选项 `settings.<key>_options.<value>`（空值用 `default`）。不要直接展示后端的中文 `help_text`/`placeholder`/`options.label`；它们只是结构元数据和兜底。
- 新增 Schema 字段时，三语 key（`zh-CN` / `zh-TW` / `en`）与字段定义同提交；新增布局或字段至少补一条语言切换下可见文案真的变化的组件测试。
- 切换 `provider` 这类条件显示只改变布局，必须先保持原有字段值；保存仍由父级 `extractTabConfig` 统一提交该 Tab 的全部键，不能因为某个字段暂时隐藏而丢值。

## 通知配置的类别层级（2026-10-18）

- 一级分类：`NOTIFY_EVENTS`（10 类 `notify_event`），标签 key 为 `notification.config.class.<cls>`；
- 二级分类：高级层按 `event_class_map` 把 41+ 业务事件归到所属类别下，禁止再平铺成一个长列表；
- 计数（类别数/事件数）由数据长度插值，不在文案里写死“10 类/41 项”；
- 所有类别/事件名必须走 i18n，缺键时才回退原始 ID，不得默认显示英文 ID。

- 通知策略默认值：类别层与旧事件层都为空时显示“全选”，保存后写入类别层；旧事件列表加载时默认补入 `task_progress`。

- 公告页：日期是“抓取起始日期”，只用于 **立即抓取**；列表不再按日期过滤，由独立的 **刷新列表** 按钮重新拉取当前来源 Tab 的全部结果。

- 公告页“刷新列表”现在会先触发一次源站同步（等同立即抓取），再重载列表；零记录公告头也会显示。

> 2026-10-23：Windows 设置 → OCR 增加“识别方式”（云端优先/本地优先）与“下载本地 OCR 模型”；模型从 RapidOCR 官方 wheel 下载并校验 SHA256，安装到 `<PilotStd 根目录>/models/ocr/rapidocr/1.2.3`。Windows 与 Web/Docker 使用同一套 ONNX 模型。
>
> **2026-12-23 修正**：仅“下载本地 OCR 模型”不够——模型是纯数据 wheel，不提供 Python 运行库。v0.281.0 Win exe 未打包 `rapidocr_onnxruntime` / `pypdfium2` / `onnxruntime`，下载模型后本地 OCR 仍静默降级为不可用；已在 `desktop/requirements-win.txt` + `desktop/PilotStd.spec` 修复，并在 `tests/test_win_ocr_packaging.py` 加回归。设置页“已安装”仅代表模型文件存在；运行时是否可用取决于 exe 是否带运行库（新 exe 真实扫描 PDF 测试见证据）。

> **2026-11-05 路由权限与错误提示契约**：管理页（`/task`、`/scheduler`、`/quality`、`/backup`、
> `/resources`、`/query-history`、`/download-queue`、`/download/import`）在 `router.ts` 标注
> `meta.permission: 'admin'`，`beforeEach` 用 `hasRouteAccess()` 判定，普通用户重定向 `/403`；
> `/settings` 仍对普通用户开放，但只渲染主题/语言，不请求 admin-only 的 `/api/settings`。
> 后端 403 统一返回 `{code, message_key, detail}`；`http.ts` 拦截器优先用 `message_key` 走 i18n，
> 其次 `detail`/`error`，并把结果写入 `err.userMessage`（`getApiErrorMessage()` 取用），避免白屏。
