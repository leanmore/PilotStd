# OBS-08 真实浏览器端到端证据（2026-12-20）

- **代码基线**：`origin/main` `5b637eb0`（PR #261 已合并，v0.278.0）。
- **脚本**：`web/scripts/obs08-e2e-real-browser.mjs`（Playwright Chromium `151.0.7922.34`，headless，1366×900，zh-CN）。
- **隔离运行时副本**：`C:\Temp\obs08-e2e-runtime-20261220`（`git archive` of main + 构建后的 `web/dist`；
  独立 `data/`、`library/`、`logs/`，`uvicorn docker.app:app` 监听 `127.0.0.1:18908`，health `schema_version=93`）。
  只在副本库种入测试账号 `obs08e2e`（`must_change_password=1`）；密码仅经 `OBS08_OLD_PASSWORD` / `OBS08_NEW_PASSWORD`
  环境变量传入脚本；随机服务端口令/JWT secret 未写入任何证据或输出；**未触碰生产 DB**。
- **运行方式**（在 `web/` 下）：
  `OBS08_BASE_URL=http://127.0.0.1:18908 OBS08_EVIDENCE_DIR=<this dir> OBS08_USERNAME=obs08e2e OBS08_OLD_PASSWORD=<old> OBS08_NEW_PASSWORD=<new> node scripts/obs08-e2e-real-browser.mjs`

## 结果（21/21 断言 PASS，exit 0）

1. 弱密码测试账号登录 `POST /api/login` → 200、`ok=true`、`must_change_password=true`；路由进入 `/change-password`。
2. 强制改密页无正常 AppLayout（`.layout` 数量 0），仅有“修改密码”“退出登录”两个动作（无跳过/稍后入口）。
3. 期间 `GET /api/auth/me` → 200、`must_change_password=true`；其他受保护 `GET /api/stats` → **403**：
   `{"code":"password_change_required","message_key":"auth.password_change_required","detail":"为保障账号安全，请先修改密码"}`。
4. 表单提交 `PUT /api/users/password` → 200、`ok=true`、`sessions_revoked=1`；回到 `/login?password_changed=1`，
   `role=status` 提示“密码已修改，请使用新密码重新登录。”；原会话 `GET /api/auth/me` → **401**。
5. 新密码重登 → 200、`must_change_password=false`；进入 `/`，`.layout .topbar` 渲染；`GET /api/auth/me` → 200 flag=false；
   `GET /api/stats` → **200**。

## 文件

- `result.json`：逐步断言、状态码、脱敏响应体、浏览器版本、时间戳。
- `01-login-weak-password-filled.png`：登录页（测试账号已填、密码掩码）。
- `02-forced-password-change-page.png`：强制改密页（三输入、两动作，无 AppLayout）。
- `03-login-relogin-notice.png`：改密成功后登录页的重登提示。
- `04-main-ui-after-relogin.png`：新密码重登后的主界面（系统状态显示 v0.278.0）。
- `server-access-evidence.txt`：运行时 uvicorn 访问日志摘录（仅路径/状态码；已扫描无 cookie/token/密码）。

> `consoleErrors` 中的 401/403 条目来自刻意探测的未登录/被拦截请求，属于预期网络状态日志，不是应用异常。
> 本证据仅证明本地隔离副本的真实浏览器链路；不等于生产部署验证。未跑全量后端 pytest，未部署生产。
