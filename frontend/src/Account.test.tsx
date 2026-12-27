import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { getToken, setToken } from './api'
import { account } from './storage'

const token = (sub: string) => btoa(JSON.stringify({ sub })) + '.fixture'
const json = (body: unknown, status = 200) => Response.json(body, { status })
const order = { id: 'ord-A', total: 451, status: 'ACCEPTED' }
const chat = '/api/agent/conversations'
const cancellation = '/api/orders/ord-A/cancel'
let calls: string[]
let overrides: Record<string, () => Response | Promise<Response>>

function delay() {
  let resolve!: (response: Response | Promise<Response>) => void
  const promise = new Promise<Response>(done => { resolve = done })
  return { promise, resolve }
}

beforeEach(() => {
  localStorage.clear()
  setToken(null)
  calls = []
  overrides = {}
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const path = new URL(url).pathname
    calls.push(path)
    if (overrides[path]) return overrides[path]()
    const id = new Headers(init.headers).get('Authorization') === 'Bearer ' + token('A') ? 'A' : 'B'
    if (path === '/api/auth/login') {
      const email = JSON.parse(String(init.body)).email
      const sub = email[0]
      return json({ token: token(sub), user: { id: sub, email } })
    }
    if (path === '/api/profile') return json({ city: 'Pune', diet: 'veg', allergens: [] })
    if (path === '/api/cart') return json({ items: [], total: 0, is_valid: true })
    if (path === '/api/restaurants') return json([])
    if (path === '/api/restaurants/next-opening') return json({ open_now: false, next_open_at: null })
    if (path === chat) return json({ conversation_id: 'chat-' + id })
    if (path === chat + '/chat-' + id) return json({ conversation_id: 'chat-' + id, messages: [{ role: 'user', content: 'Dinner ' + id }, { role: 'assistant', content: 'Private ' + id }] })
    if (path === chat + '/chat-' + id + '/messages') return json({ conversation_id: 'chat-' + id, response: 'Reply ' + id, traces: [] })
    if (path === '/api/orders/ord-' + id) return json({ ...order, id: 'ord-' + id, total: id === 'A' ? 451 : 702 })
    return json({ detail: 'Unavailable' }, 404)
  })
})
afterEach(() => { cleanup(); setToken(null); vi.unstubAllGlobals() })
function mount() { return render(<MemoryRouter><App /></MemoryRouter>) }
async function login(id: string) {
  fireEvent.change(await screen.findByLabelText('Email address'), { target: { value: id + '@example.org' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'test-only' } })
  fireEvent.click(screen.getByText('Sign in'))
  await screen.findByText(id + '@example.org')
}
function restore() {
  setToken(token('A'))
  account('A').saveOrder(order.id)
  return mount()
}

it('uses a same-origin API path for the Docker root base', async () => {
  vi.stubEnv('VITE_API_BASE_URL', '/')
  try {
    vi.resetModules()
    const { api } = await import('./api')
    const request = vi.fn().mockResolvedValue(json([]))
    vi.stubGlobal('fetch', request)
    await api.restaurants(new URLSearchParams({ city: 'Pune' }))
    expect(request).toHaveBeenCalledWith('/api/restaurants?city=Pune', expect.anything())
  } finally {
    vi.unstubAllEnvs()
    vi.resetModules()
  }
})

it('clears A on sign-out and restores only B on a shared browser', async () => {
  for (const id of ['A', 'B']) {
    account(id).saveChats(['chat-' + id])
    account(id).saveOrder('ord-' + id)
  }
  mount()
  await login('A')
  await screen.findByText('Private A')
  await screen.findByText('₹451')
  expect(calls).not.toContain(chat + '/chat-B')
  fireEvent.click(screen.getByText('Sign out'))
  expect(getToken()).toBeNull()
  expect(Object.keys(localStorage).some(key => key.includes('.A.'))).toBe(false)
  await login('B')
  await screen.findByText('Private B')
  await screen.findByText('₹702')
  expect(screen.queryByText('Private A')).toBeNull()
  expect(screen.queryByText('₹451')).toBeNull()
})

it('rejects legacy, malformed and unauthorized pointers without showing cached titles', async () => {
  setToken(token('B'))
  localStorage.setItem('twiggy.conversations', '[{"title":"Private A"}]')
  localStorage.setItem('twiggy.lastOrder', 'ord-A')
  localStorage.setItem('twiggy.v2.B.conversations', '{oops')
  localStorage.setItem('twiggy.v2.B.lastOrder', '../orders/ord-A')
  const view = mount()
  await screen.findByLabelText('Message Genie')
  expect(calls.some(p => p.includes('orders') || p.includes('conversations'))).toBe(false)
  view.unmount()
  account('B').saveChats(['chat-A'])
  account('B').saveOrder('ord-A')
  mount()
  await screen.findByText(/Some conversations/)
  expect(screen.queryByText('Private A')).toBeNull()
  expect(screen.queryByText('Cancel order')).toBeNull()
  expect(localStorage.getItem('twiggy.conversations')).toBeNull()
})

