// OBS-08 real-browser E2E probe: weak-password login -> forced password-change page -> 403 gate ->
// change password -> revoked session -> re-login with new password -> main UI.
// Run against an isolated runtime copy only. Never prints cookies, tokens or passwords.
import { chromium } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const baseUrl = (process.env.OBS08_BASE_URL || 'http://127.0.0.1:18908').replace(/\/+$/, '')
const evidenceDir = process.env.OBS08_EVIDENCE_DIR
  || path.resolve(__dirname, '../../docs/audits/evidence/2026-12-20-obs08-e2e')
const username = process.env.OBS08_USERNAME || 'obs08e2e'
const oldPassword = process.env.OBS08_OLD_PASSWORD
const newPassword = process.env.OBS08_NEW_PASSWORD
if (!oldPassword || !newPassword) {
  console.error('Missing OBS08_OLD_PASSWORD / OBS08_NEW_PASSWORD for the isolated test account')
  process.exit(2)
}

fs.mkdirSync(evidenceDir, { recursive: true })

const evidence = {
  startedAt: new Date().toISOString(),
  baseUrl,
  runtime: 'isolated temp copy; no production DB or network secrets used',
  steps: [],
  screenshots: [],
  passed: false,
}

const sanitize = (text) => String(text || '')
  .replace(/(pilotstd_token|csrf_token)=[^;\s]+/gi, '$1=[redacted]')
  .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, 'Bearer [redacted]')

let browser
let page

function check(condition, message) {
  if (!condition) throw new Error(message)
  evidence.steps.push({ step: message, ok: true })
  console.log(`PASS ${message}`)
}

async function shot(name) {
  await page.screenshot({ path: path.join(evidenceDir, name), fullPage: true })
  evidence.screenshots.push(name)
}

async function browserFetch(pathname, method = 'GET') {
  return page.evaluate(async ({ pathname, method }) => {
    const response = await fetch(pathname, { method, credentials: 'include' })
    let body = null
    try { body = await response.json() } catch { /* non-JSON boundary responses are recorded as null */ }
    return { status: response.status, body }
  }, { pathname, method })
}

