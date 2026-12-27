import { account, read, validId, write } from './storage'
import type { Address, AgentReply, ChatMessage, AuthResult, Cart, Dish, Order, Preview, Profile, Restaurant, User } from './types'

const base = (import.meta.env.VITE_API_BASE_URL || (import.meta.env.PROD ? '' : 'http://localhost:8000')).replace(/\/+$/, '')
let token: string | null = read('twiggy.token')
export const getToken = () => token
let generation = 0
export const setToken = (value: string | null) => {
  generation++
  token = value
  write('twiggy.token', value)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const session = generation
  function checkSession() {
    if (session !== generation) throw new Error('Session changed.')
  }
  const headers = new Headers(init.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body) headers.set('Content-Type', 'application/json')
  let response: Response
  try { response = await fetch(`${base}${path}`, { ...init, headers }) }
  catch { throw new Error('Could not reach Twiggy Genie. Check that the backend is running.') }
  checkSession()
  if (response.status === 401 && token) {
    // Let the session owner clear its references before discarding the bearer.
    window.dispatchEvent(new Event('twiggy:unauthorized'))
    if (session === generation) setToken(null)
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({})) as { detail?: string | { message?: string; code?: string } }
    const detail = typeof payload.detail === 'string' ? payload.detail : payload.detail?.message
    const code = typeof payload.detail === 'object' ? payload.detail?.code : undefined
    throw Object.assign(new Error(detail || `Request failed (${response.status})`), { code })
  }
  if (response.status === 204) return undefined as T
  const result = await response.json()
  checkSession()
  return result as T
}

export const api = {
  register: (email: string, password: string, profile?: Partial<Profile>) => request<AuthResult>('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password, ...(profile ? { profile } : {}) }) }),
  login: (email: string, password: string) => request<AuthResult>('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  profile: () => request<Profile>('/api/profile'),
  updateProfile: (profile: Profile) => request<Profile>('/api/profile', { method: 'PUT', body: JSON.stringify(profile) }),
  addresses: () => request<Address[]>('/api/addresses'),
  addAddress: (value: Pick<Address, 'label' | 'address_text' | 'city'>) => request<Address>('/api/addresses', { method: 'POST', body: JSON.stringify(value) }),
  updateAddress: (id: number, value: Partial<Address>) => request<Address>(`/api/addresses/${id}`, { method: 'PATCH', body: JSON.stringify(value) }),
  deleteAddress: (id: number) => request<void>(`/api/addresses/${id}`, { method: 'DELETE' }),
  restaurants: (params: URLSearchParams) => request<Restaurant[]>(`/api/restaurants?${params}`),
  nextOpening: (params: URLSearchParams) => request<{ checked_at: string; open_now: boolean; next_open_at: string | null }>(
    `/api/restaurants/next-opening?${params}`,
  ),
  menu: (id: string) => request<{ restaurant: Restaurant; dishes: Dish[] }>(`/api/restaurants/${id}/menu`),
  cart: () => request<Cart>('/api/cart'),
  addCart: (dish_id: string, quantity = 1) => request<Cart>('/api/cart/items', { method: 'POST', body: JSON.stringify({ dish_id, quantity }) }),
  decrementCart: (dishId: string, cartVersion: number) => request<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}/decrement`, { method: 'POST', body: JSON.stringify({ cart_version: cartVersion }) }),
  setCart: (dish_id: string, quantity: number) => request<Cart>(`/api/cart/items/${dish_id}`, { method: 'PUT', body: JSON.stringify({ quantity }) }),
  removeCart: (dish_id: string) => request<Cart>(`/api/cart/items/${dish_id}`, { method: 'DELETE' }),
  preview: () => request<Preview>('/api/cart/preview', { method: 'POST' }),
  acknowledge: (acknowledgement_id: string) => request<{ acknowledged: boolean }>('/api/cart/acknowledge-high-value', { method: 'POST', body: JSON.stringify({ acknowledgement_id }) }),
  place: (confirmation_id: string) => request<Order>('/api/orders', { method: 'POST', body: JSON.stringify({ confirmation_id }) }),
  order: (id: string) => request<Order>(`/api/orders/${id}`),
  orders: (status?: string) => request<Order[]>(status ? `/api/orders?status=${encodeURIComponent(status)}` : '/api/orders'),
  cancel: (id: string) => request<Order>(`/api/orders/${id}/cancel`, { method: 'POST' }),
  createConversation: () => request<{ conversation_id: string }>('/api/agent/conversations', { method: 'POST', signal: AbortSignal.timeout(20000) }),
  message: (id: string, message: string) => request<AgentReply>(`/api/agent/conversations/${id}/messages`, { method: 'POST', body: JSON.stringify({ message }) }),
  history: (id: string) => request<{ conversation_id: string; messages: ChatMessage[] }>(`/api/agent/conversations/${id}`, { signal: AbortSignal.timeout(20000) }),
  userFromToken: (): User | null => {
    try {
      const encoded = (token || '').split('.')[0].replace(/-/g, '+').replace(/_/g, '/')
      const { sub } = JSON.parse(atob(encoded.padEnd(Math.ceil(encoded.length / 4) * 4, '=')))
      // This is a candidate only. App verifies the bearer via /api/profile first.
      return validId(sub) ? { id: sub, email: account(sub).email() } : null
    } catch { return null }
  },
}
