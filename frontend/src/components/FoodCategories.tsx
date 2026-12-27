import { CUISINE_CATALOG } from './cuisineMeta'

export function FoodCategories({
  selectedCuisine,
  onSelectCuisine,
  countsByCuisine,
}: {
  selectedCuisine: string
  onSelectCuisine: (cuisine: string) => void
  countsByCuisine: Record<string, number>
}) {
  return (
    <section className="tg-categories" aria-label="Food categories">
      <div className="tg-section-row">
        <div>
          <span className="eyebrow">EXPLORE BY CUISINE</span>
          <h3>What’s on your mind?</h3>
        </div>
        {selectedCuisine && (
          <button
            type="button"
            className="tg-link-button"
            onClick={() => onSelectCuisine('')}
          >
            Show all
          </button>
        )}
      </div>

      <div className="tg-category-strip" role="list">
        <button
          type="button"
          className={`tg-category-tile ${selectedCuisine === '' ? 'active' : ''}`}
          onClick={() => onSelectCuisine('')}
          aria-pressed={selectedCuisine === ''}
        >
          <span className="tg-category-art" style={{ background: 'linear-gradient(135deg, #e5f3ea 0%, #c9e6d3 100%)' }}>
            <span>🍽️</span>
          </span>
          <span className="tg-category-label">All</span>
        </button>

        {CUISINE_CATALOG.map(cuisine => {
          const isActive = selectedCuisine.toLowerCase() === cuisine.name.toLowerCase()
          const count = countsByCuisine[cuisine.name.toLowerCase()] || 0
          return (
            <button
              key={cuisine.name}
              type="button"
              className={`tg-category-tile ${isActive ? 'active' : ''}`}
              onClick={() => onSelectCuisine(isActive ? '' : cuisine.name)}
              aria-pressed={isActive}
              title={cuisine.tagline}
            >
              <span className="tg-category-art" style={{ background: cuisine.bg }}>
                <span>{cuisine.emoji}</span>
                {count > 0 && <span className="tg-category-count">{count}</span>}
              </span>
              <span className="tg-category-label">{cuisine.name}</span>
            </button>
          )
        })}
      </div>
    </section>
  )
}
