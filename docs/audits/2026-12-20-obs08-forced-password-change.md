# OBS-08 强制改密安全包实施与证据（2026-12-20）

> 范围：Web 强制改密（后端权威拦截 + 前端双保险）。基线 `origin/main 73057766`，分支
> `feat/obs08-forced-password-change-20261220`，独立 worktree `C:\Temp\wt-obs08-20261220`；
> 不改 `users` 表结构、不改密码策略、不改旧密码校验、不改 API Key 语义。
> 依据：用户已审 OBS-08 方案（WG 批1只读分析稿 §5，该分析稿随 Win worktree 分支提供、未合入本分支）。

## 1. 实现

### 1.1 后端权威拦截（`docker/auth_middleware.py`）

- cookie-session 认证并解析出 `user_id` 后、写角色校验前，调用 `_password_change_block`
  → `_password_change_is_required(user_id)`：**每个请求**用 `Database(get_db_path())` 查询
  `users.must_change_password`，不信任 JWT 载荷、登录响应或客户端 store。
- `flag=1` 的会话只允许 `PUT /api/users/password`、`POST /api/logout`、`GET /api/auth/me`；
  其余受保护 `/api`（GET 与写方法同一口径）在进入路由前返回 `HTTP 403`：
  `{"code":"password_change_required","message_key":"auth.password_change_required","detail":t("auth.password_change_required")}`。
  拒绝时尽力写 `ACCESS_DENIED` 审计（`detail.reason="password_change_required"`），审计异常只留 warning，
  不改变拒绝结果。
- API Key 分支在此闸门之前返回，不套 `must_change_password`；公开白名单（登录/登出/注册/健康/背景等）
  在更早处放行，不受影响；`flag=0` 继续原管理员写校验与业务路由，零行为变化。
- 最小鉴权测试可能没有 `users` 表：查询异常只 warning 并回落原鉴权链，保证既有隔离测试不因新表查询崩成 500。
- `docker/auth.py`：`AuthMeResponse` 补 `must_change_password: bool = False`；`/api/auth/me`
  的 `SELECT` 补该列并返回真实布尔值（回退路径同样返回，且补回 `id` 以符合响应模型）。
- 三语后端 key 追加：`pilotstd/i18n/{zh_CN,zh_TW,en}.json` → `auth.password_change_required`。
- 未改 `docker/users.py`：`_validate_password`、`verify_user(old)`、`change_password` 的
  清标志 `clear_must_change_password` + `SessionStore.remove_by_user`（全部会话，含当前）全部保持原实现。

### 1.2 前端双保险

- `web/src/stores/app.ts`：新增 `mustChangePassword`（默认 false）；`loadPreferences()` 以
  `/auth/me` 的 DB 值刷新，`clearUser()` 重置；flag=1 时 `loadPreferences()` 提前返回，避免
  偏好接口必被后端 403 与拦截器重入。
- `web/src/views/LoginView.vue`：登录响应先写 `store.mustChangePassword` 再置 `loggedIn`；
  `must_change_password=true` → `router.push('/change-password')`，flag=0 → 仍 `'/'`；带
  `?password_changed=1` 返回时显示“密码已修改，请使用新密码重新登录”成功提示（`role="status"`）。
- `web/src/constants/auth.ts`：强制改密路由唯一常量 `FORCE_PASSWORD_CHANGE_PATH='/change-password'`。
- `web/src/router.ts`：新增受保护路由 `/change-password`（`permission:'user'`，无侧边栏/无 titleKey）；
  全局守卫在未登录探测时改读 `GET /api/auth/me`（DB 权威 flag），flag=1 仅允许强制改密页，
  `/` 与所有业务深链重定向到 `/change-password`；guest 页仍放行以便退出/重新登录；flag=0 普通用户
  仍走原 `prepareRoute`（含 admin 权限判断），手动访问 `/change-password` 回 `/`。
- `web/src/App.vue`：flag=1（或位于强制改密页）不渲染正常 `AppLayout`，导航/快捷操作全部不出现。
- `web/src/api/http.ts`：响应错误拦截器识别 `403 + data.code==='password_change_required'`
  后调用 `setPasswordChangeRequiredHandler` 注册的处理器并继续 `reject`（业务层仍可感知错误）；
  普通 403（如 `forbidden`）不触发；不受仅豁免 401 的 `skipGlobalAuthRedirect` 影响。
