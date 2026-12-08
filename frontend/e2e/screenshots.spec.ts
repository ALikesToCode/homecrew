import { test, type Page } from '@playwright/test'

// Refreshes the README screenshots from the seeded demo data: SCREENSHOTS=1 pnpm e2e screenshots
test.skip(!process.env.SCREENSHOTS, 'only when refreshing the README images')
test.use({ viewport: { width: 1280, height: 860 } })

const out = (name: string) => `../docs/screenshots/${name}.png`

async function signIn(page: Page, email: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('E-mail').fill(email)
  await page.getByLabel('Password').fill('demo-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByTestId('signed-in-as').waitFor()
}

test('capture screens', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('service-card').first().waitFor()
  await page.screenshot({ path: out('catalogue') })

  await signIn(page, 'customer@example.com')
  await page.getByLabel('Search services').fill('leak')
  await page.getByRole('button', { name: 'Search' }).click()
  await page.getByTestId('service-card').filter({ hasText: 'Leak repair' }).click()
  await page.getByTestId('professional-card').filter({ hasText: 'Demo Plumber Arun' }).click()
  const day = new Date()
  day.setDate(day.getDate() + 2)
  while (day.getDay() === 0) day.setDate(day.getDate() + 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  await page.getByLabel('Day').fill(`${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`)
  await page.getByTestId('slot').nth(2).click()
  await page.getByLabel('Address').fill('42 Demo Street, Kochi')
  await page.screenshot({ path: out('booking') })
  await page.getByRole('button', { name: 'Request booking' }).click()
  await page.getByTestId('booking-status').waitFor()
  await page.getByRole('button', { name: 'Sign out' }).click()

  await signIn(page, 'plumber.arun@example.com')
  await page.getByTestId('job-card').first().waitFor()
  await page.screenshot({ path: out('professional-jobs') })
  await page.getByRole('button', { name: 'Sign out' }).click()

  await signIn(page, 'admin@example.com')
  await page.getByTestId('revenue').waitFor()
  await page.screenshot({ path: out('admin-dashboard') })
})
