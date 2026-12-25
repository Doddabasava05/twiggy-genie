import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { api, getToken, setToken } from './api'
import type { Cart, Preview } from './types'

vi.mock('./api', () => ({
  api: {
    login: vi.fn(), register: vi.fn(), profile: vi.fn(), updateProfile: vi.fn(), restaurants: vi.fn(), menu: vi.fn(), cart: vi.fn(),
    addCart: vi.fn(), setCart: vi.fn(), removeCart: vi.fn(), preview: vi.fn(), acknowledge: vi.fn(), place: vi.fn(), order: vi.fn(), cancel: vi.fn(),
    createConversation: vi.fn(), message: vi.fn(), history: vi.fn(), userFromToken: vi.fn(() => null),
  },
  getToken: vi.fn(() => localStorage.getItem('twiggy.token')),
  setToken: vi.fn((value: string | null) => value ? localStorage.setItem('twiggy.token', value) : localStorage.removeItem('twiggy.token')),
}))

const emptyCart: Cart = { cart_id: 'cart1', cart_version: 1, restaurant_id: null, items: [], total: 0, is_valid: true, violations: [] }
const cart: Cart = { cart_id: 'cart1', cart_version: 2, restaurant_id: 'R001', items: [{ dish_id: 'D001', dish_name: 'Paneer bowl', restaurant_id: 'R001', quantity: 1, unit_price: 450, line_total: 450, violations: [] }], total: 450, is_valid: true, violations: [] }
const preview: Preview = { ...cart, cart_id: 'cart1', cart_version: 2, restaurant_id: 'R001', preparation_minutes: 20, estimated_eta_minutes: 35, eta_is_fallback: true, is_fallback_address: true, high_value_acknowledgement_required: false, high_value_warning: null, acknowledgement_id: null, confirmation_id: 'secure-confirmation-from-backend', }

function renderApp(path = '/') { return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>) }
function setupAuthenticated() {
  vi.mocked(getToken).mockReturnValue('stub-token')
  vi.mocked(api.userFromToken).mockReturnValue({ id: 'u1', email: 'test@example.com' })
  vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: 700 })
  vi.mocked(api.cart).mockResolvedValue(cart)
  vi.mocked(api.restaurants).mockResolvedValue([{ id: 'R001', name: 'Green Table', city: 'Bengaluru', cuisine: 'South Indian', description: '', rating: 4.5, is_open: true, price_band: 2, estimated_eta_minutes: 30, eta_is_fallback: true }])
}

beforeEach(() => { localStorage.clear(); vi.clearAllMocks() })
afterEach(cleanup)

describe('Twiggy Genie frontend', () => {
  it('protects the application and provides login', async () => {
    vi.mocked(api.profile).mockResolvedValue({ diet: 'veg', allergens: [], city: 'Bengaluru', default_budget: 700 })
    vi.mocked(api.cart).mockResolvedValue(emptyCart)
    vi.mocked(api.restaurants).mockResolvedValue([])
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument()
    vi.mocked(api.login).mockResolvedValue({ token: 'test-token', user: { id: 'u1', email: 'test@example.com' } })
    fireEvent.change(screen.getByLabelText('Email address'), { target: { value: 'test@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct-horse-123' } })
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }))
    await waitFor(() => expect(api.login).toHaveBeenCalledWith('test@example.com', 'correct-horse-123'))
    expect(setToken).toHaveBeenCalledWith('test-token')
  })

  it('sends chat requests and renders structured tool traces', async () => {
    setupAuthenticated()
    vi.mocked(api.createConversation).mockResolvedValue({ conversation_id: 'conv1' })
    vi.mocked(api.message).mockResolvedValue({ conversation_id: 'conv1', response: 'I found a few vegetarian options.', traces: [{ type: 'tool_started', tool: 'search_restaurants', status: 'complete' }] })
    vi.mocked(api.cart).mockResolvedValue(emptyCart)
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: /veg under ₹500/i }))
    expect(await screen.findByText('Searching restaurants · done')).toBeInTheDocument()
    expect(screen.getByText('I found a few vegetarian options.')).toBeInTheDocument()
    expect(api.message).toHaveBeenCalledWith('conv1', 'Find vegetarian food under ₹500')
  })

  it('restores a saved conversation history and cart quantity controls call the backend', async () => {
    setupAuthenticated()
    localStorage.setItem('twiggy.v2.u1.conversations', JSON.stringify(['conv-older']))
    vi.mocked(api.history).mockResolvedValue({ conversation_id: 'conv-older', messages: [{ role: 'user', content: 'Show me dinner.' }, { role: 'assistant', content: 'Here are a few ideas.' }] })
    vi.mocked(api.setCart).mockResolvedValue({ ...cart, items: [{ ...cart.items[0], quantity: 2, line_total: 900 }], total: 900 })
    renderApp('/')
    expect(await screen.findByText('Here are a few ideas.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Increase Paneer bowl quantity' }))
    await waitFor(() => expect(api.setCart).toHaveBeenCalledWith('D001', 2))
    expect((await screen.findAllByText('₹900')).length).toBeGreaterThan(0)
  })

  it('shows a friendly chat error on API failure', async () => {
    setupAuthenticated()
    vi.mocked(api.createConversation).mockResolvedValue({ conversation_id: 'conv-fail' })
    vi.mocked(api.message).mockRejectedValue(new Error('Genie is temporarily unavailable.'))
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: /veg under ₹500/i }))
    expect((await screen.findAllByText(/Genie is temporarily unavailable/)).length).toBeGreaterThan(0)
    expect(await screen.findByText('I couldn’t complete that just now. Please try again.')).toBeInTheDocument()
  })

  it('requires backend preview confirmation before placing an order', async () => {
    setupAuthenticated()
    vi.mocked(api.preview).mockResolvedValue(preview)
    vi.mocked(api.place).mockResolvedValue({ id: 'ORDER-1', status: 'PLACED', total: 450, restaurant_id: 'R001', items: [], eta_minutes: 35, status_events: [{ status: 'PLACED', occurred_at: '' }] })
    vi.mocked(api.cart).mockResolvedValueOnce(cart).mockResolvedValueOnce(emptyCart)
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: /preview order/i }))
    expect(await screen.findByText('Everything look right?')).toBeInTheDocument()
    expect(screen.getByText('~35 min · estimate')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /confirm and place order/i }))
    await waitFor(() => expect(api.place).toHaveBeenCalledWith('secure-confirmation-from-backend'))
    expect((await screen.findAllByText('PLACED')).length).toBeGreaterThan(0)
  })

  it('requires high-value acknowledgement and then shows final confirmation', async () => {
    setupAuthenticated()
    const warning: Preview = { ...preview, total: 2400, high_value_acknowledgement_required: true, high_value_warning: 'Orders over ₹2,000 require acknowledgement.', acknowledgement_id: 'backend-ack-id', confirmation_id: null }
    vi.mocked(api.preview).mockResolvedValueOnce(warning).mockResolvedValueOnce({ ...warning, high_value_acknowledgement_required: false, acknowledgement_id: null, confirmation_id: 'final-id' })
    vi.mocked(api.acknowledge).mockResolvedValue({ acknowledged: true })
    renderApp('/')
    fireEvent.click(await screen.findByRole('button', { name: /preview order/i }))
    fireEvent.click(await screen.findByRole('button', { name: /i understand — continue to final review/i }))
    await waitFor(() => expect(api.acknowledge).toHaveBeenCalledWith('backend-ack-id'))
    expect(await screen.findByRole('button', { name: /confirm and place order/i })).toBeEnabled()
    expect(api.place).not.toHaveBeenCalled()
  })
})