try {
  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: 'zh-CN' })
  page = await context.newPage()
  const consoleErrors = []
  page.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(sanitize(msg.text()).slice(0, 240)) })
  page.on('pageerror', (err) => consoleErrors.push(sanitize(err.message).slice(0, 240)))
  evidence.browserVersion = browser.version()

  // 1) Login with the flagged weak-password account.
  await page.goto(`${baseUrl}/login`, { waitUntil: 'domcontentloaded' })
  await page.waitForSelector('input[name="username"]')
  await page.locator('input[name="username"]').fill(username)
  await page.locator('input[name="password"]').fill(oldPassword)
  await shot('01-login-weak-password-filled.png')
  const loginRespPromise = page.waitForResponse((r) => r.url().endsWith('/api/login') && r.request().method() === 'POST')
  await page.getByRole('button', { name: /登\s*录/ }).click()
  const loginResp = await loginRespPromise
  const loginBody = await loginResp.json()
  check(loginResp.status() === 200 && loginBody.ok === true, 'flagged weak-password login returns HTTP 200 ok=true')
  check(loginBody.must_change_password === true, 'login response says must_change_password=true')
  evidence.login = { status: loginResp.status(), must_change_password: loginBody.must_change_password, role: loginBody.role }

  // 2) Router must land on the dedicated forced password-change page, not the main layout.
  await page.waitForURL((url) => url.pathname === '/change-password')
  await page.waitForSelector('input[name="old_password"]')
  check(new URL(page.url()).pathname === '/change-password', 'flagged login is routed to /change-password before /')
  check((await page.locator('.layout').count()) === 0, 'normal AppLayout is not rendered on the forced password-change page')
  const actionLabels = (await page.locator('button').allTextContents()).map((s) => s.replace(/\s+/g, '')).filter(Boolean)
  check(actionLabels.length === 2 && actionLabels.includes('修改密码') && actionLabels.includes('退出登录'), 'forced page exposes only change-password and logout actions (no skip/later)')
  const meWhileFlagged = await browserFetch('/api/auth/me')
  check(meWhileFlagged.status === 200 && meWhileFlagged.body?.must_change_password === true, 'GET /api/auth/me is allowed while flagged and returns DB must_change_password=true')
  const blockedStats = await browserFetch('/api/stats')
  check(blockedStats.status === 403, 'other protected API GET /api/stats returns HTTP 403 while flagged')
  check(blockedStats.body?.code === 'password_change_required', 'blocked API body code is password_change_required')
  check(blockedStats.body?.message_key === 'auth.password_change_required', 'blocked API body message_key is auth.password_change_required')
  check(typeof blockedStats.body?.detail === 'string' && blockedStats.body.detail.length > 0, 'blocked API body detail is localized via t()')
  evidence.whileFlagged = {
    authMe: { status: meWhileFlagged.status, must_change_password: meWhileFlagged.body?.must_change_password },
    protectedStats: blockedStats,
    actionLabels,
    appLayoutRendered: false,
  }

  // 3) Change password through the real page form.
  await page.locator('input[name="old_password"]').fill(oldPassword)
  await page.locator('input[name="new_password"]').fill(newPassword)
  await page.locator('input[name="confirm_password"]').fill(newPassword)
  await shot('02-forced-password-change-page.png')
  const changeRespPromise = page.waitForResponse((r) => r.url().endsWith('/api/users/password') && r.request().method() === 'PUT')
  await page.getByRole('button', { name: '修改密码' }).click()
  const changeResp = await changeRespPromise
  const changeBody = await changeResp.json()
  check(changeResp.status() === 200 && changeBody.ok === true, 'PUT /api/users/password succeeds with HTTP 200 ok=true')
  check(Number(changeBody.sessions_revoked) >= 1, 'backend reports at least one revoked session after password change')
  evidence.changePassword = { status: changeResp.status(), ok: changeBody.ok, sessions_revoked: changeBody.sessions_revoked }

  // 4) Success returns to login with a clear re-login notice; old session must be gone.
  await page.waitForURL((url) => url.pathname === '/login')
  await page.waitForSelector('[role="status"]')
  const notice = (await page.locator('[role="status"]').innerText()).trim()
  check(new URL(page.url()).searchParams.get('password_changed') === '1', 'success routes to /login with password_changed=1')
  check(notice.includes('密码已修改') && notice.includes('重新登录'), 'login page shows re-login-with-new-password notice')
  await shot('03-login-relogin-notice.png')
  const oldSessionMe = await browserFetch('/api/auth/me')
  check(oldSessionMe.status === 401, 'session used for the password change is revoked (GET /api/auth/me returns 401)')
  evidence.afterChange = { urlPath: new URL(page.url()).pathname, notice, oldSessionAuthMeStatus: oldSessionMe.status }

  // 5) Re-login with the new password enters the main UI and flag is cleared.
  await page.locator('input[name="username"]').fill(username)
  await page.locator('input[name="password"]').fill(newPassword)
  const reloginPromise = page.waitForResponse((r) => r.url().endsWith('/api/login') && r.request().method() === 'POST')
  await page.getByRole('button', { name: /登\s*录/ }).click()
  const reloginResp = await reloginPromise
  const reloginBody = await reloginResp.json()
  check(reloginResp.status() === 200 && reloginBody.ok === true, 're-login with new password returns HTTP 200 ok=true')
  check(reloginBody.must_change_password === false, 're-login response says must_change_password=false')
  await page.waitForURL((url) => url.pathname === '/')
  await page.waitForSelector('.layout .topbar', { state: 'visible' })
  check(new URL(page.url()).pathname === '/', 'flag=0 re-login lands on the main route /')
  check((await page.locator('.layout .topbar').count()) > 0, 'normal AppLayout is rendered after re-login')
  await page.waitForTimeout(800)
  await shot('04-main-ui-after-relogin.png')
  const meAfter = await browserFetch('/api/auth/me')
  check(meAfter.status === 200 && meAfter.body?.must_change_password === false, 'GET /api/auth/me after re-login returns must_change_password=false')
  const statsAfter = await browserFetch('/api/stats')
  check(statsAfter.status === 200, 'protected API GET /api/stats is accessible again after re-login')
  evidence.afterRelogin = {
    login: { status: reloginResp.status(), must_change_password: reloginBody.must_change_password },
    urlPath: new URL(page.url()).pathname,
    appLayoutRendered: true,
    authMe: { status: meAfter.status, must_change_password: meAfter.body?.must_change_password },
    protectedStatsStatus: statsAfter.status,
  }

  evidence.consoleErrors = consoleErrors
  evidence.passed = true
  evidence.finishedAt = new Date().toISOString()
  fs.writeFileSync(path.join(evidenceDir, 'result.json'), JSON.stringify(evidence, null, 2) + '\n', 'utf8')
  console.log('OBS08_E2E_PASS')
} catch (err) {
  evidence.error = sanitize(err?.stack || err?.message || err).slice(0, 1500)
  evidence.consoleErrors = evidence.consoleErrors || []
  evidence.finishedAt = new Date().toISOString()
  try { if (page) await shot('failure.png') } catch { /* screenshot is best-effort when the page is already closed */ }
  fs.writeFileSync(path.join(evidenceDir, 'result.json'), JSON.stringify(evidence, null, 2) + '\n', 'utf8')
  console.error('OBS08_E2E_FAIL: ' + sanitize(err?.message || err))
  process.exitCode = 1
} finally {
  if (browser) await browser.close()
}
