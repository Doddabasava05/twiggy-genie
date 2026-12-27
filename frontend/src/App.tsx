import { DemoPicks } from './DemoPicks'
import { TopNav } from './components/TopNav'
import { DiscoverySections } from './components/DiscoverySections'
import { MenuDialog } from './components/MenuDialog'
import { CartPanel } from './components/CartPanel'
import { ConfirmDialog } from './components/ConfirmDialog'
import { TrackingCard } from './components/TrackingCard'
import { OrdersPage } from './components/OrdersPage'
import { ChatMessageContent } from './components/ChatMessageContent'
import { RecommendationCards } from './components/RecommendationCards'
import { account, discardLegacy, read, validId } from './storage'
import { useChat } from './useChat'
import { useOrder } from './useOrder'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Link, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { ArrowRight, Check, CircleHelp, Leaf, LoaderCircle, LogOut, MessageCircle, Package, Plus, Send, ShieldCheck, Sparkles, X } from 'lucide-react'
import { api, getToken, setToken } from './api'
import type { Address, Cart, DemoView, DiscoveryFilters, Dish, Preview, Profile, Restaurant, Trace, User } from './types'

const DEFAULT_FILTERS: DiscoveryFilters = {
  query: '',
  cuisine: '',
  minRating: null,
  priceBand: null,
  maxDishPrice: null,
  vegetarianOnly: false,
  jainOnly: false,
  dietMode: 'all',
  spiceBand: 'all',
  sortBy: 'recommended',
}

type AuthState = { user: User | null; logout: () => void; login: (user: User, token: string) => void }
const AuthContext = createContext<AuthState>({ user: null, logout: () => {}, login: () => {} })
const useAuth = () => useContext(AuthContext)

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [checking, setChecking] = useState(true)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const logout = useCallback(() => {
    const current = user || api.userFromToken()
    if (current) account(current.id).clear()
    setToken(null)
    setUser(null)
    setChecking(false)
    setFailed(false)
  }, [user])
  const login = useCallback((next: User, token: string) => {
    account(next.id).saveEmail(next.email)
    setToken(token)
    setUser(next)
  }, [])
  useEffect(() => {
    discardLegacy()
    let alive = true
    const candidate = getToken() ? api.userFromToken() : null
    if (!candidate) {
      if (getToken()) setToken(null)
      setChecking(false)
    } else {
      api.profile().then(() => {
        if (alive) setUser(candidate)
      }).catch(() => {
        if (alive && getToken()) setFailed(true)
      }).finally(() => { if (alive) setChecking(false) })
    }
    return () => { alive = false }
  }, [attempt])
  useEffect(() => {
    function sync(event: StorageEvent) {
      if (event.key !== 'twiggy.token' && event.key !== null) return
      const next = read('twiggy.token')
      if (next === getToken()) return
      if (user) account(user.id).clear()
      setUser(null)
      setFailed(false)
      setChecking(true)
      setToken(next)
      setAttempt(n => n + 1)
    }
    window.addEventListener('storage', sync)
    window.addEventListener('twiggy:unauthorized', logout)
    return () => {
      window.removeEventListener('storage', sync)
      window.removeEventListener('twiggy:unauthorized', logout)
    }
  }, [logout, user])
  const auth = useMemo(() => ({ user, logout, login }), [user, logout, login])
  if (checking) return <div className="boot-screen" role="status">Checking your session…</div>
  if (failed) return <div className="boot-screen">Could not verify your session.
    <button onClick={() => { setFailed(false); setChecking(true); setAttempt(n => n + 1) }}>Retry</button>
    <button onClick={logout}>Sign out</button>
  </div>
  return <AuthContext.Provider value={auth}><Routes><Route path="/login" element={user ? <Navigate to="/" /> : <AuthPage mode="login" />} /><Route path="/register" element={user ? <Navigate to="/" /> : <AuthPage mode="register" />} /><Route path="/profile" element={user ? <ProfilePage key={user.id} /> : <Navigate to="/login" />} /><Route path="/orders" element={user ? <OrdersPage key={user.id} /> : <Navigate to="/login" />} /><Route path="/" element={user ? <Dashboard key={user.id} user={user} /> : <Navigate to="/login" />} /><Route path="*" element={<Navigate to="/" />} /></Routes></AuthContext.Provider>
}

