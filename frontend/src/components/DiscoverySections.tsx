import { useMemo } from 'react'
import { Compass, Leaf, ShieldCheck, Sparkles, Star, Wallet } from 'lucide-react'
import type { DiscoveryFilters, Profile, Restaurant } from '../types'
import { FilterBar } from './FilterBar'
import { FoodCategories } from './FoodCategories'
import { RestaurantCard } from './RestaurantCard'
import { formatDietLabel, getCuisineMeta } from './cuisineMeta'

export function DiscoverySections({
  profile,
  city,
  restaurants,
  filters,
  onFiltersChange,
  onResetFilters,
  loadingRestaurants,
  onSelectRestaurant,
  onAskGenie,
  chatDisabled,
  emptyMessage,
}: {
  profile: Profile | null
  city: string
  restaurants: Restaurant[]
  filters: DiscoveryFilters
  onFiltersChange: (patch: Partial<DiscoveryFilters>) => void
  onResetFilters: () => void
  loadingRestaurants: boolean
  onSelectRestaurant: (restaurant: Restaurant) => void
  onAskGenie: (prompt: string) => void
  chatDisabled: boolean
  emptyMessage: string
}) {
  const openRestaurants = useMemo(
    () => restaurants.filter(r => r.is_open),
    [restaurants],
  )

  const countsByCuisine = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const r of openRestaurants) {
      const key = r.cuisine.trim().toLowerCase()
      counts[key] = (counts[key] || 0) + 1
    }
    return counts
  }, [openRestaurants])

  const popularCuisines = useMemo(() => {
    return Object.entries(countsByCuisine)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6)
      .map(([name, count]) => ({ ...getCuisineMeta(name), count }))
  }, [countsByCuisine])

  const hasFilters = Boolean(
    filters.cuisine
    || filters.query.trim()
    || filters.minRating !== null
    || filters.priceBand !== null
    || filters.maxDishPrice !== null
    || filters.vegetarianOnly
    || filters.jainOnly
    || filters.dietMode !== 'all'
    || filters.spiceBand !== 'all'
    || filters.sortBy !== 'recommended',
  )

  const topRated = useMemo(
    () => (!hasFilters && openRestaurants.length > 4
      ? [...openRestaurants].sort((a, b) => b.rating - a.rating || a.estimated_eta_minutes - b.estimated_eta_minutes).slice(0, 4)
      : []),
    [hasFilters, openRestaurants],
  )

  const topRatedIds = useMemo(() => new Set(topRated.map(r => r.id)), [topRated])

  const generalRestaurants = useMemo(() => {
    if (hasFilters || !topRated.length) return openRestaurants
    const rest = openRestaurants.filter(r => !topRatedIds.has(r.id))
    return rest.length ? rest : openRestaurants
  }, [hasFilters, openRestaurants, topRated.length, topRatedIds])

  const quickest = useMemo(() => {
    if (hasFilters || openRestaurants.length <= 8) return []
    return [...openRestaurants]
      .filter(r => !topRatedIds.has(r.id))
      .sort((a, b) => a.estimated_eta_minutes - b.estimated_eta_minutes || b.rating - a.rating)
      .slice(0, 4)
  }, [hasFilters, openRestaurants, topRatedIds])

  const dietLabel = formatDietLabel(profile?.diet)
  const budgetLabel = profile?.default_budget != null ? `≤ ₹${profile.default_budget}` : 'Any budget'

  return (
    <div className="discovery tg-discovery">
      {/* Truthful dataset-backed discovery highlight strip */}
      <div className="tg-highlight-banner">
        <div className="tg-highlight-copy">
          <span className="eyebrow light">
            {city ? `DISCOVER IN ${city.toUpperCase()}` : 'DISCOVER NEARBY'}
          </span>
          <h2>
            {openRestaurants.length > 0
              ? `${openRestaurants.length} open ${openRestaurants.length === 1 ? 'restaurant' : 'restaurants'} matching your profile`
              : 'Checked against live operating hours'}
          </h2>
          <div className="tg-highlight-chips">
            <span><Leaf size={12} aria-hidden="true" /> {dietLabel}</span>
            <span><Wallet size={12} aria-hidden="true" /> {budgetLabel}</span>
            {profile?.allergens.length ? (
              <span><ShieldCheck size={12} aria-hidden="true" /> {profile.allergens.length} allergen {profile.allergens.length === 1 ? 'exclusion' : 'exclusions'}</span>
            ) : null}
          </div>
        </div>
        <div className="tg-highlight-actions">
          <button
            type="button"
            className="tg-highlight-btn"
            disabled={chatDisabled}
            onClick={() => onAskGenie(profile?.diet === 'jain' ? 'Find Jain-friendly food' : 'Recommend food')}
          >
            <Sparkles size={14} aria-hidden="true" /> Ask Genie
          </button>
        </div>
      </div>

      {/* Food category strip with cuisine art */}
      <FoodCategories
        selectedCuisine={filters.cuisine}
        onSelectCuisine={cuisine => onFiltersChange({ cuisine })}
        countsByCuisine={countsByCuisine}
      />

      {/* Unified Phase 2/4 filter & sort bar */}
      <FilterBar
        filters={filters}
        onChange={onFiltersChange}
        onReset={onResetFilters}
        resultCount={openRestaurants.length}
        loading={loadingRestaurants}
      />

      {/* Phase 4: Budget & Dietary quick-discovery shortcuts */}
      <section className="tg-sub-section" aria-label="Budget and preference discovery">
        <div className="tg-section-row">
          <div>
            <span className="eyebrow">FIND FOOD BY BUDGET & PREFERENCE</span>
            <h3>Quick discovery</h3>
          </div>
          <span className="tg-section-meta">
            Matches {dietLabel.toLowerCase()}
            {profile?.allergens.length ? ` · excludes ${profile.allergens.join(', ')}` : ''}
            {profile?.default_budget != null ? ` · ≤ ₹${profile.default_budget}` : ''}
          </span>
        </div>
        <div className="tg-cuisine-pills">
          {([
            { label: 'Dishes ≤ ₹150', active: filters.maxDishPrice === 150, patch: { maxDishPrice: filters.maxDishPrice === 150 ? null : 150 } },
            { label: 'Dishes ≤ ₹300', active: filters.maxDishPrice === 300, patch: { maxDishPrice: filters.maxDishPrice === 300 ? null : 300 } },
            { label: 'Dishes ≤ ₹500', active: filters.maxDishPrice === 500, patch: { maxDishPrice: filters.maxDishPrice === 500 ? null : 500 } },
            { label: 'Mild spice', active: filters.spiceBand === 'mild', patch: { spiceBand: filters.spiceBand === 'mild' ? 'all' : 'mild' } },
            { label: 'Hot & spicy', active: filters.spiceBand === 'hot', patch: { spiceBand: filters.spiceBand === 'hot' ? 'all' : 'hot' } },
            { label: 'Eggetarian', active: filters.dietMode === 'eggetarian', patch: { dietMode: filters.dietMode === 'eggetarian' ? 'all' : 'eggetarian' } },
          ] as const).map(item => (
            <button
              key={item.label}
              type="button"
              className={`tg-cuisine-pill ${item.active ? 'active' : ''}`}
              onClick={() => onFiltersChange(item.patch)}
            >
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Popular cuisines pills */}
      {!hasFilters && popularCuisines.length > 0 && (
        <section className="tg-sub-section" aria-label="Popular cuisines">
          <div className="tg-section-row">
            <div>
              <span className="eyebrow">POPULAR CUISINES</span>
              <h3>Trending in {city || 'your area'}</h3>
            </div>
          </div>
          <div className="tg-cuisine-pills">
            {popularCuisines.map(c => {
              const active = filters.cuisine.toLowerCase() === c.name.toLowerCase()
              return (
                <button
                  key={c.name}
                  type="button"
                  className={`tg-cuisine-pill ${active ? 'active' : ''}`}
                  onClick={() => onFiltersChange({ cuisine: active ? '' : c.name })}
                >
                  <span aria-hidden="true">{c.emoji}</span>
                  <span>{c.name}</span>
                  <small>{c.count}</small>
                </button>
              )
            })}
          </div>
        </section>
      )}

      {/* Top-rated open restaurants (hidden while narrowing by search/filters) */}
      {!hasFilters && topRated.length > 0 && (
        <section className="tg-sub-section" aria-label="Popular restaurants">
          <div className="tg-section-row">
            <div>
              <span className="eyebrow">HIGHEST RATED</span>
              <h3>Popular restaurants</h3>
            </div>
            <span className="tg-section-meta">
              <Star size={12} aria-hidden="true" /> Sorted by rating
            </span>
          </div>
          <div className="restaurant-grid tg-restaurant-grid">
            {topRated.map(r => (
              <RestaurantCard
                key={`top-${r.id}`}
                restaurant={r}
                badge={r.rating >= 4.5 ? 'Top rated' : undefined}
                onSelect={onSelectRestaurant}
              />
            ))}
          </div>
        </section>
      )}

      {/* Fast delivery / Personalized picks when there are enough open places */}
      {!hasFilters && quickest.length > 0 && (
        <section className="tg-sub-section" aria-label="Recommended restaurants">
          <div className="tg-section-row">
            <div>
              <span className="eyebrow">PERSONALIZED · {dietLabel.toUpperCase()}</span>
              <h3>Quickest to your door</h3>
            </div>
            <span className="tg-section-meta">{budgetLabel}</span>
          </div>
          <div className="restaurant-grid tg-restaurant-grid">
            {quickest.map(r => (
              <RestaurantCard
                key={`quick-${r.id}`}
                restaurant={r}
                badge={`${r.eta_is_fallback ? '~' : ''}${r.estimated_eta_minutes} min`}
                onSelect={onSelectRestaurant}
              />
            ))}
          </div>
        </section>
      )}

      {/* General recommendations (preserved heading for existing contracts) */}
      <section className="tg-sub-section" aria-label="General recommendations">
        <div className="section-heading">
          <div>
            <span className="eyebrow">
              {filters.cuisine ? `${filters.cuisine.toUpperCase()} · ` : 'ALL CUISINES · '}
              BASED ON YOUR PROFILE
            </span>
            <h2>General recommendations</h2>
          </div>
          <div className="tg-heading-right">
            <span className="section-subtitle">{city}</span>
            {hasFilters && (
              <button
                type="button"
                className="tg-link-button"
                onClick={onResetFilters}
              >
                Reset filters
              </button>
            )}
          </div>
        </div>

        {loadingRestaurants ? (
          <div className="restaurant-grid tg-restaurant-grid" aria-label="Loading restaurants">
            {[0, 1, 2, 3].map(idx => (
              <div key={idx} className="tg-skeleton-card" aria-hidden="true">
                <div className="tg-skeleton-art" />
                <div className="tg-skeleton-line wide" />
                <div className="tg-skeleton-line short" />
              </div>
            ))}
          </div>
        ) : openRestaurants.length === 0 ? (
          <div className="empty-state">
            <Compass size={20} aria-hidden="true" />
            <span>{emptyMessage}</span>
            {hasFilters && (
              <button type="button" className="tg-link-button" onClick={onResetFilters}>
                Clear all filters
              </button>
            )}
          </div>
        ) : (
          <div className="restaurant-grid tg-restaurant-grid">
            {generalRestaurants.slice(0, hasFilters ? 20 : 8).map(r => (
              <RestaurantCard
                key={r.id}
                restaurant={r}
                onSelect={onSelectRestaurant}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
