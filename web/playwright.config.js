import { defineConfig, devices } from '@playwright/test'

const baseURL = process.env.PWA_TEST_URL || 'http://127.0.0.1:4173/2FA/'
export default defineConfig({
  testDir: './e2e',
  timeout: 45000,
  workers: 2,
  retries: 0,
  expect: { timeout: 10000 },
  use: { baseURL },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'webkit', use: { ...devices['iPhone 13'], browserName: 'webkit' } },
  ],
  webServer: process.env.PWA_TEST_URL ? undefined : { command: 'node e2e/serve.mjs', url: baseURL },
})
