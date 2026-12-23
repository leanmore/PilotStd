// P5 真实浏览器 e2e：真实 uvicorn（临时 DB/seed/MockProvider）+ 真实 Vite dev + Chromium。
import { defineConfig } from '@playwright/test'

const python = process.env.PYTHON || 'python'

export default defineConfig({
  testDir: './e2e',
  timeout: 120000,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:5174',
    navigationTimeout: 60000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `"${python}" ../scripts/compliance_e2e_server.py`,
      url: 'http://127.0.0.1:9031/api/health',
      timeout: 120000,
      reuseExistingServer: false,
      env: { ...process.env, COMPLIANCE_E2E_PORT: '9031', SUPERUSER: 'superadmin', PYTHONIOENCODING: 'utf-8' },
    },
    {
      command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5174',
      url: 'http://127.0.0.1:5174',
      timeout: 120000,
      reuseExistingServer: false,
      env: { ...process.env, VITE_API_TARGET: 'http://127.0.0.1:9031' },
    },
  ],
})