- `web/src/bootstrap/registerHttpHandlers.ts`：注册强制改密处理器 → 置
  `store.mustChangePassword=true` 并在非 `/change-password` 时 `router.push('/change-password')`
  （已在强制页不重复导航，避免提交中丢状态）。
- `web/src/views/ForcePasswordChangeView.vue`：旧密码/新密码/确认三输入；必填、`passwordPolicyIssue`
  （与后端 `_validate_password` 同序：长度→字母→数字，复用 `register.*` 三语提示）、两次一致校验；
  仅“修改密码”提交与“退出登录”两个动作，无跳过/稍后/进入主界面入口；成功后清 store 并
  `router.push({ path:'/login', query:{ password_changed:'1' } })`；退出调用 `POST /logout`，
  即使服务端登出失败也清本地状态回 `/login`；400 用三语合并提示（旧密码不正确或新密码不符合要求）。
- 三语 Web locale 追加 `auth.password_change_required` 与 `auth.force_password.*`（zh-CN/zh-TW/en 同键集）。

### 1.3 不变量

- 后端是权威：仅隐藏前端菜单/路由不能绕过；每次请求按 DB 当前 flag 判断。
- flag=1 的必要自助路径（改密/退出/读取自身标记）可用；改密仍要求旧密码正确 + 新密码满足原策略。
- 改密成功后 DB flag=0、该用户全部会话失效、旧密码不能登录、新密码重新登录后 flag=false 可正常访问。
- API Key 无用户 flag，行为不变；flag=0 普通用户/管理员、公开登录白名单行为不变；无 schema 变更。

## 2. 测试与门禁证据（本地，2026-12-20）

命令工作目录分别为 worktree 根或 `web/`；Python 为 `D:\PilotStd\.venv\Scripts\python.exe`，Node 为
`C:\Program Files\nodejs\node.exe`。

| 项 | 命令 | 结果 |
|---|---|---|
| 新增后端 OBS-08 | `python -m pytest tests/test_obs08_forced_password_change.py -q` | **11 passed**（先失败后通过） |
| 既有鉴权回归 | `pytest tests/test_docker_auth.py tests/test_auth_middleware_extra.py tests/test_users_wechat_auth.py tests/test_session_invalidation.py tests/test_settings_auth.py tests/test_api_favorites_auth.py tests/test_superuser_password_env.py tests/test_api_write_admin_only.py tests/test_security_login_failed.py -q` | **68 passed** |
| i18n + 相关 API 回归 | `pytest tests/unit/test_i18n.py tests/unit/test_i18n_completeness.py tests/test_i18n_key_count.py tests/test_i18n_thread_safety.py tests/test_api_audit_register_endpoints.py tests/test_login_background_api.py tests/test_api_snapshot.py -q` | **87 passed, 4 subtests passed** |
| 前端全量 | `node node_modules/vitest/vitest.mjs run` | **174 files passed / 1518 tests passed**，exit 0 |
| 类型检查 | `node node_modules/vue-tsc/bin/vue-tsc.js -p tsconfig.app.json --noEmit`；`vue-tsc.js -b` | 均 exit 0 |
| ESLint（改动文件） | `node node_modules/eslint/bin/eslint.js <changed web ts/vue>` | **0 errors**，25 warnings（仓库既有 no-explicit-any/no-unused-vars 风格） |
| 构建 | `node node_modules/vite/bin/vite.js build` | **built**，exit 0 |
| Ruff（改动 Python + 新测试） | `ruff check docker/auth.py docker/auth_middleware.py tests/test_obs08_forced_password_change.py` | All checks passed |
| 门禁 | `check_g_010_code_size.py`、`check_g_012_comment_density.py`、`check_g_012_sql_schema.py`、`check_i18n_hardcoded_python.py`、`check_design_tokens.py`、`check_g_064_intent_comments.py` | 均 exit 0（G-064 `violations=0`；G-055 A=0；G-012 SQL 102 条 0 不一致） |
| 真实浏览器 E2E（隔离副本） | `node web/scripts/obs08-e2e-real-browser.mjs`（Playwright Chromium 151.0.7922.34，`127.0.0.1:18908`） | **21/21 断言 PASS，exit 0**；证据见下 §4 与 `docs/audits/evidence/2026-12-20-obs08-e2e/` |

