import { expect, test, type Page } from '@playwright/test'

const PASSWORD = 'demo-password'
const CUSTOMER = 'customer@example.com'
const PLUMBER = 'plumber.arun@example.com'

async function signIn(page: Page, email: string): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('E-mail').fill(email)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByTestId('signed-in-as')).toBeVisible()
}

async function signOut(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('link', { name: 'Sign in' })).toBeVisible()
}

/** A Monday-to-Saturday date (the demo professionals' working days) at least two days ahead. */
function workingDay(): string {
  const day = new Date()
  day.setDate(day.getDate() + 2)
  while (day.getDay() === 0) day.setDate(day.getDate() + 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`
}

test('a customer books, the professional completes, the customer pays and reviews', async ({ page }) => {
  // Customer finds a plumber and requests a slot.
  await signIn(page, CUSTOMER)
  await page.getByLabel('Search services').fill('leak')
  await page.getByRole('button', { name: 'Search' }).click()
  await page.getByTestId('service-card').filter({ hasText: 'Leak repair' }).click()
  await page.getByTestId('professional-card').filter({ hasText: 'Demo Plumber Arun' }).click()
  await expect(page.getByRole('heading', { name: 'Demo Plumber Arun' })).toBeVisible()

  await page.getByLabel('Day').fill(workingDay())
  await page.getByTestId('slot').first().click()
  await page.getByLabel('Address').fill('42 Demo Street, Kochi')
  await page.getByLabel('Notes for the professional').fill('Leak under the kitchen sink')
  await page.getByRole('button', { name: 'Request booking' }).click()

  await expect(page).toHaveURL(/\/bookings\/\d+$/)
  const bookingUrl = new URL(page.url()).pathname
  await expect(page.getByTestId('booking-status')).toHaveText('requested')
  await expect(page.getByTestId('action-cancel')).toBeVisible()

  // Customers cannot open the admin area.
  await page.goto('/admin')
  await expect(page).toHaveURL(/\/$/)
  await signOut(page)

  // The professional accepts the job and marks it done.
  await signIn(page, PLUMBER)
  await expect(page).toHaveURL(/\/pro$/)
  await expect(page.getByTestId('job-card').filter({ hasText: '42 Demo Street' })).toBeVisible()
  await page.goto(bookingUrl)
  await page.getByTestId('action-accept').click()
  await expect(page.getByTestId('booking-status')).toHaveText('accepted')
  await page.getByTestId('action-complete').click()
  await expect(page.getByTestId('booking-status')).toHaveText('completed')
  await signOut(page)

  // The customer pays through the test checkout and leaves a review.
  await signIn(page, CUSTOMER)
  await page.goto(bookingUrl)
  await page.getByTestId('pay').click()
  await expect(page).toHaveURL(/\/checkout\/fake\/\d+$/)
  await page.getByTestId('fake-pay').click()
  await expect(page.getByTestId('payment-result')).toContainText('Paid')
  await page.getByRole('link', { name: 'Back to the booking' }).click()
  await expect(page.getByTestId('payment-status')).toHaveText('paid')

  await page.getByLabel('Rating').selectOption('5')
  await page.getByLabel('Comment').fill('Fixed in twenty minutes.')
  await page.getByRole('button', { name: 'Post review' }).click()
  await expect(page.getByText('Thanks for the review.')).toBeVisible()
})

test('the same slot cannot be booked twice', async ({ page, request }) => {
  const login = await request.post('/api/v1/auth/login', { data: { email: CUSTOMER, password: PASSWORD } })
  const token = (await login.json()).access_token as string
  const headers = { Authorization: `Bearer ${token}` }
  const services = await (await request.get('/api/v1/services?q=fan')).json()
  const serviceId = services.items[0].id as number
  const pros = await (await request.get(`/api/v1/services/${serviceId}/professionals`)).json()
  const proId = pros.items[0].id as number
  const slots = await (
    await request.get(`/api/v1/professionals/${proId}/slots?service_id=${serviceId}&day=${workingDay()}`)
  ).json()
  const body = { professional_id: proId, service_id: serviceId, starts_at: slots[0].starts_at, address: '1 Twice Road' }

  const results = await Promise.all([
    request.post('/api/v1/bookings', { data: body, headers }),
    request.post('/api/v1/bookings', { data: body, headers }),
  ])
  expect(results.map((r) => r.status()).sort()).toEqual([201, 409])

  // The UI no longer offers the taken slot.
  await signIn(page, CUSTOMER)
  await page.goto(`/professionals/${proId}?service=${serviceId}`)
  await page.getByLabel('Day').fill(workingDay())
  await expect(page.getByTestId('slot').first()).toBeVisible()
  const times = await page.getByTestId('slot').allTextContents()
  const taken = new Intl.DateTimeFormat('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  }).format(
    new Date(slots[0].starts_at),
  )
  expect(times).not.toContain(taken)
})