function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const navigate = useNavigate(); const { login } = useAuth(); const [email, setEmail] = useState(''); const [password, setPassword] = useState(''); const [city, setCity] = useState('Bengaluru'); const [diet, setDiet] = useState<Profile['diet']>('veg'); const [error, setError] = useState(''); const [busy, setBusy] = useState(false)
  async function submit(e: React.FormEvent) { e.preventDefault(); setBusy(true); setError(''); try { const data = mode === 'login' ? await api.login(email, password) : await api.register(email, password, { diet, city, allergens: [], default_budget: null }); login(data.user, data.token); navigate('/') } catch (err) { setError((err as Error).message) } finally { setBusy(false) } }
  return <main className="auth-shell"><div className="auth-art"><div className="brand-lockup"><span className="brand-mark"><Leaf size={21} /></span><span>Twiggy<span className="brand-light"> Genie</span></span></div><div className="auth-copy"><span className="eyebrow light">A LITTLE MORE DELIGHTFUL</span><h1>Find your next<br />favourite bite.</h1><p>Tell Genie what you’re craving. We’ll find a table-worthy meal, right around the corner.</p><div className="food-orbit"><span>🥗</span><span>🥟</span><span>🍜</span><span>🫓</span><span>🍲</span></div></div><div className="auth-foot">Thoughtfully found. Happily delivered.</div></div><section className="auth-form-side"><div className="auth-form-wrap"><div className="mobile-brand"><span className="brand-mark"><Leaf size={19} /></span>Twiggy Genie</div><span className="eyebrow">YOUR TABLE IS WAITING</span><h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2><p className="muted">{mode === 'login' ? 'Sign in to pick up right where you left off.' : 'A few details, then we’ll find something good.'}</p><form onSubmit={submit} className="form-stack"><label>Email address<input type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" /></label><label>Password<input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required minLength={mode === 'register' ? 8 : 1} value={password} onChange={e => setPassword(e.target.value)} placeholder="••••••••••" /></label>{mode === 'register' && <><label>City<input required value={city} onChange={e => setCity(e.target.value)} /></label><label>Diet preference<select value={diet} onChange={e => setDiet(e.target.value as Profile['diet'])}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non-vegetarian</option></select></label></>}{error && <p className="inline-error">{error}</p>}<button className="button primary wide" disabled={busy}>{busy ? <LoaderCircle className="spin" size={17} /> : mode === 'login' ? 'Sign in' : 'Create account'} <ArrowRight size={17} /></button></form><p className="auth-switch">{mode === 'login' ? 'New to Twiggy?' : 'Already have an account?'} <Link to={mode === 'login' ? '/register' : '/login'}>{mode === 'login' ? 'Create an account' : 'Sign in'}</Link></p><div className="privacy-note"><ShieldCheck size={15} /> Your details stay private and secure.</div></div></section></main>
}

type Opening = Awaited<ReturnType<typeof api.nextOpening>>

function openingMessage(status: Opening | null, profile: Profile | null) {
  if (!status || !profile) return 'No open restaurants found right now.'
  if (status.open_now) return 'A restaurant just opened. Refreshing…'
  const { city, default_budget: budget } = profile
  const subject = 'Matching restaurants'
  if (!status.next_open_at) {
    return budget == null ? `No opening times available for ${city}.`
      : `No opening times available in ${city} for dishes up to ₹${budget}.`
  }
  const zone = 'Asia/Kolkata'
  const day = new Intl.DateTimeFormat('en-GB', { timeZone: zone })
  const next = new Date(status.next_open_at)
  const when = day.format(next) === day.format(new Date(status.checked_at)) ? 'today' : 'tomorrow'
  const time = next.toLocaleTimeString('en-US', { timeZone: zone, hour: 'numeric', minute: '2-digit', hour12: true })
  return `${subject} in ${city} are closed. Next opening ${when} at ${time} IST.`
}

