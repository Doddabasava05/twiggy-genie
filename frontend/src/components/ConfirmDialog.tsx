import { useEffect } from 'react'
import { Check, Clock3, LoaderCircle, MapPin, ShieldCheck, X } from 'lucide-react'
import type { Address, Preview } from '../types'

function formatExpiry(iso?: string | null): string | null {
  if (!iso) return null
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  return date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true })
}

export function ConfirmDialog({
  preview,
  restaurantName,
  selectedAddress,
  acknowledged,
  busy,
  onClose,
  onAcknowledge,
  onPlace,
}: {
  preview: Preview
  restaurantName: string
  selectedAddress: Address | null
  acknowledged: boolean
  busy: boolean
  onClose: () => void
  onAcknowledge: () => void
  onPlace: () => void
}) {
  const high = preview.high_value_acknowledgement_required
  const expiryLabel = formatExpiry(preview.confirmation_expires_at)

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div className="modal-backdrop" onMouseDown={e => e.target === e.currentTarget && onClose()}>
      <section className="confirm-modal tg-confirm-modal" role="dialog" aria-modal="true" aria-label="Order preview and confirmation">
        <header>
          <div>
            <span className="eyebrow">FINAL CHECK · PREVIEW ONLY (NOT PLACED YET)</span>
            <h2>Everything look right?</h2>
            <p>
              {restaurantName || 'Your restaurant'} · {preview.items.length}{' '}
              {preview.items.length === 1 ? 'item' : 'items'}
            </p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close preview">
            <X size={19} />
          </button>
        </header>

        {selectedAddress && !preview.is_fallback_address && (
          <div className="tg-preview-address">
            <MapPin size={14} aria-hidden="true" />
            <div>
              <b>Delivering to {selectedAddress.label}</b>
              <small>{selectedAddress.address_text}, {selectedAddress.city}</small>
            </div>
          </div>
        )}

        <div className="preview-items">
          {preview.items.map(item => (
            <div key={item.dish_id}>
              <span>
                <b>{item.quantity}×</b> {item.dish_name}
                <small className="tg-preview-unit"> · ₹{item.unit_price} each</small>
              </span>
              <strong>₹{item.line_total}</strong>
            </div>
          ))}
        </div>

        <div className="preview-totals">
          <div>
            <span>Item subtotal</span>
            <b>₹{preview.total}</b>
          </div>
          <div>
            <span>Delivery & taxes</span>
            <b>Not charged in simulator</b>
          </div>
          <div>
            <span>Total</span>
            <b>₹{preview.total}</b>
          </div>
          <div>
            <span>
              <Clock3 size={15} aria-hidden="true" /> Estimated delivery
            </span>
            <b>
              ~{preview.estimated_eta_minutes} min{preview.eta_is_fallback ? ' · estimate' : ''}
            </b>
          </div>
          {expiryLabel && (
            <div>
              <span>Preview valid until</span>
              <b>{expiryLabel}</b>
            </div>
          )}
        </div>

        {preview.is_fallback_address && (
          <div className="fallback-note">
            Using a city-centre delivery estimate. Add an address for a more accurate delivery estimate.
          </div>
        )}

        {high && (
          <div className="high-value" role="alert">
            <span aria-hidden="true">!</span>
            <div>
              <b>High-value order</b>
              <p>{preview.high_value_warning || 'This order is over ₹2,000. Please acknowledge to continue.'}</p>
            </div>
          </div>
        )}

        {high && !acknowledged ? (
          <button type="button" className="button primary wide" disabled={busy} onClick={onAcknowledge}>
            {busy ? <LoaderCircle className="spin" size={17} /> : <Check size={17} />} I understand — continue to final review
          </button>
        ) : (
          <button
            type="button"
            className="button primary wide"
            disabled={busy || !preview.confirmation_id}
            onClick={onPlace}
          >
            {busy ? <LoaderCircle className="spin" size={17} /> : <ShieldCheck size={17} />} Confirm and place order
          </button>
        )}

        <button type="button" className="button quiet wide" onClick={onClose}>
          Not yet
        </button>
        <p className="confirm-caption">
          This is your explicit confirmation. The order is placed only after you choose this button.
        </p>
      </section>
    </div>
  )
}
