# 2026-12-30 Web 界面语言即时切换 + `<html lang>` 同步（live 修复验证）

- 归属：Web / 设置页（`SettingsView.vue`、`SettingsTabAppearanceMixed.vue`、`stores/app.ts`、`i18n.ts`）
- 分支 / HEAD：`feat/archive-pdf-model` / `00beaa0c108c3cc4a88effddad59833085dae353`
- 工作树：Web 修复已提交 **`9a0cf9bc`**（2026-12-30，`fix(web): apply interface language immediately and sync html lang`）；本证据目录/文档提交见 git log；agent 实施期间未 commit/push；未改其他证据目录/清单/总报告
- 结论：**已修复并通过真实浏览器验证**。管理员与普通用户分支在 `设置 → 界面` 选择 English / 繁體中文 / 简体中文 均**无需刷新**即时切换全页语言，`<html lang>`、localStorage、后端偏好一致；刷新后保持。真实浏览器检查 **133/133 通过**。

## 1. 根因（2026-12-29 web-e2e 发现）

1. `SettingsView.vue` 的 `tabProps` 只给 `SettingsTabAppearanceMixed` 传 `selectedLocale` / `localeOptions` / `onUploadBg`，**未监听**子组件 emit 的 `update:selectedLocale` / `localeChange`；管理员下拉只改子组件自身显示，`store.locale`、i18n、localStorage 均不变。
2. `stores/app.ts` 的 `watch(locale)` 只写 `prefsLocale`，没有把新语言写入 `i18n.global.locale`；i18n 仅在启动时读 `savedLocale`，因此不刷新不生效，`<html lang>` 也没有任何更新入口。
3. `SettingsView.vue` 的 `TAB_LABEL_MAP` / `tabs` 是 setup 时一次性求值的静态对象，语言切换后 Tab 标签不会刷新。
4. `web/index.html` 的 `<html lang="zh-CN">` 为静态值，启动时已有 en / zh-TW 也不会对齐。

## 2. 改动摘要（最小 diff）

| 文件 | 改动 |
|---|---|
| `web/src/i18n.ts` | 新增 `SUPPORTED_LOCALES` / `AppLocale` / `normalizeLocale()`；`savedLocale` 经归一（仅 `zh-CN` / `zh-TW` / `en`，非法回退 `zh-CN`）。 |
| `web/src/stores/app.ts` | `locale` 类型保持 `string`，初值归一；`watch(locale, …, { immediate: true })` 统一同步 `i18n.global.locale.value`、`document.documentElement.lang`、`prefsLocale`（沿用现有 localStorage + 500ms 防抖后端保存链路）；非法值归一为 `zh-CN` 并回写，`document` 访问有存在性保护。启动时立即对齐（含本地已有 en / zh-TW）。 |
| `web/src/views/SettingsView.vue` | `selectedLocale` 改为读写 `store.locale` 的 computed；`tabProps` 绑定 `onUpdate:selectedLocale` 与 `onLocaleChange` 写回 store；`TAB_LABEL_MAP` / `tabs` 改为 computed，`allowedTabs` 取 `.value`，Tab 标签随语言即时刷新。 |
| `web/src/i18n.test.ts` | +2 例：非法本地语言回退 `zh-CN`；`normalizeLocale` 白名单。 |
| `web/src/stores/app.locale.test.ts`（新） | 8 例：启动 zh-CN / en / zh-TW 对齐；非法值回退并持久化；运行时三语切换；登录后后端 `ui.language` 覆盖；登录后 500ms 防抖写回后端。 |
| `web/src/views/SettingsView.locale.test.ts`（新） | 2 例：真实全局 i18n 单例 + 真实 `SettingsTabAppearanceMixed` 挂载，管理员子组件 emit 后全页即时切换 + 非管理员分支 `v-model` 即时切换。 |

未改后端、未改生产数据/配置、未改 Windows 端；未 `ruff format`。`web/src/stores/app.native-test.ts`、`web/src/api/http.ts` 与 `HEAD` 无差异（`git diff --quiet` 退出 0）。差异清单见 [source-changes.txt](source-changes.txt)。

不变量：`store.locale` 仍是语言唯一入口，类型/默认值兼容；localStorage 先行、后端偏好仅在登录后加载（既有语义不变）；普通用户分支仍直接 `v-model="store.locale"`，因 store→i18n 同步而自然生效。

## 3. 测试与门禁

