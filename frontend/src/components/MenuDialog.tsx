import { groupOptions, allergenText, dietaryText } from './menuOptions'
import { useEffect, useMemo, useState } from 'react'
import { Clock3, Flame, Leaf, Minus, Plus, Search, ShieldAlert, Sparkles, Star, X } from 'lucide-react'
import type { Cart, Dish, Restaurant } from '../types'
import { getCuisineMeta, priceBandLabel } from './cuisineMeta'

type VegFilter = 'all' | 'veg' | 'egg' | 'nonveg'
type SpiceFilter = 'all' | 'mild' | 'medium' | 'hot'

function vegBadgeLabel(vegType: string): string {
  if (vegType === 'veg') return 'Veg'
  if (vegType === 'egg') return 'Egg'
  return 'Non-veg'
}

function spiceLabel(level?: number): string | null {
  if (level === undefined || level === null) return null
  if (level === 0) return 'No spice'
  if (level === 1) return 'Mild'
  if (level <= 3) return `Medium (${level}/5)`
  return `Spicy (${level}/5)`
}

export function MenuDialog({
  data,
  loading = false,
  cart,
  onClose,
  onAdd,
  onSetQuantity,
  onDecrement,
  cartBusy = false,
}: {
  data: { restaurant: Restaurant; dishes: Dish[] }
  loading?: boolean
  cart: Cart | null
  onClose: () => void
  onAdd: (dish: Dish) => void
  onSetQuantity?: (dishId: string, quantity: number) => void
  onDecrement?: (dishId: string) => void
  cartBusy?: boolean
}) {
  const [dishQuery, setDishQuery] = useState('')
  const [vegFilter, setVegFilter] = useState<VegFilter>('all')
  const [jainOnly, setJainOnly] = useState(false)
  const [spiceFilter, setSpiceFilter] = useState<SpiceFilter>('all')

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  const restaurant = data.restaurant
  const meta = getCuisineMeta(restaurant.cuisine)

  const uniqueDishes = useMemo(() => groupOptions(data.dishes)
    .flatMap(group => group.options.map(option => option.item)), [data.dishes])

  const counts = useMemo(() => ({
    all: uniqueDishes.length,
    veg: uniqueDishes.filter(d => d.veg_type === 'veg').length,
    egg: uniqueDishes.filter(d => d.veg_type === 'egg').length,
    nonveg: uniqueDishes.filter(d => d.veg_type === 'nonveg').length,
    jain: uniqueDishes.filter(d => d.jain_friendly).length,
  }), [uniqueDishes])

  const filteredDishes = useMemo(() => {
    const q = dishQuery.trim().toLowerCase()
    return uniqueDishes.filter(d => {
      if (vegFilter !== 'all' && d.veg_type !== vegFilter) return false
      if (jainOnly && !d.jain_friendly) return false
      if (spiceFilter !== 'all') {
        const lvl = d.spice_level ?? 0
        if (spiceFilter === 'mild' && lvl > 1) return false
        if (spiceFilter === 'medium' && (lvl < 2 || lvl > 3)) return false
        if (spiceFilter === 'hot' && lvl < 4) return false
      }
      if (q && !d.name.toLowerCase().includes(q) && !d.allergens.some(a => a.toLowerCase().includes(q))) {
        return false
      }
      return true
    })
  }, [uniqueDishes, dishQuery, vegFilter, jainOnly, spiceFilter])

  const groupedDishes = useMemo(() => groupOptions(filteredDishes), [filteredDishes])

  const cartQtyByDishId = useMemo(() => {
    const map = new Map<string, number>()
    for (const line of cart?.items || []) {
      map.set(line.dish_id, line.quantity)
    }
    return map
  }, [cart])

  const hasActiveFilters = Boolean(dishQuery.trim() || vegFilter !== 'all' || jainOnly || spiceFilter !== 'all')

  function resetMenuFilters() {
    setDishQuery('')
    setVegFilter('all')
    setJainOnly(false)
    setSpiceFilter('all')
  }

  function renderAction(dish: Dish, isMultiOption: boolean) {
    const qty = cartQtyByDishId.get(dish.id) || 0
    if (qty > 0 && onSetQuantity && onDecrement) {
      return (
        <div className="quantity-control tg-menu-qty" aria-label={`${dish.name} quantity in cart`}>
          <button
            type="button"
            disabled={cartBusy || !restaurant.is_open}
            onClick={() => onDecrement(dish.id)}
            aria-label={`Decrease ${dish.name} (${dish.id}) quantity`}
          >
            <Minus size={12} />
          </button>
          <span>{qty}</span>
          <button
            type="button"
            disabled={cartBusy || !restaurant.is_open}
            onClick={() => onSetQuantity(dish.id, qty + 1)}
            aria-label={`Increase ${dish.name} (${dish.id}) quantity`}
          >
            <Plus size={12} />
          </button>
        </div>
      )
    }
    const label = isMultiOption
      ? `Add ${dish.name} — ₹${dish.price} (${dish.id})`
      : `Add ${dish.name}`
    return (
      <button
        type="button"
        className="add-dish tg-add-btn"
        disabled={!restaurant.is_open}
        onClick={() => onAdd(dish)}
        aria-label={label}
      >
        <Plus size={15} aria-hidden="true" />
        <span>Add</span>
      </button>
    )
  }

  return (
    <div className="modal-backdrop" onMouseDown={e => e.target === e.currentTarget && onClose()}>
      <section className="menu-modal tg-menu-modal" role="dialog" aria-modal="true" aria-label={`${restaurant.name} menu`}>
        <header className="tg-menu-hero" style={{ background: meta.bg }}>
          <div className="tg-menu-hero-top">
            <span className="tg-menu-emoji" aria-hidden="true">{meta.emoji}</span>
            <button type="button" className="icon-button tg-menu-close" onClick={onClose} aria-label="Close menu">
              <X size={19} />
            </button>
          </div>

          <div className="tg-menu-hero-body">
            <div className="tg-menu-title-row">
              <div>
                <span className="eyebrow">THE MENU · {restaurant.cuisine.toUpperCase()}</span>
                <h2>{restaurant.name}</h2>
              </div>
              <span className="tg-menu-rating">
                <Star size={13} fill="currentColor" aria-hidden="true" />
                {restaurant.rating.toFixed(1)}
              </span>
            </div>

            <div className="tg-menu-meta-row">
              <span>{restaurant.cuisine}</span>
              <span aria-hidden="true">·</span>
              <span>{priceBandLabel(restaurant.price_band)}</span>
              {restaurant.open_hours && (
                <>
                  <span aria-hidden="true">·</span>
                  <span>Hours {restaurant.open_hours}</span>
                </>
              )}
              <span aria-hidden="true">·</span>
              <span>
                <Clock3 size={12} aria-hidden="true" />{' '}
                {restaurant.eta_is_fallback ? '~' : ''}{restaurant.estimated_eta_minutes} min estimated
              </span>
              <span className={`tg-status-pill ${restaurant.is_open ? 'open' : 'closed'}`}>
                <span className={restaurant.is_open ? 'status-open' : 'status-closed'} />
                {restaurant.is_open ? 'Open now' : 'Closed'}
              </span>
            </div>

            {restaurant.description && (
              <p className="tg-menu-desc">{restaurant.description}</p>
            )}
          </div>
        </header>

        {!restaurant.is_open && (
          <div className="tg-menu-closed-banner" role="status">
            Closed now. You can browse this menu, but ordering is unavailable.
          </div>
        )}

        <div className="tg-menu-controls">
          <div className="tg-menu-search">
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              value={dishQuery}
              onChange={e => setDishQuery(e.target.value)}
              placeholder="Search dishes or allergens…"
              aria-label="Search within menu"
            />
            {dishQuery && (
              <button type="button" onClick={() => setDishQuery('')} aria-label="Clear menu search">
                <X size={12} />
              </button>
            )}
          </div>

          <div className="tg-menu-tabs" role="tablist" aria-label="Menu categories">
            {([
              { id: 'all', label: `All (${counts.all})` },
              { id: 'veg', label: `Veg (${counts.veg})` },
              { id: 'egg', label: `Egg (${counts.egg})` },
              { id: 'nonveg', label: `Non-veg (${counts.nonveg})` },
            ] as const).map(tab => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={vegFilter === tab.id}
                className={`tg-filter-chip ${vegFilter === tab.id ? 'active' : ''}`}
                onClick={() => setVegFilter(tab.id)}
              >
                {tab.label}
              </button>
            ))}
            {counts.jain > 0 && (
              <button
                type="button"
                className={`tg-filter-chip ${jainOnly ? 'active' : ''}`}
                aria-pressed={jainOnly}
                onClick={() => setJainOnly(v => !v)}
              >
                <Sparkles size={11} aria-hidden="true" /> Jain ({counts.jain})
              </button>
            )}
            <select
              className="tg-menu-spice-select"
              aria-label="Filter by spice level"
              value={spiceFilter}
              onChange={e => setSpiceFilter(e.target.value as SpiceFilter)}
            >
              <option value="all">All spice</option>
              <option value="mild">Mild (0–1)</option>
              <option value="medium">Medium (2–3)</option>
              <option value="hot">Hot (4–5)</option>
            </select>
          </div>
        </div>

        <div className="menu-list tg-menu-list">
          {loading ? (
            <div className="tg-menu-skeletons" aria-label="Loading menu">
              {[0, 1, 2, 3].map(idx => (
                <div key={idx} className="tg-menu-skeleton-row" aria-hidden="true">
                  <div className="tg-skeleton-line wide" />
                  <div className="tg-skeleton-line short" />
                </div>
              ))}
            </div>
          ) : groupedDishes.length === 0 ? (
            <div className="tg-menu-empty">
              <p>No dishes match your current menu filters.</p>
              {hasActiveFilters && (
                <button type="button" className="tg-link-button" onClick={resetMenuFilters}>
                  Reset menu filters
                </button>
              )}
            </div>
          ) : (
            groupedDishes.map(group => {
              const first = group.options[0].item
              const isMulti = group.options.length > 1
              const spice = spiceLabel(first.spice_level)

              if (!isMulti) {
                return (
                  <article className="menu-item tg-dish-card" key={first.id}>
                    <div className={`dish-dot tg-veg-dot ${first.veg_type}`} title={vegBadgeLabel(first.veg_type)} />
                    <div className="dish-info tg-dish-info">
                      <div className="tg-dish-title-row">
                        <b>{first.name}</b>
                        {first.jain_friendly && (
                          <span className="tg-dish-badge jain">
                            <Leaf size={10} aria-hidden="true" /> Jain
                          </span>
                        )}
                        {spice && (
                          <span className="tg-dish-badge spice">
                            <Flame size={10} aria-hidden="true" /> {spice}
                          </span>
                        )}
                      </div>
                      <small className="tg-dish-allergens">
                        {!first.allergen_metadata_known && <ShieldAlert size={11} aria-hidden="true" />}
                        {allergenText(first)}
                      </small>
                      <div className="tg-dish-bottom-meta">
                        <strong className="tg-dish-price">₹{first.price}</strong>
                        <span>· {first.prep_minutes} min prep</span>
                        <span>· {first.eta_is_fallback ? '~' : ''}{first.estimated_eta_minutes} min ETA</span>
                        {first.rating !== undefined && (
                          <span className="tg-dish-rating">
                            <Star size={10} fill="currentColor" aria-hidden="true" /> {first.rating.toFixed(1)}
                          </span>
                        )}
                      </div>
                    </div>
                    {renderAction(first, false)}
                  </article>
                )
              }

              return (
                <article className="menu-item tg-dish-card tg-dish-group" key={`${group.name}-${first.id}`}>
                  <div className="tg-dish-group-head">
                    <b>{group.name}</b>
                    <span className="tg-dish-badge options">{group.options.length} options</span>
                  </div>

                  <div className="tg-dish-options">
                    {group.options.map(({ item: opt }, idx) => {
                      const optSpice = spiceLabel(opt.spice_level)
                      return (
                        <div className="tg-dish-option-row" key={opt.id}>
                          <div className="tg-dish-option-meta">
                            <div className="tg-dish-option-title">
                              <strong className="tg-dish-price">₹{opt.price}</strong>
                              <span className="tg-option-id">Option {idx + 1} · #{opt.id}</span>
                              {optSpice && (
                                <span className="tg-dish-badge spice">
                                  <Flame size={10} aria-hidden="true" /> {optSpice}
                                </span>
                              )}
                            </div>
                            <small>
                              {opt.prep_minutes} min prep · {opt.eta_is_fallback ? '~' : ''}{opt.estimated_eta_minutes} min ETA
                              {opt.rating !== undefined ? ` · ★ ${opt.rating.toFixed(1)}` : ''}
                            </small>
                            <small className="tg-dish-allergens">{dietaryText(opt)}</small>
                          </div>
                          {renderAction(opt, true)}
                        </div>
                      )
                    })}
                  </div>
                </article>
              )
            })
          )}
        </div>
      </section>
    </div>
  )
}
