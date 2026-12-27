import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken } from './api'
import type { Cart, Restaurant } from './types'

vi.mock('./api', () => ({
  api: {
    nextOpening: vi.fn(),
    login: vi.fn(), register: vi.fn(), profile: vi.fn(), updateProfile: vi.fn(), restaurants: vi.fn(), menu: vi.fn(), cart: vi.fn(),
    addCart: vi.fn(), setCart: vi.fn(), removeCart: vi.fn(), preview: vi.fn(), acknowledge: vi.fn(), place: vi.fn(), order: vi.fn(), cancel: vi.fn(),
    createConversation: vi.fn(), message: vi.fn(), history: vi.fn(), userFromToken: vi.fn(() => null),
  },
  getToken: vi.fn(() => localStorage.getItem('twiggy.token')),
  setToken: vi.fn((value: string | null) => value ? localStorage.setItem('twiggy.token', value) : localStorage.removeItem('twiggy.token')),
}))

const emptyCart: Cart = { cart_id: 'cart1', cart_version: 1, restaurant_id: null, items: [], total: 0, is_valid: true, violations: [] }
const sampleRestaurants: Restaurant[] = [
  {
    id: 'R001', name: 'Green Table', city: 'Bengaluru', cuisine: 'South Indian',
    description: '', rating: 4.6, is_open: true, price_band: 2,
    estimated_eta_minutes: 25, eta_is_fallback: false, open_hours: '10:00-22:00',
  },
  {
    id: 'R002', name: 'Spice Garden', city: 'Bengaluru', cuisine: 'North Indian',
    description: '', rating: 4.2, is_open: true, price_band: 1,
    estimated_eta_minutes: 18, eta_is_fallback: true, open_hours: '11:00-23:00',
  },
  {
    id: 'R003', name: 'Closed Bistro', city: 'Bengaluru', cuisine: 'Chinese',
    description: '', rating: 4.9, is_open: false, price_band: 3,
    estimated_eta_minutes: 15, eta_is_fallback: false,
  },
]

function setupAuth(rows: Restaurant[] = sampleRestaurants) {
  vi.mocked(api.nextOpening).mockResolvedValue({ open_now: false, checked_at: '2026-12-26T12:00:00+05:30', next_open_at: null })
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: 700 })
  vi.mocked(api.cart).mockResolvedValue(emptyCart)
  vi.mocked(api.restaurants).mockResolvedValue(rows)
}

beforeEach(() => {
  localStorage.clear()
  vi.resetAllMocks()
  vi.mocked(getToken).mockReset()
})

afterEach(cleanup)

