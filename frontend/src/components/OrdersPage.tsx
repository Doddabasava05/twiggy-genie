import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, CheckCircle2, Clock3, Leaf, LoaderCircle, MapPin, Package, RefreshCw, ShieldAlert, XCircle } from 'lucide-react'
import { api } from '../api'
import type { Order } from '../types'

const STATUS_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const
const ACTIVE_STATUSES = new Set(['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY'])
const FILTER_OPTIONS = [
  { value: '', label: 'All' },
  { value: 'PLACED', label: 'Placed' },
  { value: 'ACCEPTED', label: 'Confirmed' },
  { value: 'PREPARING', label: 'Preparing' },
  { value: 'OUT_FOR_DELIVERY', label: 'Out for delivery' },
  { value: 'DELIVERED', label: 'Delivered' },
  { value: 'CANCELLED', label: 'Cancelled' },
] as const

function displayStatus(status: string): string {
  switch (status) {
    case 'PLACED': return 'Placed'
    case 'ACCEPTED': return 'Confirmed'
    case 'PREPARING': return 'Preparing'
    case 'OUT_FOR_DELIVERY': return 'Out for delivery'
    case 'DELIVERED': return 'Delivered'
    case 'CANCELLED': return 'Cancelled'
    default: return status.replaceAll('_', ' ')
  }
}

function formatDateTime(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  })
}

