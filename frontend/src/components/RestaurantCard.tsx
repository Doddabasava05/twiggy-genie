import { groupOptions, optionPrices } from './menuOptions'
import { Clock3, Star } from 'lucide-react'
import type { Restaurant } from '../types'
import { getCuisineMeta, priceBandLabel } from './cuisineMeta'

export function RestaurantCard({
  restaurant,
  badge,
  onSelect,
}: {
  restaurant: Restaurant
  badge?: string
  onSelect: (restaurant: Restaurant) => void
}) {
  const meta = getCuisineMeta(restaurant.cuisine)
  const priceLabel = priceBandLabel(restaurant.price_band)

  return (
    <button
      type="button"
      className="restaurant-card tg-restaurant-card"
      onClick={() => onSelect(restaurant)}
    >
      <div className="restaurant-art tg-restaurant-art" style={{ background: meta.bg }}>
        <span className="tg-art-emoji" aria-hidden="true">{meta.emoji}</span>
        {badge && <span className="tg-card-ribbon">{badge}</span>}
        <span className="art-rating">
          <Star size={11} fill="currentColor" aria-hidden="true" />
          {restaurant.rating.toFixed(1)}
        </span>
        <span className="tg-art-eta" title={restaurant.eta_is_fallback ? 'Estimated using city-centre distance' : 'Estimated delivery time'}>
          <Clock3 size={11} aria-hidden="true" />
          {restaurant.eta_is_fallback ? '~' : ''}{restaurant.estimated_eta_minutes} min
        </span>
      </div>

      <div className="restaurant-card-copy tg-card-copy">
        <div className="tg-card-title-row">
          <h3>{restaurant.name}</h3>
          <span className="tg-price-band" aria-label={`Price band ${restaurant.price_band}`}>
            {priceLabel}
          </span>
        </div>
        <p className="tg-card-meta">
          <span>{restaurant.cuisine}</span>
          {restaurant.open_hours && (
            <>
              <span aria-hidden="true">·</span>
              <span>{restaurant.open_hours}</span>
            </>
          )}
        </p>
        {restaurant.matched_dishes && restaurant.matched_dishes.length > 0 && (
          <div className="tg-matched-dishes">
            {groupOptions(restaurant.matched_dishes).map(({ name, options }) => (
              <span key={options[0].item.id} className="tg-matched-dish-tag">
                {name} · {optionPrices(options)}{options.length > 1 && ' · ' + options.length + ' options'}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="restaurant-status tg-card-foot">
        <span className={restaurant.is_open ? 'tg-status-pill open' : 'tg-status-pill closed'}>
          <span className={restaurant.is_open ? 'status-open' : 'status-closed'} />
          {restaurant.is_open ? 'Open now' : 'Closed'}
        </span>
        <span className="tg-card-cta">View menu →</span>
      </div>
    </button>
  )
}
