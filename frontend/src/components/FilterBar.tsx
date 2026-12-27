import { useState } from 'react'
import { ArrowUpDown, Flame, Leaf, SlidersHorizontal, Sparkles, Star, Wallet, X } from 'lucide-react'
import type { DietMode, DiscoveryFilters, SortBy, SpiceBand } from '../types'
import { priceBandLabel } from './cuisineMeta'

export function FilterBar({
  filters,
  onChange,
  onReset,
  resultCount,
  loading,
}: {
  filters: DiscoveryFilters
  onChange: (patch: Partial<DiscoveryFilters>) => void
  onReset: () => void
  resultCount: number
  loading: boolean
}) {
  const [drawerOpen, setDrawerOpen] = useState(false)

  const activeCount =
    (filters.cuisine ? 1 : 0)
    + (filters.minRating !== null ? 1 : 0)
    + (filters.priceBand !== null ? 1 : 0)
    + (filters.maxDishPrice !== null ? 1 : 0)
    + (filters.vegetarianOnly ? 1 : 0)
    + (filters.jainOnly ? 1 : 0)
    + (filters.dietMode !== 'all' ? 1 : 0)
    + (filters.spiceBand !== 'all' ? 1 : 0)
    + (filters.query.trim() ? 1 : 0)

  return (
    <div className="tg-filter-wrap">
      <div className="tg-filter-bar" role="region" aria-label="Restaurant filters and sorting">
        <div className="tg-filter-controls">
          <button
            type="button"
            className={`tg-filter-chip ${drawerOpen || activeCount > 0 ? 'has-active' : ''}`}
            onClick={() => setDrawerOpen(v => !v)}
            aria-expanded={drawerOpen}
          >
            <SlidersHorizontal size={13} aria-hidden="true" />
            <span>Filters</span>
            {activeCount > 0 && <span className="tg-filter-count">{activeCount}</span>}
          </button>

          <label className="tg-sort-wrap">
            <ArrowUpDown size={13} aria-hidden="true" />
            <span className="sr-only">Sort restaurants</span>
            <select
              aria-label="Sort restaurants"
              value={filters.sortBy}
              onChange={e => onChange({ sortBy: e.target.value as SortBy })}
            >
              <option value="recommended">Recommended</option>
              <option value="rating">Highest rated</option>
              <option value="eta">Fastest delivery</option>
            </select>
          </label>

          <button
            type="button"
            className={`tg-filter-chip ${filters.minRating === 4.5 ? 'active' : ''}`}
            onClick={() => onChange({ minRating: filters.minRating === 4.5 ? null : 4.5 })}
            aria-pressed={filters.minRating === 4.5}
          >
            <Star size={12} fill={filters.minRating === 4.5 ? 'currentColor' : 'none'} aria-hidden="true" />
            4.5+ Rated
          </button>

          <button
            type="button"
            className={`tg-filter-chip ${filters.vegetarianOnly ? 'active' : ''}`}
            onClick={() => onChange({ vegetarianOnly: !filters.vegetarianOnly })}
            aria-pressed={filters.vegetarianOnly}
          >
            <Leaf size={12} aria-hidden="true" />
            Pure Veg
          </button>

          <button
            type="button"
            className={`tg-filter-chip ${filters.jainOnly ? 'active' : ''}`}
            onClick={() => onChange({ jainOnly: !filters.jainOnly })}
            aria-pressed={filters.jainOnly}
          >
            <Sparkles size={12} aria-hidden="true" />
            Jain-friendly
          </button>

          {([1, 2, 3] as const).map(band => {
            const active = filters.priceBand === band
            return (
              <button
                key={band}
                type="button"
                className={`tg-filter-chip ${active ? 'active' : ''}`}
                onClick={() => onChange({ priceBand: active ? null : band })}
                aria-pressed={active}
                aria-label={`Price band ${band}`}
              >
                {priceBandLabel(band)}
              </button>
            )
          })}

          <label className="tg-sort-wrap">
            <Flame size={12} aria-hidden="true" />
            <span className="sr-only">Filter by spice level</span>
            <select
              aria-label="Spice level"
              value={filters.spiceBand}
              onChange={e => onChange({ spiceBand: e.target.value as SpiceBand })}
            >
              <option value="all">Any spice</option>
              <option value="mild">Mild (0–1)</option>
              <option value="medium">Medium (2–3)</option>
              <option value="hot">Hot (4–5)</option>
            </select>
          </label>
        </div>

        <div className="tg-filter-summary">
          <span className="tg-result-count" aria-live="polite">
            {loading ? 'Updating…' : `${resultCount} open ${resultCount === 1 ? 'place' : 'places'}`}
          </span>
          {(activeCount > 0 || filters.sortBy !== 'recommended') && (
            <button type="button" className="tg-link-button" onClick={onReset}>
              Clear all
            </button>
          )}
        </div>
      </div>

      {drawerOpen && (
        <div className="tg-filter-popover" role="dialog" aria-label="Filter options">
          <div className="tg-filter-group">
            <span className="eyebrow">DIETARY DISCOVERY (RESPECTS SAVED PROFILE)</span>
            <div className="tg-filter-options">
              {([
                { label: 'Profile default', value: 'all' },
                { label: 'Vegetarian', value: 'veg' },
                { label: 'Jain-friendly', value: 'jain' },
                { label: 'Eggetarian', value: 'eggetarian' },
                { label: 'Non-vegetarian', value: 'nonveg' },
              ] as const).map(opt => (
                <button
                  key={opt.value}
                  type="button"
                  className={`tg-filter-chip ${filters.dietMode === opt.value ? 'active' : ''}`}
                  onClick={() => onChange({ dietMode: opt.value as DietMode })}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="tg-filter-group">
            <span className="eyebrow">MAX DISH PRICE (PER ITEM)</span>
            <div className="tg-filter-options">
              {[
                { label: 'Any', value: null },
                { label: 'Under ₹150', value: 150 },
                { label: 'Under ₹300', value: 300 },
                { label: 'Under ₹500', value: 500 },
              ].map(opt => (
                <button
                  key={opt.label}
                  type="button"
                  className={`tg-filter-chip ${filters.maxDishPrice === opt.value ? 'active' : ''}`}
                  onClick={() => onChange({ maxDishPrice: opt.value })}
                >
                  <Wallet size={11} aria-hidden="true" /> {opt.label}
                </button>
              ))}
              <label className="tg-custom-budget">
                <span>Custom ₹</span>
                <input
                  type="number"
                  min={0}
                  step={10}
                  aria-label="Custom max dish price"
                  value={filters.maxDishPrice ?? ''}
                  placeholder="e.g. 250"
                  onChange={e => onChange({ maxDishPrice: e.target.value ? Math.max(0, Number(e.target.value)) : null })}
                />
              </label>
            </div>
          </div>

          <div className="tg-filter-group">
            <span className="eyebrow">MINIMUM RATING</span>
            <div className="tg-filter-options">
              {[
                { label: 'Any', value: null },
                { label: '3.5+', value: 3.5 },
                { label: '4.0+', value: 4.0 },
                { label: '4.5+', value: 4.5 },
              ].map(opt => (
                <button
                  key={opt.label}
                  type="button"
                  className={`tg-filter-chip ${filters.minRating === opt.value ? 'active' : ''}`}
                  onClick={() => onChange({ minRating: opt.value })}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="tg-filter-group">
            <span className="eyebrow">PRICE BAND</span>
            <div className="tg-filter-options">
              {[
                { label: 'All', value: null },
                { label: '₹ Budget', value: 1 },
                { label: '₹₹ Moderate', value: 2 },
                { label: '₹₹₹ Premium', value: 3 },
              ].map(opt => (
                <button
                  key={opt.label}
                  type="button"
                  className={`tg-filter-chip ${filters.priceBand === opt.value ? 'active' : ''}`}
                  onClick={() => onChange({ priceBand: opt.value })}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="tg-filter-popover-foot">
            <button type="button" className="tg-link-button" onClick={onReset}>
              Reset filters
            </button>
            <button type="button" className="button primary tg-apply-btn" onClick={() => setDrawerOpen(false)}>
              Done
            </button>
          </div>
        </div>
      )}

      {activeCount > 0 && (
        <div className="tg-active-pills" aria-label="Active filters">
          {filters.query.trim() && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ query: '' })}>
              Search: “{filters.query.trim()}” <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.cuisine && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ cuisine: '' })}>
              {filters.cuisine} <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.maxDishPrice !== null && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ maxDishPrice: null })}>
              Dish ≤ ₹{filters.maxDishPrice} <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.dietMode !== 'all' && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ dietMode: 'all' })}>
              Diet: {filters.dietMode} <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.spiceBand !== 'all' && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ spiceBand: 'all' })}>
              Spice: {filters.spiceBand} <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.minRating !== null && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ minRating: null })}>
              {filters.minRating}+ ★ <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.priceBand !== null && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ priceBand: null })}>
              Band {priceBandLabel(filters.priceBand)} <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.vegetarianOnly && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ vegetarianOnly: false })}>
              Veg <X size={11} aria-hidden="true" />
            </button>
          )}
          {filters.jainOnly && (
            <button type="button" className="tg-active-pill" onClick={() => onChange({ jainOnly: false })}>
              Jain-friendly <X size={11} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </div>
  )
}
