// P5 真实浏览器 e2e：上传→审查→报告→人工复核 + disabled/incomplete 状态（非 route mock）
import { test, expect } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const evidenceDir = path.resolve(process.cwd(), '../docs/audits/evidence/2026-12-23-legal-p5')
const docxPath = path.resolve(process.cwd(), '../tests/fixtures/compliance/policies/sample_policy.docx')
const txtPath = path.resolve(process.cwd(), '../tests/fixtures/compliance/policies/sample_policy.txt')

async function login(page) {
  await page.goto('/login')
  await page.waitForSelector('input[name="username"]')
  await page.fill('input[name="username"]', 'admin')
  await page.fill('input[name="password"]', 'Admin@123')
  await page.click('button[type="submit"]')
  await page.waitForURL('**/', { timeout: 20000 })
}

test('real compliance flow: upload → review → report → human confirm → disabled incomplete', async ({ page }) => {
  fs.mkdirSync(evidenceDir, { recursive: true })
  const pageErrors: string[] = []
  page.on('pageerror', (e) => pageErrors.push(e.message))
  await login(page)
  await page.goto('/compliance')
  await expect(page.locator('.page-title')).toContainText('法规合规审查')
  await expect(page.locator('[data-testid="compliance-health"]')).toContainText('Schema=100')
  await expect(page.locator('.disclaimer-top')).toContainText('completed 只表示审查流程完整，不代表合规')

  // 上传真实 DOCX → 解析成功 → 填 scope → 真实 POST 审查
  await page.locator('input[type="file"]').setInputFiles(docxPath)
  await page.locator('[data-testid="upload-btn"]').click()
  await expect(page.locator('[data-testid="upload-result"]')).toContainText('解析成功')
  const industry = page.locator('[data-testid="scope-industry"]')
  await industry.fill('manufacturing')
  await page.locator('[data-testid="start-review-btn"]').click()
  await expect(page.locator('.report-panel')).toContainText('completed · 流程完整', { timeout: 30000 })
  await expect(page.locator('.report-panel')).toContainText('质量未验证（无标注金集）')
  await expect(page.locator('.report-panel')).toContainText('义务反查（标灰）')
  await expect(page.locator('.report-panel')).toContainText('公司应当依法取得生产许可')
  await expect(page.locator('.finding-card').first()).toContainText('部分覆盖')
  const body1 = await page.locator('body').innerText()
  expect(body1).not.toContain('已合规')
  expect(body1).not.toContain('审查通过')
  await page.screenshot({ path: path.join(evidenceDir, 'browser-report-pending.png'), fullPage: true })

  // 人工复核：pending → confirmed；item 仍 finding，review 仍 completed
  await page.locator('[data-testid="confirm-finding-btn"]').first().click()
  await expect(page.locator('.finding-card .rv-confirmed').first()).toBeVisible({ timeout: 15000 })
  await expect(page.locator('.item').first()).toContainText('finding ·')
  await expect(page.locator('.report-panel')).toContainText('completed · 流程完整')
  await page.screenshot({ path: path.join(evidenceDir, 'browser-finding-confirmed.png'), fullPage: true })

  // e2e 夹具切 disabled → 新上传→审查走真实失败/incomplete 路径
  const mode = await page.evaluate(async () => {
    const r = await fetch('/api/__e2e__/set-mode?mode=disabled', { method: 'GET' })
    return r.ok ? (await r.json()).mode : `http-${r.status}:${(await r.text()).slice(0, 160)}`
  })
  expect(mode).toBe('disabled')
  await page.locator('input[type="file"]').setInputFiles(txtPath)
  await page.locator('[data-testid="upload-btn"]').click()
  await expect(page.locator('[data-testid="upload-result"]')).toContainText('解析成功')
  await page.locator('[data-testid="scope-industry"]').fill('manufacturing')
  await page.locator('[data-testid="start-review-btn"]').click()
  await expect(page.locator('.report-panel')).toContainText('流程未完成（incomplete）', { timeout: 30000 })
  await expect(page.locator('.report-panel')).toContainText('LLM 未启用')
  await expect(page.locator('.report-panel')).toContainText('failed · 审查失败（未完成）')
  await page.screenshot({ path: path.join(evidenceDir, 'browser-disabled-incomplete.png'), fullPage: true })
  expect(pageErrors).toEqual([])
})