| 项目 | 结果 | 日志 |
|---|---|---|
| `npm run type-check` | 通过，exit 0 | `type-check.log`（未入仓） |
| `npm run lint` | exit 0；**0 errors / 397 warnings**；新测试文件未产生 warning，修改文件中的 warning 均为既有（如 `stores/app.ts` 原 `e` 未用、`SettingsView.vue` 的既有 `any`） | `lint.log`（未入仓） |
| `npx vitest run` | **186 文件 / 1592 用例全部通过**（206.61s） | `vitest.log`（未入仓） |
| `CI=1 VITE_SUPERUSER_USERNAME=superadmin npm run build` | 通过，exit 0；`dist` 产出（7.58s）。仅有既有 `lightningcss` 提示：`AppCard` 的 `:deep` 伪类写法（非本次改动，非错误） | `build.log`（未入仓） |
| 既有相关用例 | `SettingsView.test.ts` 9/9、`SettingsTabsI18n.test.ts` 11/11、`app.test.ts` 7/7、`i18n.test.ts` 11/11、`SettingsTabAppearanceMixed.test.ts` 8/8、`useUserPreferences.test.ts` 8/8；均包含在全量日志中 | `vitest.log`（未入仓） |
| 附加：G-010 代码规模 | `python scripts/check_g_010_code_size.py` → `PASS: All files within size limits`（7 条既有 stale 基线提示，与本次无关） | `g010.log`（未入仓） |
| `npm run test:native`（旧独立脚本，非四件套） | **既有失败，exit 1**：在 `web/src/api/http.ts:10` 读取 `import.meta.env` 时抛 `TypeError: Cannot read properties of undefined (reading 'BASE_URL')`；且脚本仍引用已不存在的 `setTheme` / `toggleTheme`。该脚本不在 `vitest include` 中，`app.native-test.ts` 与 `http.ts` 本次均未改。 | `app.native-test.log`（未入仓） |

新增 12 个用例（8 + 2 + 2）。全量 Vitest 已包含三个新测试文件。

## 4. 真实浏览器验证（uvicorn + 当前 `web/dist` + Playwright Chromium）

环境：
- 后端：当前 HEAD 代码（`docker/`、`pilotstd/`、`config/`、`main.py` 等复制到临时 app 目录），临时数据/配置副本来自 `C:\Temp\pilotstd-web-closure-20261229\varB\app`，`STANDARD_ROOT` 指向 varB 的临时库；**未触碰 `D:\PilotStd-wt\archive-pdf-model\data` 或生产**。
- 实例：`127.0.0.1:18930`，健康检查 `status=ok`、`schema_version=101`（[instance-health.json](instance-health.json)）。
- 浏览器：Chromium `151.0.7922.34`，headless，1440×1000；Playwright 实时操作真实 `/login` 表单与真实 PrimeVue 下拉。
- 凭据：临时 superadmin 口令与 JWT 密钥只从仓库外临时密钥文件读取，不写入结果/日志/截图；普通用户为临时创建的一次性账号，名称与口令均不归档，测试后经 admin API 删除（HTTP 200）。
- 网络隔离：仅允许 `127.0.0.1:18930`；外部请求 13 次全部拦截（`fonts.googleapis.com`）。`page_errors=0`；console 的 10 条 401 为登录页未认证探测（probe 确认为 `/api/notification/logs`、`/api/user/preferences`），13 条 `ERR_FAILED` 为被拦截的外部字体；登录后设置页无 ≥400 响应。

结果文件：[live-results.json](live-results.json)（**133 项 checks 全部通过**，含逐场景 state/backend/请求记录）。运行脚本：[web_locale_live.py.txt](scripts/web_locale_live.py.txt)、[start_instance.ps1.txt](scripts/start_instance.ps1.txt)、[stop_instance.ps1.txt](scripts/stop_instance.ps1.txt)。

关键场景与检查（摘要）：

| 场景 | 实测（真实页面） |
|---|---|
| 初始 zh-CN | 全新 context：`/login` 即 `<html lang="zh-CN">`、`pilotstd_locale='zh-CN'`、文案「标准管理控制台」；进入设置后 h1「设置」、13 个 Tab 中文、内容「界面设置」。 |
| 管理员选择 English（不刷新） | h1 `Settings`；侧栏 `Settings`；13 个 Tab 全部英文（Storage / Query / Scan / Scheduled Tasks / Interface / OCR / LLM / Sites / Users / API Tokens / Notifications / Validity / System）；卡片 `Interface Settings`、`Theme`、`Interface Language`；`<html lang="en">` 且 `document.documentElement.lang==='en'`；`pilotstd_locale='en'`；发出 `PUT /api/user/preferences`（`ui.language='en'`）；后端 GET 在 **736ms** 匹配；`window.__localeMarker` 存活且主 frame 导航 0 次 → 无刷新。 |
| English 刷新 | 刷新后仍 `Settings` / 英文 Tab / `Interface Settings`，启动 `<html lang="en">`、`pilotstd_locale='en'`。 |
| 管理员选择 繁體中文（不刷新） | h1 `設定`；侧栏 `設定`；13 Tab 全部繁体（儲存 / 查詢 / 掃描 / 定時任務 / 介面 / LLM 介面 / 站點 / 用戶 / API 令牌 / 通知 / 時效性 / 系統）；`<html lang="zh-TW">`、`pilotstd_locale='zh-TW'`、后端 `ui.language='zh-TW'`；无刷新；刷新后保持。 |
| 管理员选择 简体中文（不刷新） | h1 `设置`；Tab 全部简体；`<html lang="zh-CN">`、`pilotstd_locale='zh-CN'`、后端 `ui.language='zh-CN'`；无刷新；刷新后保持。 |
| 本地优先 + 后端覆盖（既有语义） | 独立 context 预置 `localStorage.pilotstd_locale='zh-TW'` 而后端为 `en`：`/login` 启动即繁体（`<html lang="zh-TW">`、提示「標準管理控制台」、saved=`zh-TW`）；真实登录后后端 `en` 覆盖：`<html lang="en">`、侧栏 `Settings`；`/auth/me` 的既有 `migrateLegacyPreferences` 把 `pilotstd_locale` 迁到 `user_1_locale='en'`（检查同时接受两处，见限制说明）。 |
| 普通用户分支（不刷新） | 临时用户登录 → `/settings?tab=ui` 显示用户设置（两个下拉）。依次选择 English / 繁體中文 / 简体中文：h1、说明、`Theme`/`Interface Language` 等标签、侧栏、`<html lang>`、`pilotstd_locale`、后端 `ui.language` 全部同步；每次无刷新；三次刷新后均保持。 |
| 截图 | 共 16 张（管理员 7、本地优先 2、普通用户 7，含首次登录页）；`.user-tag` 已 Playwright mask；无凭据、无真实账号、无口令输入画面。见 `screenshots/`。 |

