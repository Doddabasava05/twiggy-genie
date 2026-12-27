import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken } from './api'
import type { Cart } from './types'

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

function setupAuth() {
  vi.mocked(api.nextOpening).mockResolvedValue({ open_now: false, checked_at: '2026-12-26T12:00:00+05:30', next_open_at: null })
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: 500 })
  vi.mocked(api.cart).mockResolvedValue(emptyCart)
  vi.mocked(api.restaurants).mockResolvedValue([])
}

beforeEach(() => {
  localStorage.clear()
  vi.resetAllMocks()
  vi.mocked(getToken).mockReset()
})

afterEach(cleanup)

describe('Phase 7: AI conversational cards, safe formatting, and actions', () => {
  it('renders structured recommendation cards with match reason, View menu, and Add to cart actions', async () => {
    setupAuth()
    vi.mocked(api.createConversation).mockResolvedValue({ conversation_id: 'conv-ai-1' })
    vi.mocked(api.message).mockResolvedValue({
      conversation_id: 'conv-ai-1',
      response: 'Here is a match for your **vegetarian** profile:\n- Masala Dosa at Green Table',
      traces: [{ type: 'tool_started', tool: 'get_menu', status: 'complete' }],
      recommendations: [{
        kind: 'dish',
        restaurant_id: 'R001',
        restaurant_name: 'Green Table',
        cuisine: 'South Indian',
        rating: 4.5,
        is_open: true,
        price_band: 2,
        estimated_eta_minutes: 22,
        eta_is_fallback: false,
        dish_id: 'D0001',
        dish_name: 'Masala Dosa',
        price: 180,
        veg_type: 'veg',
        jain_friendly: true,
        match_reason: 'Jain-friendly · Within ₹500',
      }],
    })
    vi.mocked(api.menu).mockResolvedValue({
      restaurant: {
        id: 'R001', name: 'Green Table', city: 'Bengaluru', cuisine: 'South Indian',
        description: '', rating: 4.5, is_open: true, price_band: 2, estimated_eta_minutes: 22, eta_is_fallback: false,
      },
      dishes: [{
        id: 'D0001', restaurant_id: 'R001', name: 'Masala Dosa', veg_type: 'veg', jain_friendly: true,
        allergens: [], allergen_metadata_known: true, price: 180, prep_minutes: 15, estimated_eta_minutes: 22,
      }],
    })
    vi.mocked(api.addCart).mockResolvedValue({
      ...emptyCart,
      restaurant_id: 'R001',
      items: [{ dish_id: 'D0001', dish_name: 'Masala Dosa', restaurant_id: 'R001', quantity: 1, unit_price: 180, line_total: 180, violations: [] }],
      total: 180,
    })

    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    fireEvent.click(await screen.findByRole('button', { name: /veg under ₹500/i }))

    expect(await screen.findByText('Jain-friendly · Within ₹500')).toBeInTheDocument()
    expect(screen.getByText('vegetarian')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /View menu/i }))
    await waitFor(() => expect(api.menu).toHaveBeenCalledWith('R001'))
    const dialog = await screen.findByRole('dialog', { name: 'Green Table menu' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close menu' }))

    fireEvent.click(screen.getByRole('button', { name: /Add to cart/i }))
    await waitFor(() => expect(api.addCart).toHaveBeenCalledWith('D0001'))
  })
})
