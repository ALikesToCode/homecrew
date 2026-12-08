import { defineConfig, devices } from '@playwright/test'

// Starts the real API (migrated and seeded with demo data) and the built SPA, then drives a browser.
// Needs an empty Postgres database: E2E_DATABASE_URL, by default homecrew_e2e on localhost.
const apiPort = Number(process.env.E2E_API_PORT ?? 8011)
const webPort = Number(process.env.E2E_WEB_PORT ?? 4183)
const webUrl = `http://127.0.0.1:${webPort}`
const databaseUrl =
  process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://homecrew:homecrew@localhost:5432/homecrew_e2e'

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: webUrl,
    timezoneId: 'Asia/Kolkata',
    locale: 'en-IN',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      name: 'api',
      cwd: '../backend',
      command:
        'uv run --frozen alembic upgrade head && uv run --frozen python -m homecrew.seed --reset && ' +
        `uv run --frozen uvicorn homecrew.main:app --host 127.0.0.1 --port ${apiPort}`,
      url: `http://127.0.0.1:${apiPort}/health/ready`,
      timeout: 120_000,
      reuseExistingServer: false,
      env: {
        ENVIRONMENT: 'test',
        DATABASE_URL: databaseUrl,
        JWT_SECRET: 'e2e-only-secret-never-used-elsewhere',
        FRONTEND_URL: webUrl,
        AUTH_RATE_LIMIT: '1000/minute',
        UPLOAD_DIR: 'var/e2e/uploads',
        EXPORT_DIR: 'var/e2e/exports',
        LOG_LEVEL: 'WARNING',
      },
    },
    {
      name: 'web',
      command: `pnpm build && pnpm preview --host 127.0.0.1 --port ${webPort} --strictPort`,
      url: webUrl,
      timeout: 120_000,
      reuseExistingServer: false,
      env: { HOMECREW_API_URL: `http://127.0.0.1:${apiPort}` },
    },
  ],
})
