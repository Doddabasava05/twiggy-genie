import { groupOptions, optionDetails } from './menuOptions'
import { Clock3, Leaf, Plus, Star, Utensils } from 'lucide-react'
import type { RecommendationCard } from '../types'
import { priceBandLabel } from './cuisineMeta'

export function RecommendationCards({
  cards,
  disabled,
  onOpenMenu,
  onAddDish,
}: {
  cards: RecommendationCard[]
  disabled: boolean
  onOpenMenu: (restaurantId: string) => void
  onAddDish: (dishId: string) => void
}) {
  if (!cards.length) return null

  return (
    <div className="tg-rec-grid" aria-label="Recommended options">
      {groupOptions(cards).map(({ options }) => {
        const card = options[0].item
        return (
          <article
            key={card.dish_id ? `${card.restaurant_id}-${card.dish_id}` : card.restaurant_id}
            className="tg-rec-card"
          >
            <div className="tg-rec-head">
              <div className="tg-rec-title">
                <b>{card.kind === 'dish' && card.dish_name ? card.dish_name : card.restaurant_name}</b>
                <small>
                  {card.kind === 'dish' ? `${card.restaurant_name} · ${card.cuisine}` : card.cuisine}
                  {card.price_band ? ` · ${priceBandLabel(card.price_band)}` : ''}
                </small>
              </div>
              {options.length > 1 ? <span>{options.length} options</span> : card.kind === 'dish' && card.price != null ? (
                <span className="tg-rec-price">₹{card.price}</span>
              ) : (
                <span className="tg-rec-rating">
                  <Star size={11} fill="currentColor" aria-hidden="true" /> {card.rating.toFixed(1)}
                </span>
              )}
            </div>

            {options.map(({ item: card }, index) => (
              <div key={card.dish_id || card.restaurant_id} className="chat-dish-option">
                {options.length > 1 && <strong>₹{card.price} · #{card.dish_id}</strong>}
                {card.kind === 'dish' && <small>{optionDetails(card)}</small>}
                <div className="tg-rec-badges">
                  {card.kind === 'dish' && (
                    <span className="tg-rec-rating-inline">
                      <Star size={10} fill="currentColor" aria-hidden="true" /> {card.rating.toFixed(1)}
                    </span>
                  )}
                  {card.estimated_eta_minutes != null && (
                    <span className="tg-rec-meta-chip">
                      <Clock3 size={10} aria-hidden="true" />
                      {card.eta_is_fallback ? '~' : ''}{card.estimated_eta_minutes} min
                    </span>
                  )}
                  <span className={`tg-status-pill ${card.is_open ? 'open' : 'closed'}`}>
                    <span className={card.is_open ? 'status-open' : 'status-closed'} />
                    {card.is_open ? 'Open now' : 'Closed'}
                  </span>
                  {card.jain_friendly && (
                    <span className="tg-dish-badge jain">
                      <Leaf size={10} aria-hidden="true" /> Jain
                    </span>
                  )}
                </div>

                {card.match_reason && (
                  <div className="tg-rec-reason">{card.match_reason}</div>
                )}

                <div className="tg-rec-actions">
                  {index === 0 && <button
                    type="button"
                    className="tg-rec-btn"
                    disabled={disabled}
                    onClick={() => onOpenMenu(card.restaurant_id)}
                  >
                    <Utensils size={12} aria-hidden="true" /> View menu
                  </button>}
                  {card.kind === 'dish' && card.dish_id && card.is_open && (
                    <button
                      type="button"
                      className="tg-rec-btn primary"
                      disabled={disabled}
                      aria-label={options.length > 1 ? 'Add to cart ' + card.dish_name + ' ₹' + card.price + ' ' + card.dish_id : undefined}
                      onClick={() => onAddDish(card.dish_id!)}
                    >
                      <Plus size={12} aria-hidden="true" /> Add to cart
                    </button>
                  )}
                </div>
              </div>
            ))}
          </article>
        )
      })}
    </div>
  )
}