function Dashboard({ user }: { user: User }) {
  const cache = useMemo(() => account(user.id), [user.id])
  const tracking = useOrder(cache)
  const { logout } = useAuth(); const navigate = useNavigate()
  const [profile, setProfile] = useState<Profile | null>(null); const [cart, setCart] = useState<Cart | null>(null); const [addresses, setAddresses] = useState<Address[]>([]); const [addressBusy, setAddressBusy] = useState(false); const [cartBusy, setCartBusy] = useState(false); const [restaurants, setRestaurants] = useState<Restaurant[]>([]); const [restaurantName, setRestaurantName] = useState(''); const [busy, setBusy] = useState(false); const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [toast, setToast] = useState(''); const [menu, setMenu] = useState<{ restaurant: Restaurant; dishes: Dish[] } | null>(null); const [preview, setPreview] = useState<Preview | null>(null); const [acknowledged, setAcknowledged] = useState(false); const [sidebarOpen, setSidebarOpen] = useState(false)
  const [selectedCity, setSelectedCity] = useState('')
  const [filters, setFilters] = useState<DiscoveryFilters>(DEFAULT_FILTERS)
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [loadingRestaurants, setLoadingRestaurants] = useState(false)
  const cartRef = useRef<HTMLDivElement>(null)
  const activeCity = selectedCity || profile?.city || ''
  const cartCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) || 0

  useEffect(() => {
    const trimmed = filters.query.trim()
    if (!trimmed) {
      setDebouncedQuery('')
      return
    }
    const timer = window.setTimeout(() => setDebouncedQuery(trimmed), 250)
    return () => window.clearTimeout(timer)
  }, [filters.query])

  const latestCart = useRef<Cart | null>(null)
  const cartMutation = useRef(false)
  const applyCart = useCallback((next: Cart) => {
    const previous = latestCart.current
    if (previous?.cart_id && !next.cart_id) return
    if (previous && previous.cart_id === next.cart_id && (previous.cart_version ?? -1) > (next.cart_version ?? -1)) return
    latestCart.current = next
    setCart(next)
  }, [])
  const refreshCartName = useCallback(async (restaurantId: string | null) => {
    if (latestCart.current?.restaurant_id !== restaurantId) return
    if (!restaurantId) { setRestaurantName(''); return }
    const rows = await api.restaurants(new URLSearchParams())
    if (latestCart.current?.restaurant_id === restaurantId) {
      setRestaurantName(rows.find(r => r.id === restaurantId)?.name || restaurantId)
    }
  }, [])
  const refreshCart = useCallback(async () => {
    try {
      const next = await api.cart()
      applyCart(next)
      await refreshCartName(next.restaurant_id)
    } catch (err) { setError((err as Error).message) }
  }, [applyCart, refreshCartName])
  const [availability, setAvailability] = useState<Opening | null>(null)
  const refreshRestaurants = useCallback(async (city?: string, budget?: number | null, activeFilters: DiscoveryFilters = DEFAULT_FILTERS, queryText = '') => {
    const params = new URLSearchParams({ use_profile: 'true' })
    if (city) params.set('city', city)
    const effectiveMaxPrice = activeFilters.maxDishPrice !== null && budget != null
      ? Math.min(activeFilters.maxDishPrice, budget)
      : activeFilters.maxDishPrice ?? budget
    if (effectiveMaxPrice != null) params.set('max_price', String(effectiveMaxPrice))
    if (activeFilters.cuisine) params.set('cuisine', activeFilters.cuisine)
    if (queryText) params.set('q', queryText)
    if (activeFilters.minRating !== null) params.set('min_rating', String(activeFilters.minRating))
    if (activeFilters.priceBand !== null) {
      params.set('min_price_band', String(activeFilters.priceBand))
      params.set('max_price_band', String(activeFilters.priceBand))
    }
    if (activeFilters.vegetarianOnly) params.set('vegetarian', 'true')
    if (activeFilters.jainOnly) params.set('jain_friendly', 'true')
    if (activeFilters.dietMode !== 'all') params.set('diet_mode', activeFilters.dietMode)
    if (activeFilters.spiceBand === 'mild') {
      params.set('min_spice_level', '0')
      params.set('max_spice_level', '1')
    } else if (activeFilters.spiceBand === 'medium') {
      params.set('min_spice_level', '2')
      params.set('max_spice_level', '3')
    } else if (activeFilters.spiceBand === 'hot') {
      params.set('min_spice_level', '4')
      params.set('max_spice_level', '5')
    }

    setAvailability(null)
    setLoadingRestaurants(true)
    try {
      const search = new URLSearchParams(params)
      search.set('is_open', 'true')
      if (activeFilters.sortBy !== 'recommended') search.set('sort_by', activeFilters.sortBy)
      const open = (await api.restaurants(search)).filter(row => row.is_open)
      setRestaurants(open)
      if (!open.length && city) setAvailability(await api.nextOpening(params))
    } catch (err) { setError((err as Error).message) } finally { setLoadingRestaurants(false) }
  }, [])
  useEffect(() => {
    if (!availability || !profile) return
    // Use the server's clock so the browser's local timezone and clock skew don't change the delay.
    const delay = availability.open_now ? 1000 : availability.next_open_at
      ? Date.parse(availability.next_open_at) - Date.parse(availability.checked_at) : null
    if (delay === null || !Number.isFinite(delay)) return
    const timer = window.setTimeout(() => void refreshRestaurants(activeCity || profile.city, profile.default_budget, filters, debouncedQuery), Math.max(1000, delay))
    return () => window.clearTimeout(timer)
  }, [availability, profile, activeCity, filters, debouncedQuery, refreshRestaurants])
  useEffect(() => {
    let alive = true
    ;(async () => {
      setLoading(true)
      try {
        const [p, c, addrList] = await Promise.all([
          api.profile(),
          api.cart(),
          typeof api.addresses === 'function' ? api.addresses().catch(() => []) : Promise.resolve([]),
        ])
        if (!alive) return
        setProfile(p)
        setSelectedCity(p.city)
        applyCart(c)
        setAddresses(addrList)
        if (c.restaurant_id) {
          const rows = await api.restaurants(new URLSearchParams())
          setRestaurantName(rows.find(r => r.id === c.restaurant_id)?.name || c.restaurant_id)
        }
      } catch (err) {
        if (alive) setError((err as Error).message)
      } finally {
        if (alive) setLoading(false)
      }
    })()
    return () => { alive = false }
  }, [applyCart])
  const effectiveFilters = useMemo<DiscoveryFilters>(() => ({
    query: debouncedQuery,
    cuisine: filters.cuisine,
    minRating: filters.minRating,
    priceBand: filters.priceBand,
    maxDishPrice: filters.maxDishPrice,
    vegetarianOnly: filters.vegetarianOnly,
    jainOnly: filters.jainOnly,
    dietMode: filters.dietMode,
    spiceBand: filters.spiceBand,
    sortBy: filters.sortBy,
  }), [debouncedQuery, filters.cuisine, filters.minRating, filters.priceBand, filters.maxDishPrice, filters.vegetarianOnly, filters.jainOnly, filters.dietMode, filters.spiceBand, filters.sortBy])

  useEffect(() => {
    if (!profile) return
    void refreshRestaurants(activeCity || profile.city, profile.default_budget, effectiveFilters, debouncedQuery)
  }, [activeCity, profile, effectiveFilters, debouncedQuery, refreshRestaurants])
  function handleCityChange(nextCity: string) {
    setSelectedCity(nextCity)
    setFilters(DEFAULT_FILTERS)
    setDebouncedQuery('')
  }
  function updateFilters(patch: Partial<DiscoveryFilters>) {
    setFilters(prev => ({ ...prev, ...patch }))
  }
  function resetFilters() {
    setFilters(DEFAULT_FILTERS)
    setDebouncedQuery('')
  }
  const chat = useChat(cache, refreshCart)
  const { messages, traces, conversations, active, draft, setDraft, send: sendMessage } = chat
  const demo = document.body.dataset.assistant === 'offline'
  const view = demo ? [...messages].reverse().find(m => m.demo)?.demo : undefined
  const chatBusy = busy || Boolean(chat.pending) || (demo && !profile)
  useEffect(() => {
    if (!demo || !messages.length) return
    const panel = document.getElementById('chat-scroll')
    const latest = panel?.querySelector<HTMLElement>('.chat-row:last-child')
    if (panel && latest) {
      panel.scrollTop = panel.scrollHeight
      const offset = latest.getBoundingClientRect().top - panel.getBoundingClientRect().top
      if (offset < 0) panel.scrollTop += offset - 8
    }
  }, [demo, messages])
  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(''), 3200)
    return () => window.clearTimeout(timer)
  }, [toast])
  async function modifyCart(action: () => Promise<Cart>, successMessage?: string) {
    if (cartMutation.current) return
    cartMutation.current = true
    setCartBusy(true)
    setError('')
    try {
      const next = await action()
      applyCart(next)
      setPreview(null)
      if (successMessage) setToast(successMessage)
      await refreshCartName(next.restaurant_id)
    } catch (err) {
      if (err instanceof Error && 'code' in err && err.code === 'cart_stale') {
        setPreview(null)
        await refreshCart()
      }
      if (err instanceof Error && 'code' in err && err.code === 'restaurant_closed') {
        await refreshRestaurants(activeCity || profile?.city, profile?.default_budget, effectiveFilters, debouncedQuery)
      }
      setError((err as Error).message)
    } finally {
      cartMutation.current = false
      setCartBusy(false)
    }
  }
  function decrementDish(id: string) {
    const version = cart?.cart_version
    if (version != null) void modifyCart(() => api.decrementCart(id, version))
  }
  async function handleSelectAddress(addressId: number) {
    if (addressBusy || typeof api.updateAddress !== 'function') return
    setAddressBusy(true)
    setError('')
    try {
      const updated = await api.updateAddress(addressId, { is_default: true })
      setAddresses(prev => prev.map(item => ({ ...item, is_default: item.id === updated.id })))
      setPreview(null)
      setToast(`Delivery address set to ${updated.label}`)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setAddressBusy(false)
    }
  }
  async function previewOrder() { setError(''); try { const result = await api.preview(); setPreview(result); setAcknowledged(!result.high_value_acknowledgement_required && Boolean(result.confirmation_id)) } catch (err) { setError((err as Error).message) } }
  async function acceptHighValue() { if (!preview?.acknowledgement_id || busy) return; setBusy(true); try { await api.acknowledge(preview.acknowledgement_id); const result = await api.preview(); setPreview(result); setAcknowledged(Boolean(result.confirmation_id) && !result.high_value_acknowledgement_required) } catch (err) { setError((err as Error).message) } finally { setBusy(false) } }
  async function placeOrder() { if (!preview?.confirmation_id || !acknowledged || busy) return; setBusy(true); try { const result = await api.place(preview.confirmation_id); tracking.placed(result); setPreview(null); await refreshCart() } catch (err) { setError((err as Error).message) } finally { setBusy(false) } }
  const menuRequest = useRef(0)
  async function showMenuById(restaurantId: string) {
    const request = ++menuRequest.current
    setError('')
    try {
      const data = await api.menu(restaurantId)
      if (request !== menuRequest.current) return
      if (data.restaurant.id !== restaurantId || data.dishes.some(d => d.restaurant_id !== restaurantId)) {
        throw new Error('The menu does not match this restaurant. Please reopen it.')
      }
      if (!data.restaurant.is_open) void refreshRestaurants(activeCity || profile?.city, profile?.default_budget, effectiveFilters, debouncedQuery)
      setMenu(data)
    } catch (err) {
      if (request === menuRequest.current) setError((err as Error).message)
    }
  }
  async function showMenu(item: Restaurant) { await showMenuById(item.id) }
  async function addDish(dish: Dish) { await modifyCart(() => api.addCart(dish.id), `Added ${dish.name} to cart`); setMenu(null) }
  if (loading) return <div className="boot-screen"><span className="brand-mark"><Leaf size={20} /></span><LoaderCircle className="spin" size={20} /><span>Setting your table…</span></div>
  return <div className="app-shell"><aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}><div className="sidebar-top"><div className="brand-lockup"><span className="brand-mark"><Leaf size={19} /></span><span>Twiggy<span className="brand-light"> Genie</span></span></div><button className="icon-button mobile-close" onClick={() => setSidebarOpen(false)} aria-label="Close menu"><X size={19} /></button></div><button className="new-chat" disabled={chatBusy} onClick={() => { setSidebarOpen(false); void chat.create() }}><Plus size={17} /> New conversation</button><div className="sidebar-label">RECENT</div><div className="conversation-list">{conversations.map(c => <button key={c.id} className={`conversation-link ${active === c.id ? 'active' : ''}`} disabled={chatBusy} onClick={() => { setSidebarOpen(false); void chat.select(c.id) }}><MessageCircle size={15} /><span>{c.title}</span></button>)}{conversations.length === 0 && <div className="history-empty">Your conversations will appear here.</div>}</div><div className="sidebar-bottom"><Link to="/orders" className="tg-sidebar-orders-link" onClick={() => setSidebarOpen(false)}><Package size={15} /><span>Order history</span><ArrowRight size={14} /></Link><Link to="/profile" className="profile-link"><span className="avatar">{(user?.email || 'G')[0].toUpperCase()}</span><span className="profile-meta"><b>{user?.email || 'Guest'}</b><small>Manage profile</small></span><ArrowRight size={15} /></Link><button className="logout-button" onClick={() => { logout(); navigate('/login') }}><LogOut size={16} /> Sign out</button></div></aside><button className={`scrim ${sidebarOpen ? 'visible' : ''}`} onClick={() => setSidebarOpen(false)} aria-label="Close navigation" />
    <main className="main-area"><TopNav city={activeCity} onCityChange={handleCityChange} searchQuery={filters.query} onSearchChange={query => updateFilters({ query })} restaurants={restaurants} onSelectRestaurant={r => void showMenu(r)} onSelectCuisine={cuisine => updateFilters({ cuisine })} cartCount={cartCount} demo={demo} userEmail={user?.email || ''} onOpenSidebar={() => setSidebarOpen(true)} onScrollToCart={() => cartRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })} /><div className="dashboard-content"><section className="center-column"><div className="chat-scroll" id="chat-scroll">{messages.length === 0 ? <Welcome demo={demo} disabled={chatBusy} city={activeCity} onPrompt={value => { if (!chatBusy) sendMessage(value) }} /> : <div className="chat-thread">{messages.map((m, i) => <div key={i} className={`chat-row ${m.role}`}><span className={`chat-avatar ${m.role}`}>{m.role === 'assistant' ? <Sparkles size={16} /> : (user?.email || 'G')[0].toUpperCase()}</span><div className="chat-bubble"><span className="message-speaker">{m.role === 'assistant' ? (demo ? 'Demo Genie' : 'Genie') : 'You'}</span>{demo && m.demo?.picks.length
        ? <DemoPicks view={m.demo} send={i === messages.length - 1 ? sendMessage : undefined} disabled={chatBusy} />
        : <>
            {m.role === 'assistant' ? <ChatMessageContent content={m.content} /> : <p>{m.content}</p>}
            {m.role === 'assistant' && m.recommendations && m.recommendations.length > 0 && (
              <RecommendationCards
                cards={m.recommendations}
                disabled={chatBusy || cartBusy}
                onOpenMenu={rid => void showMenuById(rid)}
                onAddDish={did => void modifyCart(() => api.addCart(did))}
              />
            )}
          </>}</div></div>)}{chat.pending === "Genie is thinking" && <div className="chat-row assistant"><span className="chat-avatar assistant"><Sparkles size={16} /></span><div className="chat-bubble"><span className="typing"><i /><i /><i /></span><small role="status">{demo ? 'Checking the local simulator…' : 'Genie is thinking'}</small></div></div>}</div>}</div>{traces.length > 0 && (!demo || !chat.pending) && <TraceList traces={demo ? traces.filter((t, i) => t.status === 'error' || traces.findIndex(row => row.tool === t.tool) === i) : traces} />}<div className="composer-wrap">
      {demo && messages.length > 0 && <div className="demo-shortcuts" aria-label="Demo commands">
        {['Find Jain-friendly food', 'Show South Indian restaurants', 'Show my cart', ...(cart?.items.length ? ['Preview order'] : []), ...(view?.order_id ? ['Track my order'] : [])].map(command =>
          <button key={command} disabled={chatBusy} onClick={() => sendMessage(command)}>{command}</button>)}
      </div>}
      {!demo && messages.length > 0 && <div className="demo-shortcuts" aria-label="Quick food prompts">
        {['Show open restaurants', 'Jain-friendly dishes', 'What is in my cart?', ...(cart?.items.length ? ['Preview my order'] : [])].map(command =>
          <button key={command} disabled={chatBusy} onClick={() => sendMessage(command)}>{command}</button>)}
      </div>}
      {chat.pending && chat.pending !== 'Genie is thinking' && <div className="loading-line" role="status"><LoaderCircle className="spin" size={16} />{chat.pending}</div>}
      {chat.error && <div className="error-banner" role="alert"><CircleHelp size={16} />
        {chat.retry && 'Could not start a conversation. '}{chat.error}
        {chat.retry && <button type="button" onClick={chat.retry}>Retry</button>}
        <button onClick={chat.dismiss} aria-label="Dismiss chat error"><X size={15} /></button>
      </div>}
      {error && <div className="error-banner"><CircleHelp size={16} />{error}<button onClick={() => setError('')} aria-label="Dismiss error"><X size={15} /></button></div>}<form className="composer" onSubmit={e => { e.preventDefault(); void sendMessage() }}><textarea disabled={chatBusy} value={draft} onChange={e => setDraft(e.target.value)} placeholder={demo ? 'Find a dish, show my cart or preview order' : 'Tell Genie what you’re craving…'} rows={1} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void sendMessage() } }} aria-label="Message Genie" /><button className="send-button" disabled={!draft.trim() || chatBusy} aria-label="Send message"><Send size={17} /></button></form><div className="composer-caption"><ShieldCheck size={13} /> Genie checks your diet and allergen preferences before adding anything.</div></div><DiscoverySections profile={profile} city={activeCity} restaurants={restaurants} filters={filters} onFiltersChange={updateFilters} onResetFilters={resetFilters} loadingRestaurants={loadingRestaurants} onSelectRestaurant={r => void showMenu(r)} onAskGenie={prompt => { if (!chatBusy) { sendMessage(prompt); document.getElementById('chat-scroll')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) } }} chatDisabled={chatBusy} emptyMessage={openingMessage(availability, profile ? { ...profile, city: activeCity || profile.city } : null)} /></section>
    <div ref={cartRef}><CartPanel chatTracking={view && validId(view.order_id)
      ? <ConversationOrder key={active + ':' + view.order_id} cache={cache} view={view} /> : null}
      trackingNode={(!(view && validId(view.order_id)) || tracking.order || tracking.error)
        ? <TrackingCard trackingState={tracking} label={(view && validId(view.order_id)) || tracking.order ? 'DASHBOARD ORDER' : 'ORDER STATUS'} />
        : null}
      cart={cart} restaurantName={restaurantName} addresses={addresses} addressBusy={addressBusy} cartBusy={cartBusy} error={error}
      onSelectAddress={id => void handleSelectAddress(id)}
      onSet={(id, qty) => void modifyCart(() => api.setCart(id, qty))}
      onDecrement={decrementDish}
      onRemove={id => void modifyCart(() => api.removeCart(id))}
      onPreview={() => void previewOrder()}
      onBrowse={() => document.querySelector('.tg-discovery')?.scrollIntoView({ behavior: 'smooth', block: 'start' })} /></div>
    </div></main>{toast && <div className="tg-toast" role="status" aria-live="polite"><Check size={14} aria-hidden="true" /><span>{toast}</span></div>}{menu && <MenuDialog data={menu} cart={cart} onClose={() => setMenu(null)} onAdd={dish => void addDish(dish)} onSetQuantity={(id, qty) => void modifyCart(() => api.setCart(id, qty))} onDecrement={decrementDish} cartBusy={cartBusy} />} {preview && <ConfirmDialog preview={preview} restaurantName={restaurantName} selectedAddress={addresses.find(a => a.is_default) || addresses[0] || null} acknowledged={acknowledged} busy={busy} onClose={() => setPreview(null)} onAcknowledge={() => void acceptHighValue()} onPlace={() => void placeOrder()} />}</div>
}

