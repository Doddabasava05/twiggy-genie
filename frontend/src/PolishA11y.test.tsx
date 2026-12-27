import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken } from './api'
import type { Cart, Preview, Restaurant } from './types'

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

const emptyCart: Cart = { cart_id: 'cart1', cart_version: 1, restaurant_id: null, items: [], total: 0, is_valid: true, violations: [] }
const cart: Cart = {
  cart_id: 'cart1', cart_version: 2, restaurant_id: 'R001',
  items: [{ dish_id: 'D0001', dish_name: 'Masala Dosa', restaurant_id: 'R001', quantity: 1, unit_price: 180, line_total: 180, violations: [] }],
  total: 180, is_valid: true, violations: [],
}
const restaurant: Restaurant = {
  id: 'R001', name: 'Green Table', city: 'Bengaluru', cuisine: 'South Indian',
  description: '', rating: 4.5, is_open: true, price_band: 2, estimated_eta_minutes: 25, eta_is_fallback: false,
}

function setupAuth(initialCart: Cart = emptyCart) {
  vi.mocked(api.nextOpening).mockResolvedValue({ open_now: false, checked_at: '2026-12-26T12:00:00+05:30', next_open_at: null })
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: 500 })
  vi.mocked(api.addresses).mockResolvedValue([])
  vi.mocked(api.cart).mockResolvedValue(initialCart)
  vi.mocked(api.restaurants).mockResolvedValue([restaurant])
}

beforeEach(() => {
  localStorage.clear()
  vi.resetAllMocks()
  vi.mocked(getToken).mockReset()
})

afterEach(cleanup)

describe('Phase 8: Accessibility, Escape-to-close, and toast feedback', () => {
  it('closes MenuDialog on Escape key and announces toast when adding a dish', async () => {
    setupAuth()
    vi.mocked(api.menu).mockResolvedValue({
      restaurant,
      dishes: [{
        id: 'D0001', restaurant_id: 'R001', name: 'Masala Dosa', veg_type: 'veg', jain_friendly: true,
        allergens: [], allergen_metadata_known: true, price: 180, prep_minutes: 15, estimated_eta_minutes: 25,
      }],
    })
    vi.mocked(api.addCart).mockResolvedValue(cart)

    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /Green Table/ }))
    expect(await screen.findByRole('dialog', { name: 'Green Table menu' })).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Green Table menu' })).toBeNull())

    fireEvent.click(screen.getByRole('button', { name: /Green Table/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add Masala Dosa' }))
    expect(await screen.findByText('Added Masala Dosa to cart')).toBeInTheDocument()
  })

  it('closes ConfirmDialog on Escape key without placing an order', async () => {
    setupAuth(cart)
    const preview: Preview = {
      ...cart, cart_id: 'cart1', cart_version: 2, restaurant_id: 'R001',
      preparation_minutes: 15, estimated_eta_minutes: 25, eta_is_fallback: false, is_fallback_address: false,
      high_value_acknowledgement_required: false, high_value_warning: null,
      acknowledgement_id: null, confirmation_id: 'conf-esc',
    }
    vi.mocked(api.preview).mockResolvedValue(preview)

    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /Preview order/i }))
    expect(await screen.findByRole('dialog', { name: 'Order preview and confirmation' })).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Order preview and confirmation' })).toBeNull())
    expect(api.place).not.toHaveBeenCalled()
  })
})