代表截图：[English 即时切换](screenshots/02-admin-settings-en-live.png)、[繁體中文即时切换](screenshots/06-admin-settings-zh-TW-live.png)、[普通用户 English 即时切换](screenshots/11-nonadmin-settings-en-live.png)、[localStorage=zh-TW 的登录页启动](screenshots/04-local-first-login-zh-TW.png)。

清理：本次 uvicorn 主/子进程已停止，`18930` 端口已释放（`PORT 18930 RELEASED`）；未发现本次 Playwright Chromium 残留进程。临时根 `C:\Temp\pilotstd-web-locale-20261230` 保留供复核（仓库外、可丢弃），其中临时 DB 的 superadmin 偏好与已删除的临时用户变更仅存在于该副本。

## 5. 限制 / 未验证 / 观察

- **环境范围**：仅本地临时副本 + headless Chromium；未验证 Firefox/WebKit、Windows WebView、真实生产实例；无生产/Windows/后端改动。
- **判定口径**：验收中的“标题”按设置页 `h1` 验证（`设置 / Settings / 設定`）；浏览器标签页 `document.title` 仍是既有静态中文 `PilotStd — 标准管理控制台`，不在本次根因/改动范围内，未验证其本地化。这是既有 UX 观察，不是本次回归。
- **localStorage 优先 / 后端兜底**：启动同步读 localStorage（已由 en / zh-TW 刷新与 local-first context 验证）；登录后既有 `loadFromBackend` 会用后端 `ui.language` 覆盖本地（已由 local-first context 验证，行为未改）。不要把“后端兜底”理解为“本地永远压过后端”。
- **迁移细节**：登录时 `migrateLegacyPreferences` 会把 `pilotstd_locale` 迁到 `user_<id>_locale`，因此“刚登录且尚未再次选择语言”时普通键可能暂时不存在；本证据在 local-first 场景同时检查了 `user_1_locale='en'`。管理员/普通用户在登录后主动选择语言时，`pilotstd_locale` 立即写入并在刷新后保留（已逐场景断言）。
- **旧测试脚本**：`app.native-test.ts` 的失败是既有环境/陈旧 API 问题，与本次改动无关；四件套与全量 Vitest 均通过。
- **未验证项**：多标签页同时打开时跨标签即时同步（无 storage 事件监听，既有设计）；无网络/后端故障下切换（本次后端全程可用；后端不可用时仅本地仍会即时切换，但未单独做浏览器断网验证）。

## 6. 参考与提交绑定

- 已检索：`docs/architecture/modules/ui.md`（界面语言相关条目）、`docs/onboarding/27-implementation-log.md`（历史设置页语言缺陷记录）；未修改这些文档。
- 提交绑定：`feat/archive-pdf-model` @ `00beaa0c108c3cc4a88effddad59833085dae353`（实施基线）；代码修复提交 **`9a0cf9bc`**（2026-12-30）；文档/证据提交见 git log。改动文件见 [source-changes.txt](source-changes.txt) 与第 2 节。若后续提交，建议 `fix(web): apply settings language switch immediately and sync html lang`。
- 证据未包含任何真实账号、口令、JWT/CSRF 值；已用临时密钥字面量扫描文本证据（无命中）。

> 注：四件套 `.log` 为临时运行日志（`.gitignore` 的 `*.log` 规则未入仓）；结果摘要与 `live-results.json` 已入仓。
