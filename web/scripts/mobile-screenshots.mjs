#!/usr/bin/env node
/**
 * 移动端（390×844，企微内置浏览器近似视口）截图 + 水平溢出检测（**手动脚本，不进 CI**）。
 *
 * 用途（移动端可用性验收）：
 *   1. 对关键页面逐页截图，产物落 `web/test-results/mobile/`（gitignore 已忽略）；
 *   2. 用 `document.documentElement.scrollWidth > clientWidth` 判定"页面级水平溢出"，
 *      并把最右侧越界的元素打到报告里（便于定位是哪块内容把页面撑宽）；
 *   3. 额外截一张「汉堡 → 导航抽屉」展开态。
 *
 * 前置：
 *   - 已启动前端 dev server（`pnpm dev`，默认 127.0.0.1:5173；`/api` 由 vite 代理到
 *     `VITE_API_TARGET` 或默认局域网 Docker）；
 *   - Playwright chromium 已安装（`pnpm exec playwright install chromium`）。
 *
 * 用法：
 *   # 1) 不登录（只能截到 /login，用于确认登录页在窄屏不溢出）
 *   node scripts/mobile-screenshots.mjs
 *   # 2) 登录后逐页截图（凭证从环境变量读，禁止写进仓库）
 *   PowerShell:  $env:PILOTSTD_USERNAME='admin'; $env:PILOTSTD_PASSWORD='***'; node scripts/mobile-screenshots.mjs
 *   bash:        PILOTSTD_USERNAME=admin PILOTSTD_PASSWORD=*** node scripts/mobile-screenshots.mjs
 *
 * 可选环境变量：
 *   PILOTSTD_WEB_URL   默认 http://127.0.0.1:5173
 *   PILOTSTD_SHOT_DIR  默认 web/test-results/mobile
 *
 * 退出码：0 = 所有页面无水平溢出；1 = 有页面溢出（报告里有逐页明细）。
 */
import { chromium } from '@playwright/test'
import fs from 'node:fs/promises'
import path from 'node:path'

const BASE_URL = process.env.PILOTSTD_WEB_URL || 'http://127.0.0.1:5173'
const USERNAME = process.env.PILOTSTD_USERNAME || ''
const PASSWORD = process.env.PILOTSTD_PASSWORD || ''
const OUT_DIR = process.env.PILOTSTD_SHOT_DIR || path.resolve('test-results/mobile')

/** 关键页面（与任务包一致）：首页 / 待处理 / 收藏 / 标准状态 / 聚合搜索 / 设置 / 通知日志 */
const ROUTES = [
  ['home', '/'],
  ['pending', '/pending'],
  ['favorites', '/favorites'],
  ['standards-status', '/standards-status'],
  ['aggregate', '/aggregate'],
  ['settings', '/settings'],
  ['notification-logs', '/notification-logs'],
]

/** 390×844（iPhone 12/13/14 逻辑像素），touch + mobile 让 CSS 的 coarse pointer 分支生效 */
const VIEWPORT = { width: 390, height: 844 }

async function login(page) {
  if (!USERNAME || !PASSWORD) {
    console.warn('[WARN] 未提供 PILOTSTD_USERNAME/PILOTSTD_PASSWORD：只截登录页，其余页面可能被重定向回 /login')
    return false
  }
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' })
  await page.waitForSelector('input[name="username"]', { timeout: 15000 })
  await page.fill('input[name="username"]', USERNAME)
  await page.fill('input[name="password"]', PASSWORD)
  await Promise.all([
    page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 20000 }),
    page.click('button[type="submit"]'),
  ])
  return true
}

/** 量页面级水平溢出：scrollWidth > clientWidth 即"整页被撑宽"；附最右侧越界元素便于定位 */
async function measureOverflow(page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const clientWidth = doc.clientWidth
    const offenders = []
    for (const el of document.querySelectorAll('body *')) {
      const rect = el.getBoundingClientRect()
      if (rect.width > 0 && rect.right > clientWidth + 1) {
        const tag = el.tagName.toLowerCase()
        const cls = typeof el.className === 'string' && el.className ? `.${el.className.split(/\s+/).slice(0, 2).join('.')}` : ''
        offenders.push(`${tag}${cls} right=${Math.round(rect.right)}`)
        if (offenders.length >= 5) break
      }
    }
    return { scrollWidth: doc.scrollWidth, clientWidth, overflow: doc.scrollWidth - clientWidth, offenders }
  })
}

