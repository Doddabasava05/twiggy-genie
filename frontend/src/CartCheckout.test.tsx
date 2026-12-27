import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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
    addCart: vi.fn(), setCart: vi.fn(), decrementCart: vi.fn(), removeCart: vi.fn(), preview: vi.fn(), acknowledge: vi.fn(), place: vi.fn(), order: vi.fn(), cancel: vi.fn(),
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

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Phase 5: Cart, address selection, itemized bill, and confirmation safeguards', () => {
  it('decrements once despite rapid clicks, ignores an older refresh, and keeps quantity one on reload', async () => {
    setupAuth()
    const { api: realApi } = await vi.importActual<typeof import('./api')>('./api')
    vi.mocked(api.decrementCart).mockImplementation(realApi.decrementCart)
    const updatedCart: Cart = {
      ...multiOptionCart,
      cart_version: 4,
      items: [multiOptionCart.items[0], { ...multiOptionCart.items[1], quantity: 1, line_total: 223 }],
      total: 371,
    }
    let persistedCart = multiOptionCart
    let finishMutation!: () => void
    let finishRefresh!: () => void
    let getCount = 0
    const fetchCartUpdate = vi.fn(async (_url: string, init: RequestInit) => {
      if (init.method === 'POST') {
        await new Promise<void>(resolve => { finishMutation = resolve })
        persistedCart = updatedCart
      } else if (++getCount === 2) {
        await new Promise<void>(resolve => { finishRefresh = resolve })
        return Response.json({ ...multiOptionCart, cart_version: 2, items: [], total: 0 })
      }
      return Response.json(persistedCart)
    })
    vi.mocked(api.cart).mockImplementation(realApi.cart)
    vi.mocked(api.createConversation).mockResolvedValue({ conversation_id: 'cart-refresh' })
    vi.mocked(api.message).mockResolvedValue({ conversation_id: 'cart-refresh', response: 'Here is your cart.', traces: [] })
    vi.mocked(api.history).mockResolvedValue({ conversation_id: 'cart-refresh', messages: [] })
    vi.stubGlobal('fetch', fetchCartUpdate)
    const dashboard = <MemoryRouter initialEntries={['/']}><App /></MemoryRouter>
    const page = render(dashboard)

    const option = (await screen.findByText('#D0154')).closest<HTMLElement>('.cart-line')!
    expect(within(option).getByText('2', { exact: true })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('textbox', { name: 'Message Genie' }), { target: { value: 'Show my cart' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    await waitFor(() => expect(finishRefresh).toBeDefined())
    const minus = within(option).getByRole('button', { name: 'Decrease Fruit Custard quantity' })
    fireEvent.click(minus)
    fireEvent.click(minus)
    expect(api.decrementCart).toHaveBeenCalledTimes(1)
    finishMutation()

    expect(await within(option).findByText('1', { exact: true })).toBeInTheDocument()
    expect(within(option).getByText('#D0154')).toBeInTheDocument()
    expect(await screen.findByText('Item subtotal (2 items)')).toBeInTheDocument()
    expect(fetchCartUpdate).toHaveBeenCalledWith(expect.stringMatching(/\/api\/cart\/items\/D0154\/decrement$/), expect.objectContaining({
      method: 'POST',
      body: '{"cart_version":3}',
    }))
    expect(api.removeCart).not.toHaveBeenCalled()

    finishRefresh()
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Message Genie' })).toBeEnabled())
    expect(within(option).getByText('1', { exact: true })).toBeInTheDocument()

    page.unmount()
    render(dashboard)
    const reloadedOption = (await screen.findByText('#D0154')).closest<HTMLElement>('.cart-line')!
    expect(within(reloadedOption).getByText('1', { exact: true })).toBeInTheDocument()
    expect(screen.getByText('Item subtotal (2 items)')).toBeInTheDocument()
    expect(api.cart).toHaveBeenCalledTimes(3)
    expect(fetchCartUpdate.mock.calls.filter(([, init]) => init.method === 'POST')).toHaveLength(1)
    expect(fetchCartUpdate.mock.calls.some(([, init]) => init.method === 'DELETE')).toBe(false)
  })

  it('uses the same decrement action for quantity one and retains other dishes', async () => {
    setupAuth()
    vi.mocked(api.decrementCart).mockResolvedValue({
      ...multiOptionCart, cart_version: 4, items: [multiOptionCart.items[1]], total: 446,
    })
    render(<MemoryRouter initialEntries={['/']}><App /></MemoryRouter>)
    const line = (await screen.findByText('#D0153')).closest<HTMLElement>('.cart-line')!
    fireEvent.click(within(line).getByRole('button', { name: 'Decrease Fruit Custard quantity' }))
    await waitFor(() => expect(line).not.toBeInTheDocument())
    expect(api.decrementCart).toHaveBeenCalledWith('D0153', 3)
    expect(api.removeCart).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Decrease Fruit Custard quantity' })).toBeInTheDocument()
    expect(screen.getByText('Item subtotal (2 items)')).toBeInTheDocument()
  })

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
