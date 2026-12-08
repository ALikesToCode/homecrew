import type { RouteLocationRaw } from 'vue-router'

import type { Role } from '@/api/client'

export interface AccessRule {
  /** Signed-in users with one of these roles may open the page. */
  roles?: Role[]
  /** Only for signed-out visitors (login, register). */
  guestOnly?: boolean
}

export interface SessionView {
  isAuthenticated: boolean
  role: Role | null
}

export function homeFor(role: Role | null): string {
  if (role === 'admin') return '/admin'
  if (role === 'professional') return '/pro'
  return '/'
}

/** Decide whether a navigation may go ahead, or where to send the user instead. */
export function checkAccess(
  rule: AccessRule,
  session: SessionView,
  fullPath: string,
): true | RouteLocationRaw {
  if (rule.guestOnly && session.isAuthenticated) return homeFor(session.role)
  if (rule.roles) {
    if (!session.isAuthenticated) return { path: '/login', query: { redirect: fullPath } }
    if (!session.role || !rule.roles.includes(session.role)) return homeFor(session.role)
  }
  return true
}

/** Only follow redirects to paths inside the app. */
export function safeRedirect(value: unknown): string | null {
  if (typeof value !== 'string') return null
  if (!value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return null
  return value
}
