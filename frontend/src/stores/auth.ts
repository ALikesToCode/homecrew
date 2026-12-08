import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, ApiError, unwrap, type Role, type Schemas, type User } from '@/api/client'

const STORAGE_KEY = 'homecrew.session'

interface StoredSession {
  token: string
  user: User
  expiresAt: number
}

function readSession(): StoredSession | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const session = JSON.parse(raw) as StoredSession
    return session.expiresAt > Date.now() ? session : null
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', () => {
  const stored = readSession()
  const token = ref<string | null>(stored?.token ?? null)
  const user = ref<User | null>(stored?.user ?? null)
  const expiresAt = ref<number>(stored?.expiresAt ?? 0)

  const isAuthenticated = computed(() => token.value !== null && Date.now() < expiresAt.value)
  const role = computed<Role | null>(() => (isAuthenticated.value ? (user.value?.role ?? null) : null))

  function start(session: Schemas['TokenOut']): void {
    token.value = session.access_token
    user.value = session.user
    expiresAt.value = Date.now() + session.expires_in * 1000
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ token: token.value, user: user.value, expiresAt: expiresAt.value }),
    )
  }

  function logout(): void {
    token.value = null
    user.value = null
    expiresAt.value = 0
    localStorage.removeItem(STORAGE_KEY)
  }

  async function login(email: string, password: string): Promise<User> {
    start(await unwrap(api.POST('/api/v1/auth/login', { body: { email, password } })))
    return user.value as User
  }

  async function register(body: Schemas['RegisterIn']): Promise<User> {
    start(await unwrap(api.POST('/api/v1/auth/register', { body })))
    return user.value as User
  }

  /** Re-read the user (role or block status may have changed since sign-in). */
  async function refresh(): Promise<void> {
    if (!token.value) return
    try {
      user.value = await unwrap(api.GET('/api/v1/auth/me'))
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) logout()
    }
  }

  return { token, user, expiresAt, isAuthenticated, role, login, register, logout, refresh }
})
