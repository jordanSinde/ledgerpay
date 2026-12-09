import { defineConfig } from '@playwright/test'
import process from 'node:process'

const database = process.env.E2E_DATABASE_URL
if (!database || !/^ledgerpay_e2e(?:_|$)/.test(new URL(database).pathname.slice(1))) {
  throw new Error('Set E2E_DATABASE_URL to a dedicated database named ledgerpay_e2e or ledgerpay_e2e_*')
}
const sandbox = process.env.E2E_LAB_DATABASE_URL
if (sandbox && (!/^ledgerpay_e2e_lab(?:_|$)/.test(new URL(sandbox).pathname.slice(1)) ||
    new URL(sandbox).pathname === new URL(database).pathname)) {
  throw new Error('Set E2E_LAB_DATABASE_URL to a dedicated database named ledgerpay_e2e_lab or ledgerpay_e2e_lab_*')
}
const python = process.env.E2E_PYTHON || '.venv/bin/python'
const env = {DATABASE_URL: database, SECRET_KEY:'ledgerpay-playwright-local',
  DEBUG:'false', ENABLE_DEMO_SEED:'false', ENABLE_LAB:sandbox ? 'true' : 'false', LAB_DATABASE_URL:sandbox || ''}

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  timeout: 50_000,
  use: {
    baseURL:'http://127.0.0.1:5174',
    trace:'retain-on-failure',
    launchOptions: {
      executablePath:process.env.E2E_CHROME_BIN,
      args:['--disable-gpu', '--disable-software-rasterizer', '--disable-dev-shm-usage'],
    },
  },
  webServer: [
    {command:`${python} manage.py migrate --noinput && ${python} manage.py runserver 127.0.0.1:8001 --noreload`,
      cwd:'../backend', env, url:'http://127.0.0.1:8001/api/v1/auth/csrf/', reuseExistingServer:false},
    {command:'npm run dev -- --port 5174 --strictPort', env:{LEDGERPAY_DEV_API:'http://127.0.0.1:8001'},
      url:'http://127.0.0.1:5174', reuseExistingServer:false},
  ],
})