function Welcome({ city, onPrompt, demo, disabled }: {
  city: string; onPrompt: (value: string) => void; demo: boolean; disabled: boolean
}) {
  if (demo) return <div className="welcome">
    <span className="welcome-icon"><Sparkles size={20} /></span>
    <span className="eyebrow">Twiggy Demo Genie — Offline Mode</span>
    <h1>What sounds<br /><em>good today?</em></h1>
    <p>Deterministic offline assistant. Search by city, cuisine or dish, then choose a menu or add a dish. All orders are simulated.</p>
    <div className="suggestions">
      {['Find Jain-friendly food', 'Show South Indian restaurants', 'Show my cart', 'Preview order'].map(label =>
        <button key={label} disabled={disabled} onClick={() => onPrompt(label)}>{label}</button>)}
    </div>
  </div>
  return <div className="welcome"><span className="welcome-icon"><Sparkles size={20} /></span><span className="eyebrow">YOUR PERSONAL FOOD FINDER</span><h1>What sounds<br /><em>good today?</em></h1><p>Tell me what you’re in the mood for, and I’ll find something worth looking forward to{city ? ` in ${city}` : ''}.</p><div className="suggestions"><button onClick={() => onPrompt('Find vegetarian food under ₹500')}>🥬 &nbsp;Veg under ₹500</button><button onClick={() => onPrompt('Show me a comforting South Indian meal')}>☀️ &nbsp;South Indian comfort</button><button onClick={() => onPrompt('Find something Jain-friendly nearby')}>🌱 &nbsp;Jain-friendly nearby</button><button onClick={() => onPrompt('Help me choose dinner')}>✨ &nbsp;Surprise me</button></div><div className="welcome-rule"><span />A little inspiration goes a long way<span /></div></div> }

