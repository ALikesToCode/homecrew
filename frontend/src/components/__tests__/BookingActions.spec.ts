import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Booking } from '@/api/client'

import BookingActions from '../BookingActions.vue'

function booking(overrides: Partial<Booking> = {}): Booking {
  return {
    id: 3,
    status: 'requested',
    service: {
      id: 1,
      name: 'Leak repair',
      category: 'Plumbing',
      description: '',
      base_price_minor: 49900,
      duration_minutes: 60,
      is_active: true,
    },
    customer: { id: 2, full_name: 'Demo Customer', phone: null },
    professional: { id: 5, full_name: 'Demo Plumber', phone: null },
    starts_at: '2030-01-07T04:30:00Z',
    ends_at: '2030-01-07T05:30:00Z',
    price_minor: 49900,
    currency: 'INR',
    address: '1 Test Road',
    notes: '',
    status_reason: null,
    payment_status: null,
    review_rating: null,
    allowed_actions: ['accept', 'reject'],
    created_at: '2030-01-01T00:00:00Z',
    ...overrides,
  }
}

afterEach(() => vi.unstubAllGlobals())

describe('BookingActions', () => {
  it('shows only the actions the server allows', () => {
    const wrapper = mount(BookingActions, { props: { booking: booking() } })
    expect(wrapper.findAll('button').map((b) => b.text())).toEqual(['Accept', 'Reject'])
    const none = mount(BookingActions, { props: { booking: booking({ allowed_actions: [] }) } })
    expect(none.findAll('button')).toHaveLength(0)
  })

  it('posts the transition and emits the updated booking', async () => {
    const accepted = booking({ status: 'accepted', allowed_actions: ['complete'] })
    const fetchMock = vi.fn(
      async (_request: Request) =>
        new Response(JSON.stringify(accepted), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const wrapper = mount(BookingActions, { props: { booking: booking() } })
    await wrapper.get('[data-testid="action-accept"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.emitted('updated')).toBeTruthy())

    const request = fetchMock.mock.calls[0]?.[0] as Request
    expect(request.method).toBe('POST')
    expect(new URL(request.url).pathname).toBe('/api/v1/bookings/3/transitions')
    expect(await request.json()).toEqual({ action: 'accept', reason: null })
    expect(wrapper.emitted('updated')?.[0]).toEqual([accepted])
  })

  it('asks for confirmation before rejecting and stops if dismissed', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('prompt', vi.fn(() => null))
    const wrapper = mount(BookingActions, { props: { booking: booking() } })
    await wrapper.get('[data-testid="action-reject"]').trigger('click')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('reports a failure', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async () =>
          new Response(JSON.stringify({ error: { code: 'illegal_transition', message: 'Cannot accept a booking that is cancelled' } }), {
            status: 409,
            headers: { 'Content-Type': 'application/json' },
          }),
      ),
    )
    const wrapper = mount(BookingActions, { props: { booking: booking() } })
    await wrapper.get('[data-testid="action-accept"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.emitted('failed')).toBeTruthy())
    expect(wrapper.emitted('failed')?.[0]).toEqual(['Cannot accept a booking that is cancelled'])
  })
})
