import { Link } from 'react-router-dom'
import { Clock3 } from 'lucide-react'
import type { useOrder } from '../useOrder'

const ORDER_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const

function statusLabel(status: string): string {
  if (status === 'ACCEPTED') return 'CONFIRMED'
  return status.replaceAll('_', ' ')
}

function formatEventTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true })
}

export function TrackingCard({
  trackingState,
  label,
}: {
  trackingState: ReturnType<typeof useOrder>
  label: string
}) {
  const { order: tracking, refresh: loadOrder, pending, cancel: onCancel } = trackingState
  const loadingOrder = Boolean(pending)
  const eventTimes = new Map<string, string>(
    (tracking?.status_events || []).map(ev => [ev.status, formatEventTime(ev.occurred_at)]),
  )

  return (
    <>
      <div className="panel-divider" />
      <div className="tracking-card">
        <div className="tracking-head">
          <div>
            <span className="eyebrow">{label} · SIMULATED</span>
            <h3>Order tracking</h3>
            {tracking && <small>#{tracking.id.slice(0, 8)}{tracking.restaurant_name ? ` · ${tracking.restaurant_name}` : ''}</small>}
          </div>
          <div className="tg-tracking-head-actions">
            <Link to="/orders" className="tg-link-button">
              History
            </Link>
            <button
              type="button"
              className="icon-button small"
              onClick={() => void loadOrder()}
              aria-label="Refresh order"
              disabled={loadingOrder || (!tracking && !trackingState.error)}
            >
              <span className={loadingOrder ? 'spin-wrap' : ''}>↻</span>
            </button>
          </div>
        </div>

        {trackingState.error && (
          <p role="alert" className="inline-error">
            {trackingState.error}
          </p>
        )}

        {tracking ? (
          <>
            <div className="tracking-current">
              {tracking.status !== 'CANCELLED' && <span className="tracking-pulse" />}
              <div>
                <small>SIMULATED STATUS</small>
                <b>{tracking.status.replaceAll('_', ' ')}</b>
              </div>
              {tracking.eta_minutes !== null && tracking.status !== 'CANCELLED' && tracking.status !== 'DELIVERED' && (
                <span className="tg-tracking-eta">
                  <Clock3 size={11} aria-hidden="true" /> ~{tracking.eta_minutes} min
                </span>
              )}
            </div>

            <div className="timeline">
              {tracking.status !== 'CANCELLED' &&
                ORDER_STEPS.map((status, i) => {
                  const current = ORDER_STEPS.indexOf(tracking.status as typeof ORDER_STEPS[number])
                  const time = eventTimes.get(status)
                  return (
                    <div
                      key={status}
                      className={`timeline-step ${i <= current ? 'done' : ''} ${i === current ? 'current' : ''}`}
                    >
                      <i />
                      {statusLabel(status)}
                      {time ? <span>{time}</span> : i === current ? <span>Current</span> : null}
                    </div>
                  )
                })}
              {tracking.status === 'CANCELLED' && (
                <div className="cancelled-status">This order was cancelled.</div>
              )}
            </div>

            <div className="tracking-total">
              <span>Order total</span>
              <b>₹{tracking.total}</b>
            </div>

            {['PLACED', 'ACCEPTED'].includes(tracking.status) && (
              <button
                type="button"
                className="cancel-order"
                disabled={loadingOrder || (!tracking && !trackingState.error)}
                onClick={onCancel}
              >
                {pending === 'cancel' ? 'Cancelling…' : 'Cancel order'}
              </button>
            )}
          </>
        ) : (
          <div className="tracking-empty">
            <span>—</span>
            <p>{loadingOrder ? 'Checking order status…' : 'Place an order to follow its progress.'}</p>
          </div>
        )}
      </div>
    </>
  )
}
