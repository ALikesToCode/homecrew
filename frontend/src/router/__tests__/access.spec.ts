import { describe, expect, it } from 'vitest'

import { checkAccess, homeFor, safeRedirect } from '../access'

const guest = { isAuthenticated: false, role: null }
const customer = { isAuthenticated: true, role: 'customer' as const }
const pro = { isAuthenticated: true, role: 'professional' as const }
const admin = { isAuthenticated: true, role: 'admin' as const }

describe('checkAccess', () => {
  it('lets anyone open public pages', () => {
    expect(checkAccess({}, guest, '/')).toBe(true)
    expect(checkAccess({}, admin, '/services/1')).toBe(true)
  })

  it('sends signed-out visitors to the login page with a way back', () => {
    expect(checkAccess({ roles: ['customer'] }, guest, '/bookings?x=1')).toEqual({
      path: '/login',
      query: { redirect: '/bookings?x=1' },
    })
  })

  it('sends signed-in users with the wrong role to their own home', () => {
    expect(checkAccess({ roles: ['admin'] }, customer, '/admin')).toBe('/')
    expect(checkAccess({ roles: ['admin'] }, pro, '/admin')).toBe('/pro')
    expect(checkAccess({ roles: ['professional'] }, admin, '/pro')).toBe('/admin')
    expect(checkAccess({ roles: ['customer'] }, pro, '/bookings')).toBe('/pro')
  })

  it('allows the right role', () => {
    expect(checkAccess({ roles: ['professional'] }, pro, '/pro')).toBe(true)
    expect(checkAccess({ roles: ['customer', 'professional', 'admin'] }, admin, '/bookings/1')).toBe(true)
  })

  it('keeps signed-in users away from login and register', () => {
    expect(checkAccess({ guestOnly: true }, guest, '/login')).toBe(true)
    expect(checkAccess({ guestOnly: true }, pro, '/login')).toBe('/pro')
  })
})

describe('homeFor', () => {
  it('maps roles to landing pages', () => {
    expect(homeFor(null)).toBe('/')
    expect(homeFor('customer')).toBe('/')
    expect(homeFor('professional')).toBe('/pro')
    expect(homeFor('admin')).toBe('/admin')
  })
})

describe('safeRedirect', () => {
  it('only follows paths inside the app', () => {
    expect(safeRedirect('/bookings/3')).toBe('/bookings/3')
    expect(safeRedirect('https://evil.example')).toBeNull()
    expect(safeRedirect('//evil.example')).toBeNull()
    expect(safeRedirect('/\\evil.example')).toBeNull()
    expect(safeRedirect(['/a'])).toBeNull()
    expect(safeRedirect(undefined)).toBeNull()
  })
})
