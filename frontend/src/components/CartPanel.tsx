import { ArrowRight, Clock3, MapPin, ShieldCheck, ShoppingBag, Utensils, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Address, Cart } from '../types'

export function CartPanel({
  chatTracking,
  trackingNode,
  cart,
  restaurantName,
  addresses,
  addressBusy,
  cartBusy,
  error,
  onSelectAddress,
  onSet,
  onRemove,
  onPreview,
  onBrowse,
}: {
  chatTracking: React.ReactNode
  trackingNode: React.ReactNode
  cart: Cart | null
  restaurantName: string
  addresses: Address[]
  addressBusy: boolean
  cartBusy: boolean
  error: string
  onSelectAddress: (addressId: number) => void
  onSet: (id: string, qty: number) => void
  onRemove: (id: string) => void
  onPreview: () => void
  onBrowse: () => void
}) {
  const itemCount = cart?.items.reduce((sum, item) => sum + item.quantity, 0) || 0
  const selectedAddress = addresses.find(a => a.is_default) || addresses[0] || null

  // Detect repeated dish names in cart so identical-name different-ID items stay clearly distinguishable
  const nameCounts = new Map<string, number>()
  for (const line of cart?.items || []) {
    nameCounts.set(line.dish_name, (nameCounts.get(line.dish_name) || 0) + 1)
  }

  return (
    <aside className="cart-panel tg-cart-panel" aria-label="Shopping cart">
      <div className="cart-panel-header">
        <div>
          <span className="eyebrow">ACCOUNT CART</span>
          <h2>
            Cart <span className="cart-count">{itemCount}</span>
          </h2>
        </div>
        <span className="cart-bag">
          <ShoppingBag size={18} aria-hidden="true" />
        </span>
      </div>

      {/* Delivery address selector */}
      <div className="tg-cart-address">
        <div className="tg-cart-address-head">
          <span>
            <MapPin size={13} aria-hidden="true" /> Delivery address
          </span>
          <Link to="/profile" className="tg-link-button">
            Manage
          </Link>
        </div>
        {addresses.length > 0 ? (
          <select
            aria-label="Select delivery address"
            className="tg-address-select"
            disabled={addressBusy}
            value={selectedAddress?.id ?? ''}
            onChange={e => onSelectAddress(Number(e.target.value))}
          >
            {addresses.map(addr => (
              <option key={addr.id} value={addr.id}>
                {addr.label} — {addr.address_text} ({addr.city})
              </option>
            ))}
          </select>
        ) : (
          <p className="tg-address-empty">
            No saved address yet. <Link to="/profile">Add one in Manage profile</Link> before checkout.
          </p>
        )}
      </div>

      {cart?.items.length ? (
        <>
          <div className="cart-restaurant">
            <span className="restaurant-pin" aria-hidden="true">⌖</span>
            <div>
              <small>FROM</small>
              <b>{restaurantName || 'Selected restaurant'}</b>
            </div>
          </div>

          <div className="cart-items">
            {cart.items.map(item => {
              const duplicateName = (nameCounts.get(item.dish_name) || 0) > 1
              return (
                <div className="cart-line" key={item.dish_id}>
                  <div className="line-top">
                    <div>
                      <b>
                        {item.dish_name}
                        {duplicateName && <span className="tg-cart-dish-id"> #{item.dish_id}</span>}
                      </b>
                      <small>₹{item.unit_price} each</small>
                    </div>
                    <button
                      type="button"
                      className="remove-item"
                      disabled={cartBusy}
                      onClick={() => onRemove(item.dish_id)}
                      aria-label={`Remove ${item.dish_name}`}
                    >
                      <X size={14} />
                    </button>
                  </div>

                  <div className="line-bottom">
                    <div className="quantity-control">
                      <button
                        type="button"
                        disabled={cartBusy}
                        onClick={() => (item.quantity > 1 ? onSet(item.dish_id, item.quantity - 1) : onRemove(item.dish_id))}
                        aria-label={`Decrease ${item.dish_name} quantity`}
                      >
                        −
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        type="button"
                        disabled={cartBusy}
                        onClick={() => onSet(item.dish_id, item.quantity + 1)}
                        aria-label={`Increase ${item.dish_name} quantity`}
                      >
                        +
                      </button>
                    </div>
                    <b>₹{item.line_total}</b>
                  </div>
                </div>
              )
            })}
          </div>

          <div className="cart-summary tg-itemized-bill" aria-label="Itemized bill">
            <div>
              <span>Item subtotal ({itemCount} {itemCount === 1 ? 'item' : 'items'})</span>
              <b>₹{cart.total}</b>
            </div>
            <div className="eta-line">
              <span>Delivery & taxes</span>
              <b>Not charged in simulator</b>
            </div>
            <div className="eta-line">
              <span>
                <Clock3 size={14} aria-hidden="true" /> Estimated delivery
              </span>
              <b>Shown at preview</b>
            </div>
            <div className="tg-bill-total">
              <span>Total</span>
              <strong>₹{cart.total}</strong>
            </div>
          </div>

          {!cart.is_valid && <div className="cart-warning">{cart.violations.join(' · ')}</div>}

          <button
            type="button"
            className="button primary wide checkout"
            disabled={!cart.is_valid || cartBusy}
            onClick={onPreview}
          >
            Preview order <ArrowRight size={17} />
          </button>
          <p className="cart-note">
            <ShieldCheck size={13} aria-hidden="true" /> You’ll review the full order before placing it.
          </p>
        </>
      ) : (
        <div className="cart-empty">
          <div className="empty-bowl" aria-hidden="true">🥣</div>
          <h3>Your cart is empty</h3>
          <p>Choose a dish from chat or a menu to start your order.</p>
          <button type="button" className="button quiet tg-continue-btn" onClick={onBrowse}>
            <Utensils size={14} aria-hidden="true" /> Explore restaurants
          </button>
        </div>
      )}

      {chatTracking}
      {trackingNode}

      <div className="cart-panel-foot">
        <span className="secure-mark">
          <ShieldCheck size={14} aria-hidden="true" />
        </span>
        Secure checkout · Your preferences protected
      </div>
      {error && (
        <span className="sr-only" role="status">
          {error}
        </span>
      )}
    </aside>
  )
}
