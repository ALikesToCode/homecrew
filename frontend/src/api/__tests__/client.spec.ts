import { afterEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError, configureAuth, toApiError, unwrap } from '../client'

afterEach(() => {
  vi.unstubAllGlobals()
  configureAuth(() => null, () => {})
})

describe('API client', () => {
  it('adds the bearer token to requests', async () => {
    const fetchMock = vi.fn(async (_request: Request) => new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    configureAuth(() => 'tok', () => {})
    await unwrap(api.GET('/api/v1/services/categories'))
    const request = fetchMock.mock.calls[0]?.[0] as Request
    expect(request.headers.get('Authorization')).toBe('Bearer tok')
  })

  it('turns the error envelope into an ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({ error: { code: 'slot_unavailable', message: 'That time is no longer available', details: [] } }),
            { status: 409, headers: { 'Content-Type': 'application/json' } },
          ),
      ),
    )
    const failure = unwrap(api.GET('/api/v1/services/categories'))
    await expect(failure).rejects.toBeInstanceOf(ApiError)
    await expect(failure).rejects.toMatchObject({ status: 409, code: 'slot_unavailable' })
  })

  it('reports a 401 for a signed-in user so the app can sign them out', async () => {
    const unauthorized = vi.fn()
    configureAuth(() => 'expired', unauthorized)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401, headers: { 'Content-Type': 'application/json' } })))
    await expect(unwrap(api.GET('/api/v1/auth/me'))).rejects.toMatchObject({ status: 401 })
    expect(unauthorized).toHaveBeenCalledOnce()
  })

  it('copes with bodies that are not the envelope', () => {
    expect(toApiError(502, 'Bad gateway')).toMatchObject({ status: 502, code: 'http_error' })
  })
})
