import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { configureAuth } from '@/api/client'

import { useAuthStore } from '../auth'

const user = {
  id: 7,
  email: 'customer@example.com',
  full_name: 'Demo Customer',
  role: 'customer',
  phone: null,
  city: 'Kochi',
  is_blocked: false,
  created_at: '2026-01-01T00:00:00Z',
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('auth store', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })
  afterEach(() => vi.unstubAllGlobals())

  it('signs in, keeps the session and restores it', async () => {
    const fetchMock = vi.fn(async () => json(200, { access_token: 'abc', token_type: 'bearer', expires_in: 3600, user }))
    vi.stubGlobal('fetch', fetchMock)
    const auth = useAuthStore()
    await auth.login('customer@example.com', 'secret-password')
    expect(auth.isAuthenticated).toBe(true)
    expect(auth.role).toBe('customer')

    setActivePinia(createPinia())
    const restored = useAuthStore()
    expect(restored.token).toBe('abc')
    expect(restored.user?.full_name).toBe('Demo Customer')
  })

  it('does not restore an expired session', () => {
    localStorage.setItem(
      'homecrew.session',
      JSON.stringify({ token: 'old', user, expiresAt: Date.now() - 1000 }),
    )
    const auth = useAuthStore()
    expect(auth.token).toBeNull()
    expect(auth.isAuthenticated).toBe(false)
  })

  it('surfaces the API error message on a failed login', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        json(401, { error: { code: 'invalid_credentials', message: 'E-mail or password is incorrect' } }),
      ),
    )
    const auth = useAuthStore()
    await expect(auth.login('x@example.com', 'wrong')).rejects.toMatchObject({
      status: 401,
      code: 'invalid_credentials',
      message: 'E-mail or password is incorrect',
    })
    expect(auth.isAuthenticated).toBe(false)
  })

  it('signs out when the server says the account is blocked', async () => {
    localStorage.setItem('homecrew.session', JSON.stringify({ token: 't', user, expiresAt: Date.now() + 60_000 }))
    const auth = useAuthStore()
    configureAuth(() => auth.token, () => {})
    vi.stubGlobal('fetch', vi.fn(async () => json(403, { error: { code: 'account_blocked', message: 'Blocked' } })))
    await auth.refresh()
    expect(auth.isAuthenticated).toBe(false)
    expect(localStorage.getItem('homecrew.session')).toBeNull()
  })
})
