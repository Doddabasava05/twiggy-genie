import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken } from './api'
import type { Order } from './types'

vi.mock('./api', () => ({
  api: {
    nextOpening: vi.fn(),
    login: vi.fn(), register: vi.fn(), profile: vi.fn(), updateProfile: vi.fn(),
    addresses: vi.fn(), addAddress: vi.fn(), updateAddress: vi.fn(), deleteAddress: vi.fn(),
    restaurants: vi.fn(), menu: vi.fn(), cart: vi.fn(),
    addCart: vi.fn(), setCart: vi.fn(), removeCart: vi.fn(), preview: vi.fn(), acknowledge: vi.fn(), place: vi.fn(),
    order: vi.fn(), orders: vi.fn(), cancel: vi.fn(),
    createConversation: vi.fn(), message: vi.fn(), history: vi.fn(), userFromToken: vi.fn(() => null),
  },
  getToken: vi.fn(() => localStorage.getItem('twiggy.token')),
  setToken: vi.fn((value: string | null) => value ? localStorage.setItem('twiggy.token', value) : localStorage.removeItem('twiggy.token')),
}))

const placedOrder: Order = {
  id: 'ord-1001-aaaa',
  status: 'PLACED',
  total: 360,
  restaurant_id: 'R001',
  restaurant_name: 'Green Table',
  created_at: '2026-12-26T12:00:00+05:30',
  items: [{ dish_id: 'D0001', dish_name: 'Masala Dosa', quantity: 2, unit_price: 180, line_total: 360 }],
  address_snapshot: { label: 'Home', address_text: '12 MG Road', city: 'Bengaluru', is_fallback_address: false },
  is_fallback_address: false,
  eta_minutes: 25,
  eta_is_fallback: false,
  status_events: [{ status: 'PLACED', occurred_at: '2026-12-26T12:00:00+05:30' }],
}

const deliveredOrder: Order = {
  id: 'ord-0999-bbbb',
  status: 'DELIVERED',
  total: 220,
  restaurant_id: 'R002',
  restaurant_name: 'Spice Garden',
  created_at: '2026-12-25T19:00:00+05:30',
  items: [{ dish_id: 'D0020', dish_name: 'Paneer Bowl', quantity: 1, unit_price: 220, line_total: 220 }],
  address_snapshot: { label: 'Work', address_text: '44 Indiranagar', city: 'Bengaluru', is_fallback_address: false },
  is_fallback_address: false,
  eta_minutes: 30,
  eta_is_fallback: false,
  status_events: [
    { status: 'PLACED', occurred_at: '2026-12-25T19:00:00+05:30' },
    { status: 'DELIVERED', occurred_at: '2026-12-25T19:30:00+05:30' },
  ],
}

function setupAuth() {
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: null })
}

beforeEach(() => {
  localStorage.clear()
  vi.resetAllMocks()
  vi.mocked(getToken).mockReset()
})

afterEach(() => {
  vi.useRealTimers()
  cleanup()
})

describe('Phase 6: Order history & detailed tracking', () => {
  it('renders empty state when authenticated user has no orders', async () => {
    setupAuth()
    vi.mocked(api.orders).mockResolvedValue([])
    render(<MemoryRouter initialEntries={['/orders']}><App /></MemoryRouter>)

    expect(await screen.findByText('No orders yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Explore restaurants/i })).toBeInTheDocument()
  })

  it('loads order history, switches detail view, filters by status, and recovers from errors', async () => {
    setupAuth()
    vi.mocked(api.orders).mockRejectedValueOnce(new Error('History service unavailable')).mockResolvedValue([placedOrder, deliveredOrder])
    vi.mocked(api.order).mockImplementation(async id => (id === deliveredOrder.id ? deliveredOrder : placedOrder))

    render(<MemoryRouter initialEntries={['/orders']}><App /></MemoryRouter>)
    expect(await screen.findByText('History service unavailable')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { name: 'Green Table' })).toBeInTheDocument()
    expect(screen.getByText('12 MG Road, Bengaluru')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Spice Garden/i }))
    expect(await screen.findByRole('heading', { name: 'Spice Garden' })).toBeInTheDocument()
    // Delivered order must not allow cancellation
    expect(screen.queryByRole('button', { name: 'Cancel order' })).toBeNull()

    vi.mocked(api.orders).mockResolvedValueOnce([placedOrder])
    fireEvent.click(screen.getByRole('tab', { name: 'Placed' }))
    await waitFor(() => expect(api.orders).toHaveBeenLastCalledWith('PLACED'))
  })

  it('requires explicit confirmation before cancelling, prevents duplicate cancel requests, and refreshes history', async () => {
    setupAuth()
    const cancelledOrder: Order = {
      ...placedOrder,
      status: 'CANCELLED',
      status_events: [...placedOrder.status_events, { status: 'CANCELLED', occurred_at: '2026-12-26T12:02:00+05:30' }],
    }
    vi.mocked(api.orders).mockResolvedValueOnce([placedOrder]).mockResolvedValueOnce([cancelledOrder])
    vi.mocked(api.order).mockResolvedValue(placedOrder)

    let resolveCancel!: (val: Order) => void
    vi.mocked(api.cancel).mockImplementation(() => new Promise(res => { resolveCancel = res }))

    render(<MemoryRouter initialEntries={['/orders']}><App /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel order' }))
    expect(api.cancel).not.toHaveBeenCalled()

    const confirmBtn = screen.getByRole('button', { name: 'Confirm cancellation' })
    fireEvent.click(confirmBtn)
    fireEvent.click(confirmBtn)
    expect(api.cancel).toHaveBeenCalledTimes(1)
    expect(api.cancel).toHaveBeenCalledWith(placedOrder.id)

    resolveCancel(cancelledOrder)
    expect(await screen.findByText(/status is now Cancelled/i)).toBeInTheDocument()
    await waitFor(() => expect(api.orders).toHaveBeenCalledTimes(2))
  })

  it('polls active order detail and cleans up timer on unmount', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    setupAuth()
    vi.mocked(api.orders).mockResolvedValue([placedOrder])
    vi.mocked(api.order).mockResolvedValue(placedOrder)

    const view = render(<MemoryRouter initialEntries={['/orders']}><App /></MemoryRouter>)
    await screen.findByRole('heading', { name: 'Green Table' })
    const initialCalls = vi.mocked(api.order).mock.calls.length

    await vi.advanceTimersByTimeAsync(10100)
    expect(vi.mocked(api.order).mock.calls.length).toBeGreaterThan(initialCalls)

    const callsBeforeUnmount = vi.mocked(api.order).mock.calls.length
    view.unmount()
    await vi.advanceTimersByTimeAsync(20000)
    expect(vi.mocked(api.order).mock.calls.length).toBe(callsBeforeUnmount)
  })
})
