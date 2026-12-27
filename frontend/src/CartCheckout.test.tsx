import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken } from './api'
import type { Address, Cart, Preview } from './types'

vi.mock('./api', () => ({
  api: {
    nextOpening: vi.fn(),
    login: vi.fn(), register: vi.fn(), profile: vi.fn(), updateProfile: vi.fn(),
    addresses: vi.fn(), addAddress: vi.fn(), updateAddress: vi.fn(), deleteAddress: vi.fn(),
    restaurants: vi.fn(), menu: vi.fn(), cart: vi.fn(),
    addCart: vi.fn(), setCart: vi.fn(), removeCart: vi.fn(), preview: vi.fn(), acknowledge: vi.fn(), place: vi.fn(), order: vi.fn(), cancel: vi.fn(),
    createConversation: vi.fn(), message: vi.fn(), history: vi.fn(), userFromToken: vi.fn(() => null),
  },
  getToken: vi.fn(() => localStorage.getItem('twiggy.token')),
  setToken: vi.fn((value: string | null) => value ? localStorage.setItem('twiggy.token', value) : localStorage.removeItem('twiggy.token')),
}))

const addresses: Address[] = [
  { id: 1, label: 'Home', address_text: '12 MG Road', city: 'Bengaluru', latitude: null, longitude: null, is_default: true },
  { id: 2, label: 'Work', address_text: '44 Indiranagar', city: 'Bengaluru', latitude: null, longitude: null, is_default: false },
]

const multiOptionCart: Cart = {
  cart_id: 'cart1',
  cart_version: 3,
  restaurant_id: 'R007',
  items: [
    { dish_id: 'D0153', dish_name: 'Fruit Custard', restaurant_id: 'R007', quantity: 1, unit_price: 148, line_total: 148, violations: [] },
    { dish_id: 'D0154', dish_name: 'Fruit Custard', restaurant_id: 'R007', quantity: 2, unit_price: 223, line_total: 446, violations: [] },
  ],
  total: 594,
  is_valid: true,
  violations: [],
}

function setupAuth(cart: Cart = multiOptionCart) {
  vi.mocked(api.nextOpening).mockResolvedValue({ open_now: false, checked_at: '2026-12-26T12:00:00+05:30', next_open_at: null })
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: null })
  vi.mocked(api.addresses).mockResolvedValue(addresses)
  vi.mocked(api.cart).mockResolvedValue(cart)
  vi.mocked(api.restaurants).mockResolvedValue([
    {
      id: 'R007', name: 'Dosa Junction 7', city: 'Bengaluru', cuisine: 'Desserts',
      description: '', rating: 3.6, is_open: true, price_band: 3,
      estimated_eta_minutes: 25, eta_is_fallback: false,
    },
  ])
}

beforeEach(() => {
  localStorage.clear()
  vi.resetAllMocks()
  vi.mocked(getToken).mockReset()
})

afterEach(cleanup)

describe('Phase 5: Cart, address selection, itemized bill, and confirmation safeguards', () => {
  it('distinguishes identical-name dish IDs in cart, shows itemized bill, and persists delivery address switch', async () => {
    setupAuth()
    vi.mocked(api.updateAddress).mockResolvedValue({ ...addresses[1], is_default: true })
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)

    expect(await screen.findByText('#D0153')).toBeInTheDocument()
    expect(screen.getByText('#D0154')).toBeInTheDocument()
    expect(screen.getByText('Item subtotal (3 items)')).toBeInTheDocument()
    expect(screen.getByText('Not charged in simulator')).toBeInTheDocument()

    const addressSelect = screen.getByLabelText('Select delivery address')
    fireEvent.change(addressSelect, { target: { value: '2' } })
    await waitFor(() => expect(api.updateAddress).toHaveBeenCalledWith(2, { is_default: true }))
  })

  it('prevents duplicate order submission and shows preview expiry & delivery address', async () => {
    setupAuth()
    const preview: Preview = {
      ...multiOptionCart,
      cart_id: 'cart1',
      cart_version: 3,
      restaurant_id: 'R007',
      preparation_minutes: 18,
      estimated_eta_minutes: 28,
      eta_is_fallback: false,
      is_fallback_address: false,
      high_value_acknowledgement_required: false,
      high_value_warning: null,
      acknowledgement_id: null,
      confirmation_id: 'conf-123',
      confirmation_expires_at: '2026-12-26T12:15:00+05:30',
    }
    vi.mocked(api.preview).mockResolvedValue(preview)

    let resolvePlace!: (val: Awaited<ReturnType<typeof api.place>>) => void
    vi.mocked(api.place).mockImplementation(() => new Promise(res => { resolvePlace = res }))

    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /Preview order/i }))

    expect(await screen.findByText('Delivering to Home')).toBeInTheDocument()
    expect(screen.getByText('Preview valid until')).toBeInTheDocument()

    const confirmBtn = screen.getByRole('button', { name: /Confirm and place order/i })
    fireEvent.click(confirmBtn)
    fireEvent.click(confirmBtn)
    expect(api.place).toHaveBeenCalledTimes(1)

    resolvePlace({
      id: 'ORD-55', status: 'PLACED', total: 594, restaurant_id: 'R007',
      items: [], eta_minutes: 28, status_events: [{ status: 'PLACED', occurred_at: '' }],
    })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Order preview and confirmation' })).toBeNull())
  })

  it('recovers cleanly when cart mutation fails without corrupting UI state', async () => {
    setupAuth()
    vi.mocked(api.removeCart).mockRejectedValueOnce(new Error('Network timeout'))
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)

    const removeButtons = await screen.findAllByRole('button', { name: 'Remove Fruit Custard' })
    fireEvent.click(removeButtons[0])

    expect((await screen.findAllByText('Network timeout')).length).toBeGreaterThan(0)
    expect(screen.getByText('#D0153')).toBeInTheDocument()
  })
})