async function main() {
  await fs.mkdir(OUT_DIR, { recursive: true })

  const browser = await chromium.launch()
  const context = await browser.newContext({
    viewport: VIEWPORT,
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
    locale: 'zh-CN',
  })
  const page = await context.newPage()

  /** 页面 JS 异常也要留痕（白屏时报告能直接指出原因） */
  const pageErrors = []
  page.on('pageerror', (err) => pageErrors.push(err.message))

  const report = []
  let loggedIn = false
  try {
    loggedIn = await login(page)
  } catch (e) {
    console.warn(`[WARN] 登录失败：${e.message}`)
  }

  // 未登录时先截登录页（登录页本身就是移动端入口之一）
  if (!loggedIn) {
    await page.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(1200)
    const metrics = await measureOverflow(page)
    report.push({ name: 'login', path: '/login', ...metrics })
    await page.screenshot({ path: path.join(OUT_DIR, 'login.png'), fullPage: true })
  }

  for (const [name, route] of ROUTES) {
    try {
      await page.goto(`${BASE_URL}${route}`, { waitUntil: 'domcontentloaded' })
      // 给首屏请求/骨架屏留时间（避免截图拍到 loading 态），并等图标字体就绪（PrimeIcons）
      await page.waitForTimeout(1500)
      await page.evaluate(() => document.fonts.ready)
      const metrics = await measureOverflow(page)
      report.push({ name, path: route, ...metrics })
      await page.screenshot({ path: path.join(OUT_DIR, `${name}.png`), fullPage: true })

      // 首页额外截一张抽屉展开态
      if (route === '/' && (await page.locator('#mobile-nav-trigger').count()) > 0) {
        await page.click('#mobile-nav-trigger')
        await page.waitForTimeout(400)
        await page.screenshot({ path: path.join(OUT_DIR, 'home-nav-drawer.png'), fullPage: false })
        await page.keyboard.press('Escape')
      }
    } catch (e) {
      report.push({ name, path: route, error: e.message })
    }
  }

  await browser.close()

  await fs.writeFile(path.join(OUT_DIR, 'report.json'), JSON.stringify({ baseUrl: BASE_URL, viewport: VIEWPORT, loggedIn, pageErrors, report }, null, 2), 'utf8')

  const overflowPages = report.filter((item) => item.overflow > 0)
  console.log(`\n移动端截图完成：${OUT_DIR}`)
  console.log(`视口 ${VIEWPORT.width}×${VIEWPORT.height}；登录=${loggedIn ? '是' : '否'}`)
  for (const item of report) {
    if (item.error) {
      console.log(`  [ERROR] ${item.name} (${item.path}): ${item.error}`)
      continue
    }
    const flag = item.overflow > 0 ? '[OVERFLOW]' : '[ok]'
    console.log(`  ${flag} ${item.name.padEnd(18)} scrollWidth=${item.scrollWidth} clientWidth=${item.clientWidth} overflow=${item.overflow}`)
    for (const offender of item.offenders || []) console.log(`        越界: ${offender}`)
  }
  if (pageErrors.length) {
    console.log(`\n页面 JS 异常（${pageErrors.length} 条，截图可能不完整）：`)
    for (const msg of pageErrors.slice(0, 10)) console.log(`  - ${msg}`)
  }
  if (overflowPages.length) {
    console.log(`\n[FAIL] ${overflowPages.length} 个页面存在水平溢出：${overflowPages.map((i) => i.path).join(', ')}`)
    process.exitCode = 1
  }
}

main().catch((err) => {
  console.error(`[FATAL] ${err.stack || err.message}`)
  process.exitCode = 1
})