新增前端测试文件/断言（`web/src/...`）：
`stores/app-auth.test.ts`（flag 复位、/auth/me 恢复、默认/普通 false）、
`views/LoginView.test.ts`（flag=1 先跳强制页、flag=0 仍跳 `/`、成功提示）、
`router.forcePassword.test.ts`（刷新/已登录直达深链被改道、刷新停在强制页允许、普通用户 `/settings` 不受影响、
普通用户访问强制页回 `/`）、`api/__tests__/http.test.ts`（403 指定 code 触发、普通 403 不触发、
skipGlobalAuthRedirect 仍触发）、`bootstrap/registerHttpHandlers.test.ts`（置位+跳转、已在强制页不重复 push）、
`views/ForcePasswordChangeView.test.ts`（三输入/仅两动作/无跳过、必填、三语策略、不一致、成功清 store 回
login 带提示参数、400 本地化、退出成功与失败均清态回 login、三语 key 完整）、`router.test.ts`（路由清单 + `/change-password`）。

后端新增测试覆盖（`tests/test_obs08_forced_password_change.py`）：flag=1 弱口令登录返回 true 且
`/auth/me` 含 DB flag 与身份；flag=1 admin 的受保护读/写/管理 GET 均 403 统一 JSON 且未进入路由；
登录后 DB 改 flag=1 下一次请求立即拦截；弱新密码（太短/缺数字）与错误旧密码仍 400、flag 不变、旧密码仍可登录；
flag=1 可 logout 且旧会话失效；成功改密后 flag=0、`sessions_revoked=1`、旧 cookie `/auth/me` 401、
旧密码登录 401、新密码登录 flag=false 且可访问受保护读；flag=0 普通用户正常 GET、普通写仍是 `forbidden`；
携带 flagged cookie 但用 API Key（X-API-KEY 与 Bearer 两通道）访问仍 200；三语后端 key 均非空。

## 3. 复核与剩余

- 已查阅（本分支）：`docs/reference/coding-standards.md`（G-064 分支为何注释、TS/Vue 类型安全）、
  `docs/reference/pre-commit-checklist.md`、`docs/governance/gates.md`（G-010/G-012/G-047/G-055/G-064）、
  `docs/governance/ISSUE_LEDGER.md` OBS-08 行、`docs/architecture/overview.md`、`docs/onboarding/03-architecture.md`；
  另在 Win worktree 只读查阅了 WG 批1只读分析稿 §5（OBS-08 核实与批准方案，未修改该 worktree）。
- 已做差异自审：后端仅 `docker/auth.py`、`docker/auth_middleware.py`、三语后端 i18n；未触碰
  `docker/users.py`、未改 schema/migration/密码策略；前端仅 OBS-08 相关 store/router/App/LoginView/http/
  registerHttpHandlers/新强制页/常量/三语 locale 与测试；未提交 `node_modules`、`dist` 或 pnpm 自动生成的临时文件。
- 验证边界（如实）：原仅以 FastAPI `TestClient` 与 Vue Router/Pinia/组件挂载的 Vitest 覆盖 HTTP 与渲染路径；
  **2026-12-20 已补真实浏览器 E2E（见 §4，通过）**。**未跑全量后端 pytest**（仅跑了上列 166 个相关用例）；
  **未部署生产**；PR #261 已合并到 main，发布/部署另按治理流程与用户授权。
- 后续动作：合并后状态标签为 **已验证**（实现已合并 v0.278.0 + 真实浏览器 E2E 通过）；发布/部署不属于本证据页范围。

## 4. 真实浏览器端到端验证（2026-12-20，通过）