it('remounts the dashboard when another tab switches the bearer', async () => {
  account('A').saveChats(['chat-A'])
  account('B').saveChats(['chat-B'])
  restore()
  await screen.findByText('Private A')
  localStorage.setItem('twiggy.token', token('B'))
  fireEvent(window, new StorageEvent('storage', { key: 'twiggy.token' }))
  await screen.findByText('Private B')
  expect(screen.queryByText('Private A')).toBeNull()
  expect(screen.queryByText('Cancel order')).toBeNull()
  expect(account('A').conversations()).toEqual([])
})

it('requires backend verification before opening cached history', async () => {
  overrides['/api/profile'] = () => json({}, 401)
  account('A').saveChats(['chat-A'])
  restore()
  await screen.findByText('Welcome back')
  expect(calls).toEqual(['/api/profile'])
  expect(account('A').lastOrder()).toBeNull()
})

it('reloads an accepted order and waits for one confirmed cancellation', async () => {
  const result = delay()
  overrides[cancellation] = () => result.promise
  const first = restore()
  await screen.findByText('Cancel order')
  first.unmount()
  mount()
  const button = await screen.findByText('Cancel order')
  fireEvent.click(button)
  fireEvent.click(button)
  expect(button).toBeDisabled()
  expect(calls.filter(p => p === cancellation)).toHaveLength(1)
  expect(screen.queryByText('This order was cancelled.')).toBeNull()
  result.resolve(json({ ...order, status: 'CANCELLED' }))
  await screen.findByText('This order was cancelled.')
  expect(screen.queryByText('Cancel order')).toBeNull()
})

it('keeps the last verified order when cancellation fails', async () => {
  overrides[cancellation] = () => json({ detail: 'Refresh status' }, 409)
  restore()
  fireEvent.click(await screen.findByText('Cancel order'))
  await screen.findByText(/Cancellation not confirmed.*Refresh status/)
  expect(screen.getByText('Cancel order')).toBeEnabled()
  expect(screen.getByText('₹451')).toBeInTheDocument()
  expect(screen.queryByText('This order was cancelled.')).toBeNull()
})

it('preserves the first prompt on network failure and retries once despite repeated clicks', async () => {
  const result = delay()
  overrides[chat] = () => result.promise
  setToken(token('A'))
  mount()
  const prompt = await screen.findByText(/Veg under/)
  fireEvent.click(prompt)
  fireEvent.click(prompt)
  await screen.findByText('Starting conversation…')
  expect(calls.filter(p => p === chat)).toHaveLength(1)
  delete overrides[chat]
  result.resolve(Promise.reject(new Error('offline')))
  await screen.findByText(/Could not reach/)
  expect(screen.getByLabelText('Message Genie')).toHaveValue('Find vegetarian food under ₹500')
  fireEvent.click(screen.getByText('Retry'))
  await screen.findByText('Reply A')
  expect(calls.filter(p => p === chat)).toHaveLength(2)
  expect(account('A').conversations()).toEqual(['chat-A'])
})

it('retries an explicit new conversation after backend failure without sending a message', async () => {
  overrides[chat] = () => json({ detail: 'Try again later' }, 503)
  setToken(token('A'))
  mount()
  fireEvent.click(await screen.findByText('New conversation'))
  await screen.findByText(/Try again later/)
  delete overrides[chat]
  fireEvent.click(screen.getByText('Retry'))
  await waitFor(() => expect(account('A').conversations()).toHaveLength(1))
  expect(calls.some(path => path.endsWith('/messages'))).toBe(false)
})

it.each([200, 401])('ignores late creation response %i after switching accounts', async status => {
  const result = delay()
  overrides[chat] = () => result.promise
  mount()
  await login('A')
  fireEvent.click(screen.getByText(/Veg under/))
  fireEvent.click(screen.getByText('Sign out'))
  await login('B')
  await act(async () => result.resolve(json({ conversation_id: 'chat-A' }, status)))
  expect(getToken()).toBe(token('B'))
  expect(account('A').conversations()).toEqual([])
  expect(calls.some(path => path.endsWith('/messages'))).toBe(false)
})