const traceLabels: Record<string, string> = { agent: 'Genie is thinking', search_restaurants: 'Searching restaurants', get_menu: 'Retrieving menu', add_to_cart: 'Updating your cart', view_cart: 'Checking your cart', preview_order: 'Previewing order', place_order: 'Placing order', track_order: 'Tracking order', cancel_order: 'Cancelling order' }
function TraceList({ traces }: { traces: Trace[] }) { return <div className="trace-list" aria-live="polite">{traces.map((trace, i) => <div key={`${trace.tool}-${i}`} className={`trace-chip ${trace.status || 'running'}`}><span className="trace-dot">{trace.status === 'complete' ? <Check size={11} /> : trace.status === 'error' ? <X size={11} /> : <LoaderCircle size={12} className="spin" />}</span>{traceLabels[trace.tool] || 'Working'}{trace.status === 'error' ? ' · needs attention' : trace.status === 'complete' ? ' · done' : '…'}</div>)}</div> }

function ConversationOrder({ cache, view }: { cache: ReturnType<typeof account>; view: DemoView }) {
  const state = useOrder(cache, view)
  return <TrackingCard trackingState={state} label="THIS CONVERSATION" />
}

function ProfilePage() {
  const { user } = useAuth(); const navigate = useNavigate(); const [profile, setProfile] = useState<Profile>({ diet: 'veg', allergens: [], city: '', default_budget: null }); const [allergenText, setAllergenText] = useState(''); const [addresses, setAddresses] = useState<Address[]>([]); const [addressText, setAddressText] = useState(''); const [addressLabel, setAddressLabel] = useState('Home'); const [busy, setBusy] = useState(true); const [saved, setSaved] = useState(false); const [error, setError] = useState('')
  useEffect(() => { void Promise.all([api.profile(), api.addresses()]).then(([p, a]) => { setProfile(p); setAllergenText(p.allergens.join(', ')); setAddresses(a) }).catch(err => setError((err as Error).message)).finally(() => setBusy(false)) }, [])
  async function save(e: React.FormEvent) { e.preventDefault(); setError(''); setSaved(false); try { const next = await api.updateProfile({ ...profile, allergens: allergenText.split(',').map(a => a.trim()).filter(Boolean) }); setProfile(next); setAllergenText(next.allergens.join(', ')); setSaved(true) } catch (err) { setError((err as Error).message) } }
  async function addAddress(e: React.FormEvent) { e.preventDefault(); setError(''); try { const added = await api.addAddress({ label: addressLabel, address_text: addressText, city: profile.city }); setAddresses(prev => [...prev, added]); setAddressText('') } catch (err) { setError((err as Error).message) } }
  async function makeDefault(address: Address) { try { const next = await api.updateAddress(address.id, { is_default: true }); setAddresses(prev => prev.map(item => ({ ...item, is_default: item.id === next.id }))) } catch (err) { setError((err as Error).message) } }
  async function removeAddress(address: Address) { try { await api.deleteAddress(address.id); setAddresses(await api.addresses()) } catch (err) { setError((err as Error).message) } }
  return <main className="profile-page"><header className="profile-top"><button className="back-button" onClick={() => navigate('/')}><ArrowRight size={16} /> Back to Genie</button><div className="brand-lockup"><span className="brand-mark"><Leaf size={19} /></span>Twiggy<span className="brand-light"> Genie</span></div></header><section className="profile-card"><span className="eyebrow">YOUR TABLE, YOUR WAY</span><h1>Food preferences</h1><p className="muted">Genie uses these to make thoughtful recommendations and keep your cart safe.</p><div className="account-strip"><span className="avatar large">{(user?.email || 'G')[0].toUpperCase()}</span><div><b>{user?.email}</b><small>Account profile</small></div></div>{busy ? <div className="loading-line"><LoaderCircle className="spin" size={18} /> Loading preferences</div> : <><form className="form-stack profile-form" onSubmit={save}><label>Diet preference<select value={profile.diet} onChange={e => setProfile({ ...profile, diet: e.target.value as Profile['diet'] })}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non-vegetarian</option></select></label><label>Allergens<input value={allergenText} onChange={e => setAllergenText(e.target.value)} placeholder="Peanut, tree nut (comma separated)" /><small>Aliases like “peanuts” are normalized automatically.</small></label><label>City<input required value={profile.city} onChange={e => setProfile({ ...profile, city: e.target.value })} /></label><label>Default budget <span className="input-affix"><span>₹</span><input type="number" min="0" value={profile.default_budget ?? ''} onChange={e => setProfile({ ...profile, default_budget: e.target.value ? Number(e.target.value) : null })} placeholder="No limit" /></span></label>{error && <p className="inline-error">{error}</p>}{saved && <p className="success-message"><Check size={15} /> Preferences saved</p>}<button className="button primary">Save preferences <ArrowRight size={16} /></button></form><div className="address-section"><div><span className="eyebrow">DELIVERY DETAILS</span><h2>Your addresses</h2><p className="muted">A delivery address is needed before placing an order.</p></div>{addresses.map(address => <article className="address-card" key={address.id}><div className="address-card-copy"><b>{address.label} {address.is_default && <span className="default-tag">DEFAULT</span>}</b><p>{address.address_text}</p><small>{address.city}</small></div><div className="address-actions">{!address.is_default && <button onClick={() => void makeDefault(address)}>Make default</button>}<button className="danger-link" onClick={() => void removeAddress(address)}>Remove</button></div></article>)}<form className="form-stack address-form" onSubmit={addAddress}><label>Label<input value={addressLabel} onChange={e => setAddressLabel(e.target.value)} required /></label><label>Street address<textarea value={addressText} onChange={e => setAddressText(e.target.value)} required minLength={5} placeholder="Flat, street, neighbourhood" /></label><button className="button secondary" disabled={!addressText.trim()}><Plus size={16} /> Add delivery address</button></form></div></>}</section></main>
}

export default App