export function OrdersPage() {
  const navigate = useNavigate()
  const [orders, setOrders] = useState<Order[]>([])
  const [statusFilter, setStatusFilter] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<Order | null>(null)
  const [loadingList, setLoadingList] = useState(true)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [error, setError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [confirmCancelId, setConfirmCancelId] = useState<string | null>(null)
  const [cancelling, setCancelling] = useState(false)
  const [cancelNotice, setCancelNotice] = useState('')

  const pollInFlight = useRef(false)
  const detailRequestSeq = useRef(0)

  const loadOrders = useCallback(async (filter = statusFilter) => {
    setLoadingList(true)
    setError('')
    try {
      const rows = await api.orders(filter || undefined)
      setOrders(rows)
      setSelectedId(prev => (prev && rows.some(r => r.id === prev) ? prev : rows[0]?.id ?? null))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoadingList(false)
    }
  }, [statusFilter])

  useEffect(() => {
    void loadOrders(statusFilter)
  }, [statusFilter, loadOrders])

  const loadDetail = useCallback(async (orderId: string, silent = false) => {
    if (pollInFlight.current) return
    pollInFlight.current = true
    const seq = ++detailRequestSeq.current
    if (!silent) {
      setLoadingDetail(true)
      setDetailError('')
    }
    try {
      const fresh = await api.order(orderId)
      if (seq !== detailRequestSeq.current) return
      setDetail(fresh)
      setDetailError('')
      setOrders(prev => prev.map(item => (item.id === fresh.id ? fresh : item)))
    } catch (err) {
      if (seq === detailRequestSeq.current) {
        setDetailError((err as Error).message)
      }
    } finally {
      pollInFlight.current = false
      if (!silent && seq === detailRequestSeq.current) {
        setLoadingDetail(false)
      }
    }
  }, [])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
      return
    }
    setConfirmCancelId(null)
    setCancelNotice('')
    void loadDetail(selectedId, false)
  }, [selectedId, loadDetail])

  // Controlled polling only while viewing an active (non-terminal) order; stops on unmount or terminal state.
  useEffect(() => {
    if (!detail || !ACTIVE_STATUSES.has(detail.status)) return
    const timer = window.setInterval(() => {
      void loadDetail(detail.id, true)
    }, 10000)
    return () => window.clearInterval(timer)
  }, [detail, loadDetail])

  async function handleConfirmCancel(orderId: string) {
    if (cancelling) return
    setCancelling(true)
    setDetailError('')
    setCancelNotice('')
    try {
      const updated = await api.cancel(orderId)
      setDetail(updated)
      setConfirmCancelId(null)
      setCancelNotice(`Order #${updated.id.slice(0, 8)} status is now ${displayStatus(updated.status)}.`)
      await loadOrders(statusFilter)
    } catch (err) {
      setDetailError((err as Error).message)
    } finally {
      setCancelling(false)
    }
  }

  const activeOrder = detail && detail.id === selectedId
    ? detail
    : orders.find(o => o.id === selectedId) || null

  const eventsByStatus = new Map<string, string>(
    (activeOrder?.status_events || []).map(ev => [ev.status, formatDateTime(ev.occurred_at)]),
  )

  return (
    <main className="profile-page tg-orders-page">
      <header className="profile-top tg-orders-top">
        <button type="button" className="back-button" onClick={() => navigate('/')}>
          <ArrowRight size={16} aria-hidden="true" /> Back to Genie
        </button>
        <div className="brand-lockup">
          <span className="brand-mark"><Leaf size={19} /></span>
          Twiggy<span className="brand-light"> Genie</span>
        </div>
      </header>

      <section className="tg-orders-shell">
        <div className="tg-orders-header">
          <div>
            <span className="eyebrow">SIMULATED ORDER TRACKING & HISTORY</span>
            <h1>Your orders</h1>
            <p className="muted">
              Only orders belonging to your account are shown. Status updates reflect backend simulator state.
            </p>
          </div>
          <button
            type="button"
            className="button secondary"
            disabled={loadingList}
            onClick={() => void loadOrders(statusFilter)}
          >
            <RefreshCw size={14} className={loadingList ? 'spin' : ''} aria-hidden="true" /> Refresh
          </button>
        </div>

        <div className="tg-orders-filters" role="tablist" aria-label="Filter orders by status">
          {FILTER_OPTIONS.map(opt => (
            <button
              key={opt.value || 'all'}
              type="button"
              role="tab"
              aria-selected={statusFilter === opt.value}
              className={`tg-filter-chip ${statusFilter === opt.value ? 'active' : ''}`}
              onClick={() => setStatusFilter(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {error && (
          <div className="error-banner" role="alert">
            <ShieldAlert size={16} aria-hidden="true" />
            <span>{error}</span>
            <button type="button" onClick={() => void loadOrders(statusFilter)}>Retry</button>
          </div>
        )}

        {loadingList ? (
          <div className="tg-orders-loading" role="status">
            <LoaderCircle className="spin" size={18} /> Loading your order history…
          </div>
        ) : orders.length === 0 ? (
          <div className="tg-orders-empty">
            <Package size={28} aria-hidden="true" />
            <h2>{statusFilter ? `No ${displayStatus(statusFilter).toLowerCase()} orders` : 'No orders yet'}</h2>
            <p className="muted">
              {statusFilter
                ? 'Try selecting another status filter to view your other orders.'
                : 'When you confirm an order from your cart or chat, it will appear here.'}
            </p>
            {statusFilter ? (
              <button type="button" className="button secondary" onClick={() => setStatusFilter('')}>
                Show all orders
              </button>
            ) : (
              <button type="button" className="button primary" onClick={() => navigate('/')}>
                Explore restaurants <ArrowRight size={15} />
              </button>
            )}
          </div>
        ) : (
          <div className="tg-orders-grid">
            <div className="tg-orders-list" role="list" aria-label="Order history list">
              {orders.map(order => {
                const isSelected = order.id === selectedId
                const itemCount = order.items.reduce((sum, item) => sum + item.quantity, 0)
                return (
                  <button
                    key={order.id}
                    type="button"
                    className={`tg-order-card ${isSelected ? 'selected' : ''}`}
                    onClick={() => setSelectedId(order.id)}
                    aria-current={isSelected ? 'true' : undefined}
                  >
                    <div className="tg-order-card-top">
                      <div>
                        <b>{order.restaurant_name || order.restaurant_id || 'Restaurant'}</b>
                        <small>Order #{order.id.slice(0, 8)} {order.created_at ? `· ${formatDateTime(order.created_at)}` : ''}</small>
                      </div>
                      <span className={`tg-order-status-pill ${order.status.toLowerCase()}`}>
                        {displayStatus(order.status)}
                      </span>
                    </div>
                    <p className="tg-order-card-items">
                      {order.items.map(i => `${i.quantity}× ${i.dish_name}`).join(', ') || `${itemCount} items`}
                    </p>
                    <div className="tg-order-card-foot">
                      <span>{order.address_snapshot?.label || (order.is_fallback_address ? 'City-centre estimate' : 'Saved address')}</span>
                      <strong>₹{order.total}</strong>
                    </div>
                  </button>
                )
              })}
            </div>

            {activeOrder && (
              <section className="tg-order-detail" aria-label={`Order ${activeOrder.id} details`}>
                <div className="tg-detail-head">
                  <div>
                    <span className="eyebrow">SIMULATED ORDER DETAILS</span>
                    <h2>{activeOrder.restaurant_name || activeOrder.restaurant_id || 'Order summary'}</h2>
                    <small>Order #{activeOrder.id.slice(0, 8)} {activeOrder.created_at ? `· Placed ${formatDateTime(activeOrder.created_at)}` : ''}</small>
                  </div>
                  <button
                    type="button"
                    className="icon-button"
                    disabled={loadingDetail}
                    onClick={() => void loadDetail(activeOrder.id, false)}
                    aria-label="Refresh order details"
                  >
                    <RefreshCw size={15} className={loadingDetail ? 'spin' : ''} />
                  </button>
                </div>

                {detailError && (
                  <div className="error-banner" role="alert">
                    <ShieldAlert size={15} aria-hidden="true" />
                    <span>{detailError}</span>
                    <button type="button" onClick={() => void loadDetail(activeOrder.id, false)}>Retry</button>
                  </div>
                )}

                {cancelNotice && (
                  <div className="success-message tg-cancel-notice" role="status">
                    <CheckCircle2 size={15} aria-hidden="true" />
                    <span>{cancelNotice}</span>
                  </div>
                )}

                <div className="tg-detail-status-banner">
                  <div>
                    <small>CURRENT SIMULATED STATUS</small>
                    <strong>{displayStatus(activeOrder.status)}</strong>
                  </div>
                  {activeOrder.eta_minutes !== null && ACTIVE_STATUSES.has(activeOrder.status) && (
                    <span className="tg-tracking-eta">
                      <Clock3 size={12} aria-hidden="true" /> ~{activeOrder.eta_minutes} min{activeOrder.eta_is_fallback ? ' estimate' : ''}
                    </span>
                  )}
                </div>

                {activeOrder.address_snapshot && (
                  <div className="tg-detail-address">
                    <MapPin size={14} aria-hidden="true" />
                    <div>
                      <b>{activeOrder.address_snapshot.label || 'Delivery address'}</b>
                      <small>
                        {activeOrder.address_snapshot.address_text
                          ? `${activeOrder.address_snapshot.address_text}, ${activeOrder.address_snapshot.city || ''}`
                          : activeOrder.address_snapshot.city || 'City-centre estimate'}
                      </small>
                    </div>
                  </div>
                )}

                <div className="tg-detail-section">
                  <span className="eyebrow">STATUS TIMELINE</span>
                  {activeOrder.status === 'CANCELLED' ? (
                    <div className="tg-timeline-cancelled">
                      <XCircle size={15} aria-hidden="true" />
                      <div>
                        <b>Cancelled</b>
                        {eventsByStatus.get('CANCELLED') && <small> · {eventsByStatus.get('CANCELLED')}</small>}
                      </div>
                    </div>
                  ) : (
                    <div className="timeline tg-detail-timeline">
                      {STATUS_STEPS.map((step, i) => {
                        const currentIdx = STATUS_STEPS.indexOf(activeOrder.status as typeof STATUS_STEPS[number])
                        const occurredAt = eventsByStatus.get(step)
                        const done = Boolean(occurredAt) || i <= currentIdx
                        return (
                          <div
                            key={step}
                            className={`timeline-step ${done ? 'done' : ''} ${i === currentIdx ? 'current' : ''}`}
                          >
                            <i />
                            <span>{displayStatus(step)}</span>
                            <span className="tg-step-time">{occurredAt || (i === currentIdx ? 'Current' : 'Pending')}</span>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>

                <div className="tg-detail-section">
                  <span className="eyebrow">ORDERED ITEMS</span>
                  <div className="tg-detail-items">
                    {activeOrder.items.map((item, idx) => (
                      <div className="tg-detail-item-row" key={`${item.dish_id || item.dish_name}-${idx}`}>
                        <span>
                          <b>{item.quantity}×</b> {item.dish_name}
                          <small> · ₹{item.unit_price} each</small>
                        </span>
                        <strong>₹{item.line_total}</strong>
                      </div>
                    ))}
                  </div>
                  <div className="tg-detail-total">
                    <span>Total</span>
                    <strong>₹{activeOrder.total}</strong>
                  </div>
                </div>

                {['PLACED', 'ACCEPTED'].includes(activeOrder.status) && (
                  <div className="tg-detail-cancel-box">
                    {confirmCancelId === activeOrder.id ? (
                      <div className="tg-cancel-confirm" role="alert">
                        <p>Cancel order #{activeOrder.id.slice(0, 8)}? This cannot be undone.</p>
                        <div className="tg-cancel-confirm-actions">
                          <button
                            type="button"
                            className="button primary tg-danger-btn"
                            disabled={cancelling}
                            onClick={() => void handleConfirmCancel(activeOrder.id)}
                          >
                            {cancelling ? 'Cancelling…' : 'Confirm cancellation'}
                          </button>
                          <button
                            type="button"
                            className="button quiet"
                            disabled={cancelling}
                            onClick={() => setConfirmCancelId(null)}
                          >
                            Keep order
                          </button>
                        </div>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="button secondary tg-cancel-trigger"
                        onClick={() => setConfirmCancelId(activeOrder.id)}
                      >
                        Cancel order
                      </button>
                    )}
                  </div>
                )}
              </section>
            )}
          </div>
        )}
      </section>
    </main>
  )
}
