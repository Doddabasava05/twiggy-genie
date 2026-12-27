import { groupOptions, optionPrices } from './menuOptions'
import { useMemo, useState } from 'react'
import { ChevronDown, MapPin, Search, ShoppingBag, Sparkles, Star, Utensils, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Restaurant } from '../types'
import { CUISINE_CATALOG, DATASET_CITIES } from './cuisineMeta'

const POPULAR_SEARCHES = ['Dosa', 'Biryani', 'Paneer', 'Idli', 'Noodles', 'Healthy']

export function TopNav({
  city,
  onCityChange,
  searchQuery,
  onSearchChange,
  restaurants,
  onSelectRestaurant,
  onSelectCuisine,
  cartCount,
  demo,
  userEmail,
  onOpenSidebar,
  onScrollToCart,
}: {
  city: string
  onCityChange: (nextCity: string) => void
  searchQuery: string
  onSearchChange: (next: string) => void
  restaurants: Restaurant[]
  onSelectRestaurant: (restaurant: Restaurant) => void
  onSelectCuisine: (cuisine: string) => void
  cartCount: number
  demo: boolean
  userEmail: string
  onOpenSidebar: () => void
  onScrollToCart: () => void
}) {
  const [searchFocused, setSearchFocused] = useState(false)
  const cities = city && !DATASET_CITIES.includes(city as typeof DATASET_CITIES[number])
    ? [city, ...DATASET_CITIES]
    : [...DATASET_CITIES]

  const trimmed = searchQuery.trim().toLowerCase()

  const groupedSuggestions = useMemo(() => {
    if (!trimmed) return null
    const open = restaurants.filter(r => r.is_open)
    const matchedRestaurants = open
      .filter(r => r.name.toLowerCase().includes(trimmed))
      .slice(0, 4)

    const matchedDishes = open.flatMap(restaurant =>
      groupOptions(restaurant.matched_dishes || [])
        .filter(group => group.name.toLowerCase().includes(trimmed))
        .map(({ name, options }) => ({
          dishId: options[0].item.id, dishName: name, prices: optionPrices(options), restaurant,
        }))
    ).slice(0, 5)

    const matchedCuisines = CUISINE_CATALOG
      .filter(c => c.name.toLowerCase().includes(trimmed))
      .slice(0, 3)

    if (!matchedRestaurants.length && !matchedDishes.length && !matchedCuisines.length) {
      return null
    }
    return { matchedRestaurants, matchedDishes, matchedCuisines }
  }, [trimmed, restaurants])

  return (
    <header className="topbar tg-topbar">
      <div className="tg-topbar-left">
        <button className="icon-button mobile-menu" onClick={onOpenSidebar} aria-label="Open menu">
          <span className="menu-lines">☰</span>
        </button>

        <div className="tg-location-wrap">
          <MapPin size={15} className="tg-location-icon" aria-hidden="true" />
          <label className="sr-only" htmlFor="city-selector">Select delivery city</label>
          <select
            id="city-selector"
            className="tg-location-select"
            value={city}
            onChange={e => onCityChange(e.target.value)}
            aria-label="Delivery city"
          >
            {cities.map(name => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
          <ChevronDown size={13} className="tg-location-caret" aria-hidden="true" />
        </div>

        <div className="topbar-location tg-mode-pill">
          <span className="live-dot" />
          <span>{demo ? 'Offline Demo Genie' : 'Good food, good mood'}</span>
          <span className="topbar-city">· {city || 'Your city'}</span>
        </div>
      </div>

      <div className="tg-topbar-search" role="search">
        <Search size={15} className="tg-search-icon" aria-hidden="true" />
        <input
          type="search"
          value={searchQuery}
          onFocus={() => setSearchFocused(true)}
          onBlur={() => window.setTimeout(() => setSearchFocused(false), 140)}
          onChange={e => onSearchChange(e.target.value)}
          onKeyDown={e => { if (e.key === 'Escape') setSearchFocused(false) }}
          placeholder="Search restaurants, cuisines, or dishes…"
          aria-label="Search restaurants, cuisines, or dishes"
        />
        {searchQuery && (
          <button
            type="button"
            className="tg-search-clear"
            onClick={() => onSearchChange('')}
            aria-label="Clear search"
          >
            <X size={13} />
          </button>
        )}

        {searchFocused && !trimmed && (
          <div className="tg-search-suggestions" role="listbox" aria-label="Popular searches">
            <span className="eyebrow">POPULAR SEARCHES</span>
            <div className="tg-suggestion-chips">
              {POPULAR_SEARCHES.map(term => (
                <button
                  key={term}
                  type="button"
                  onMouseDown={e => {
                    e.preventDefault()
                    onSearchChange(term)
                    setSearchFocused(false)
                  }}
                >
                  {term}
                </button>
              ))}
            </div>
          </div>
        )}

        {searchFocused && groupedSuggestions && (
          <div className="tg-search-suggestions tg-grouped-suggestions" role="listbox" aria-label="Search suggestions">
            {groupedSuggestions.matchedDishes.length > 0 && (
              <div className="tg-suggestion-group">
                <span className="eyebrow">DISHES</span>
                {groupedSuggestions.matchedDishes.map(item => (
                  <button
                    key={item.dishId}
                    type="button"
                    className="tg-suggestion-item"
                    onMouseDown={e => {
                      e.preventDefault()
                      setSearchFocused(false)
                      onSelectRestaurant(item.restaurant)
                    }}
                  >
                    <Utensils size={13} aria-hidden="true" />
                    <span className="tg-suggestion-main">
                      <b>{item.dishName}</b>
                      <small>{item.restaurant.name} · {item.restaurant.cuisine}</small>
                    </span>
                    <span className="tg-suggestion-price">{item.prices}</span>
                  </button>
                ))}
              </div>
            )}

            {groupedSuggestions.matchedRestaurants.length > 0 && (
              <div className="tg-suggestion-group">
                <span className="eyebrow">RESTAURANTS</span>
                {groupedSuggestions.matchedRestaurants.map(r => (
                  <button
                    key={r.id}
                    type="button"
                    className="tg-suggestion-item"
                    onMouseDown={e => {
                      e.preventDefault()
                      setSearchFocused(false)
                      onSelectRestaurant(r)
                    }}
                  >
                    <Star size={13} aria-hidden="true" />
                    <span className="tg-suggestion-main">
                      <b>{r.name}</b>
                      <small>{r.cuisine} · {r.estimated_eta_minutes} min</small>
                    </span>
                    <span className="tg-suggestion-rating">★ {r.rating.toFixed(1)}</span>
                  </button>
                ))}
              </div>
            )}

            {groupedSuggestions.matchedCuisines.length > 0 && (
              <div className="tg-suggestion-group">
                <span className="eyebrow">CUISINES</span>
                <div className="tg-suggestion-chips">
                  {groupedSuggestions.matchedCuisines.map(c => (
                    <button
                      key={c.name}
                      type="button"
                      onMouseDown={e => {
                        e.preventDefault()
                        setSearchFocused(false)
                        onSelectCuisine(c.name)
                      }}
                    >
                      {c.emoji} {c.name}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="tg-topbar-right">
        <span className={`tg-badge ${demo ? 'offline' : 'ai'}`} title={demo ? 'Deterministic offline assistant (no Gemini)' : 'AI assistant powered by Gemini & MCP'}>
          <Sparkles size={12} aria-hidden="true" />
          {demo ? 'Demo' : 'AI'}
        </span>
        <button
          type="button"
          className="tg-cart-shortcut"
          onClick={onScrollToCart}
          aria-label={`Open cart with ${cartCount} items`}
        >
          <ShoppingBag size={16} aria-hidden="true" />
          {cartCount > 0 && <span className="tg-cart-badge">{cartCount}</span>}
        </button>
        <Link to="/profile" className="topbar-avatar" aria-label="Manage profile">
          {(userEmail || 'G')[0].toUpperCase()}
        </Link>
      </div>
    </header>
  )
}