describe('Phase 2: Restaurant discovery filters, search, and sorting', () => {
  it('excludes closed restaurants and renders matched dish badges on dish search', async () => {
    setupAuth()
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)

    expect(await screen.findByText('Green Table')).toBeInTheDocument()
    expect(screen.getByText('Spice Garden')).toBeInTheDocument()
    expect(screen.queryByText('Closed Bistro')).toBeNull()

    vi.mocked(api.restaurants).mockResolvedValueOnce([
      {
        ...sampleRestaurants[0],
        matched_dishes: [{ id: 'D0001', name: 'Masala Dosa', price: 180 }],
      },
    ])

    const searchInput = screen.getByLabelText('Search restaurants, cuisines, or dishes')
    fireEvent.change(searchInput, { target: { value: 'Dosa' } })

    await waitFor(() => {
      const lastCall = vi.mocked(api.restaurants).mock.calls.at(-1)?.[0]
      expect(lastCall?.get('q')).toBe('Dosa')
    })

    expect(await screen.findByText('Masala Dosa · ₹180')).toBeInTheDocument()
  })

  it('supports city switching, rating, price band, veg, jain, and sorting via backend params', async () => {
    setupAuth()
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    await screen.findByText('Green Table')

    fireEvent.click(screen.getByRole('button', { name: /4\.5\+ Rated/i }))
    await waitFor(() => {
      expect(vi.mocked(api.restaurants).mock.calls.at(-1)?.[0].get('min_rating')).toBe('4.5')
    })

    fireEvent.click(screen.getByRole('button', { name: 'Price band 1' }))
    await waitFor(() => {
      const params = vi.mocked(api.restaurants).mock.calls.at(-1)?.[0]
      expect(params?.get('min_price_band')).toBe('1')
      expect(params?.get('max_price_band')).toBe('1')
    })

    fireEvent.click(screen.getByRole('button', { name: /Pure Veg/i }))
    await waitFor(() => {
      expect(vi.mocked(api.restaurants).mock.calls.at(-1)?.[0].get('vegetarian')).toBe('true')
    })

    fireEvent.click(screen.getByRole('button', { name: 'Jain-friendly' }))
    await waitFor(() => {
      expect(vi.mocked(api.restaurants).mock.calls.at(-1)?.[0].get('jain_friendly')).toBe('true')
    })

    fireEvent.change(screen.getByLabelText('Sort restaurants'), { target: { value: 'eta' } })
    await waitFor(() => {
      const params = vi.mocked(api.restaurants).mock.calls.at(-1)?.[0]
      expect(params?.get('sort_by')).toBe('eta')
      expect(params?.get('min_rating')).toBe('4.5')
      expect(params?.get('jain_friendly')).toBe('true')
    })

    fireEvent.change(screen.getByLabelText('Delivery city'), { target: { value: 'Mumbai' } })
    await waitFor(() => {
      const params = vi.mocked(api.restaurants).mock.calls.at(-1)?.[0]
      expect(params?.get('city')).toBe('Mumbai')
      expect(params?.get('min_rating')).toBeNull()
    })
  })

  it('shows empty state with clear-all reset when filtered search returns no open matches', async () => {
    setupAuth()
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    await screen.findByText('Green Table')

    vi.mocked(api.restaurants).mockResolvedValueOnce([])
    fireEvent.click(screen.getByRole('button', { name: 'Jain-friendly' }))

    expect(await screen.findByText(/Clear all filters/i)).toBeInTheDocument()
    vi.mocked(api.restaurants).mockResolvedValueOnce(sampleRestaurants)
    fireEvent.click(screen.getByRole('button', { name: /Clear all filters/i }))

    expect(await screen.findByText('Green Table')).toBeInTheDocument()
  })

  it('shows grouped smart search suggestions and opens the dish restaurant menu', async () => {
    setupAuth()
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    await screen.findByText('Green Table')

    vi.mocked(api.restaurants).mockResolvedValue([
      {
        ...sampleRestaurants[0],
        matched_dishes: [
          { id: 'D0001', name: 'Masala Dosa', price: 180 },
          { id: 'D0002', name: 'Masala Dosa', price: 220 },
          { id: 'D0001', name: 'Masala Dosa', price: 180 },
        ],
      },
    ])
    vi.mocked(api.menu).mockResolvedValue({
      restaurant: sampleRestaurants[0],
      dishes: [{
        id: 'D0001', restaurant_id: 'R001', name: 'Masala Dosa', veg_type: 'veg',
        jain_friendly: false, allergens: [], allergen_metadata_known: true,
        price: 180, prep_minutes: 15, estimated_eta_minutes: 25,
      }],
    })

    const searchInput = screen.getByLabelText('Search restaurants, cuisines, or dishes')
    fireEvent.focus(searchInput)
    fireEvent.change(searchInput, { target: { value: 'Dosa' } })

    const listbox = await screen.findByRole('listbox', { name: 'Search suggestions' })
    const dishOption = within(listbox).getByRole('button', { name: /Masala Dosa/i })
    expect(dishOption).toHaveTextContent('₹180 / ₹220')
    fireEvent.mouseDown(dishOption)

    await waitFor(() => expect(api.menu).toHaveBeenCalledWith('R001'))
    expect(await screen.findByRole('dialog', { name: 'Green Table menu' })).toBeInTheDocument()
  })

  it('applies budget, spice-level, and eggetarian discovery filters', async () => {
    setupAuth()
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    await screen.findByText('Green Table')

    fireEvent.click(screen.getByRole('button', { name: 'Dishes ≤ ₹150' }))
    await waitFor(() => {
      expect(vi.mocked(api.restaurants).mock.calls.at(-1)?.[0].get('max_price')).toBe('150')
    })

    fireEvent.change(screen.getByLabelText('Spice level'), { target: { value: 'mild' } })
    await waitFor(() => {
      const params = vi.mocked(api.restaurants).mock.calls.at(-1)?.[0]
      expect(params?.get('min_spice_level')).toBe('0')
      expect(params?.get('max_spice_level')).toBe('1')
    })

    fireEvent.click(screen.getByRole('button', { name: 'Eggetarian' }))
    await waitFor(() => {
      expect(vi.mocked(api.restaurants).mock.calls.at(-1)?.[0].get('diet_mode')).toBe('eggetarian')
    })
  })
})
