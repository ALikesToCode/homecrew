import createClient, { type Middleware } from 'openapi-fetch'

import type { components, paths } from './schema'

export type Schemas = components['schemas']
export type User = Schemas['UserOut']
export type Role = User['role']
export type Service = Schemas['ServiceOut']
export type Booking = Schemas['BookingOut']
export type BookingStatus = Booking['status']
export type BookingAction = Schemas['TransitionIn']['action']

/** A failed API call, carrying the server's error envelope. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown[]

  constructor(status: number, code: string, message: string, details: unknown[] = []) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: unknown[] }
}

export function toApiError(status: number, body: unknown): ApiError {
  const envelope = (body ?? {}) as ErrorEnvelope
  const code = envelope.error?.code ?? 'http_error'
  const message = envelope.error?.message ?? `Request failed (${status})`
  return new ApiError(status, code, message, envelope.error?.details ?? [])
}

let getToken: () => string | null = () => null
let onUnauthorized: () => void = () => {}

/** Wire the client to the auth store without importing it (avoids a cycle). */
export function configureAuth(tokenGetter: () => string | null, unauthorized: () => void): void {
  getToken = tokenGetter
  onUnauthorized = unauthorized
}

const auth: Middleware = {
  onRequest({ request }) {
    const token = getToken()
    if (token) request.headers.set('Authorization', `Bearer ${token}`)
    return request
  },
  onResponse({ response }) {
    if (response.status === 401 && getToken()) onUnauthorized()
    return response
  },
}

export const api = createClient<paths>({
  // Same origin as the page; the API sits behind the same host (Vite proxy or nginx).
  baseUrl: typeof window === 'undefined' ? '' : window.location.origin,
  // Look fetch up on each call so tests can stub it.
  fetch: (request) => globalThis.fetch(request),
})
api.use(auth)

/** Await an openapi-fetch call and return its data, or throw an ApiError. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok || error !== undefined) throw toApiError(response.status, error)
  return data as T
}

/** For requests openapi-fetch does not model well: multipart uploads and file downloads. */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(path, { ...init, headers })
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => ({}))
    if (response.status === 401 && token) onUnauthorized()
    throw toApiError(response.status, body)
  }
  return response
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const response = await authFetch(path)
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Something went wrong'
}