- **合并状态**：PR #261 已合并，`origin/main` merge commit `5b637eb0a1656cc6bd05ee48cc410ecf687fc1a0`，版本 **v0.278.0**；
  本证据分支 `docs/obs08-e2e-evidence-20261220` 从该 main 建独立 worktree `C:\Temp\wt-obs08-e2e-20261220`。
- **隔离运行环境**：`C:\Temp\obs08-e2e-runtime-20261220`（`git archive` of main + 构建后的 `web/dist`），
  仅以运行时副本的 `data/`、`library/`、`logs/` 为数据目录；使用 `uvicorn docker.app:app --host 127.0.0.1 --port 18908`
  启动真实 FastAPI 应用（health `schema_version=93`；VERSION/pilotstd `0.278.0`）。临时设置 `SUPERUSER`、
  随机 `SUPERUSER_PASSWORD`/`JWT_SECRET`（不写入证据/不打印）、`STANDARD_ROOT` 指向副本 `library/`、
  `PILOTSTD_SECURITY_NOTIFY_ENABLED=false`。仅在副本库种入测试账号（`must_change_password=1`），**未触碰生产 DB**。
- **浏览器/脚本**：Playwright `@playwright/test` 启动 Chromium `151.0.7922.34` headless（1366×900，zh-CN），
  脚本 `web/scripts/obs08-e2e-real-browser.mjs`；测试账号密码仅通过 `OBS08_OLD_PASSWORD` / `OBS08_NEW_PASSWORD`
  环境变量传入，脚本与证据 JSON 不记录 cookie/token/密码。
- **实测链路（21/21 断言通过，exit 0）**：
  1. 弱密码账号登录（`POST /api/login`）→ HTTP 200、`ok=true`、`must_change_password=true`；浏览器路由落到
     `/change-password`（不是 `/`）；此时 DOM 中 `.layout` 数量为 0（未渲染正常 AppLayout）；页面仅有
     “修改密码”“退出登录”两个动作，无跳过/稍后入口。
  2. 强制页期间 `GET /api/auth/me` → 200、`must_change_password=true`（放行且读 DB）；其他受保护 API
     `GET /api/stats` → **403**，响应体 `{"code":"password_change_required","message_key":"auth.password_change_required","detail":"为保障账号安全，请先修改密码"}`。
  3. 在强制页填写旧/新/确认并通过表单提交 `PUT /api/users/password` → HTTP 200、`ok=true`、`sessions_revoked=1`；
     页面回到 `/login?password_changed=1`，`role=status` 成功提示为 “密码已修改，请使用新密码重新登录。”；
     原会话再请求 `GET /api/auth/me` → **401**（会话已撤销）。
  4. 使用新密码重新登录 → HTTP 200、`must_change_password=false`；路由进入 `/`，`.layout .topbar` 正常渲染；
     `GET /api/auth/me` → 200 且 `must_change_password=false`；`GET /api/stats` → **200**（受保护 API 恢复可访问）。
- **截图/JSON/日志证据**（均在 `docs/audits/evidence/2026-12-20-obs08-e2e/`）：
  - `result.json`：21 条断言全部 `ok:true`、各 HTTP 响应状态/脱敏响应体、浏览器版本与时间戳。
  - `01-login-weak-password-filled.png`（登录页，密码掩码）、`02-forced-password-change-page.png`（强制改密页，
    无导航/仅两动作）、`03-login-relogin-notice.png`（改密成功后重登提示）、`04-main-ui-after-relogin.png`
    （新密码重登后的主界面，系统状态显示 v0.278.0）。
  - `server-access-evidence.txt`：运行时 uvicorn 访问日志摘录（仅路径/状态码，已扫描无 cookie/token/密码）。
  - 说明：`result.json.consoleErrors` 仅记录刻意探测 401/403 时的浏览器网络状态日志，不是应用异常。
- **复现方式**：在隔离副本准备好 flagged 测试账号并启动服务后，设置 `OBS08_BASE_URL`、`OBS08_EVIDENCE_DIR`、
  `OBS08_USERNAME`、`OBS08_OLD_PASSWORD`、`OBS08_NEW_PASSWORD` 环境变量，运行
  `node scripts/obs08-e2e-real-browser.mjs`（工作目录 `web/`）。脚本不硬编码密码、不打印 cookie/token。
