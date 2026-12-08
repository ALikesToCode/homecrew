import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { router } from '../index'
import { useAuthStore } from '@/stores/auth'

function signIn(role: 'customer' | 'professional' | 'admin'): void {
  const auth = useAuthStore()
  auth.token = 'token'
  auth.expiresAt = Date.now() + 60_000
  auth.user = {
    id: 1,
    email: `${role}@example.com`,
    full_name: 'Test',
    role,
    phone: null,
    city: null,
    is_blocked: false,
    created_at: new Date().toISOString(),
  }
}

describe('router guards', () => {
  beforeEach(async () => {
    localStorage.clear()
    setActivePinia(createPinia())
    await router.push('/')
  })

  it('redirects a guest from a customer page to login', async () => {
    await router.push('/bookings')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/bookings')
  })

  it('keeps a customer out of the admin area', async () => {
    signIn('customer')
    await router.push('/admin/reports')
    expect(router.currentRoute.value.path).toBe('/')
  })

  it('lets each role into its own area', async () => {
    signIn('professional')
    await router.push('/pro/profile')
    expect(router.currentRoute.value.path).toBe('/pro/profile')
    signIn('admin')
    await router.push('/admin/catalogue')
    expect(router.currentRoute.value.path).toBe('/admin/catalogue')
  })

  it('treats an expired session as signed out', async () => {
    signIn('customer')
    useAuthStore().expiresAt = Date.now() - 1
    await router.push('/bookings')
    expect(router.currentRoute.value.path).toBe('/login')
  })
})
