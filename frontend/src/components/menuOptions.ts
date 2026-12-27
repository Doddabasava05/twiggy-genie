import type { DishDetails } from '../types'

type MenuEntry = { restaurant_id?: string; id?: string; dish_id?: string | null; name?: string; dish_name?: string | null }

// Group for display only. Preserve the source order, the original objects and the
// ordinal used by the offline assistant, even for non-adjacent options.
export function groupOptions<T extends MenuEntry>(rows: T[]) {
  const seen = new Set<string>()
  const groups = new Map<string, { name: string; options: { item: T; number: number }[] }>()
  rows.forEach((item, index) => {
    const id = item.id ?? item.dish_id
    const identity = JSON.stringify([item.restaurant_id, id])
    if (seen.has(identity)) return
    seen.add(identity)
    const name = (item.name ?? item.dish_name ?? '').trim().replace(/\s+/g, ' ')
    const key = JSON.stringify([item.restaurant_id, id ? name.normalize('NFC').toLowerCase() : null])
    const group = groups.get(key) ?? { name, options: [] }
    group.options.push({ item, number: index + 1 })
    groups.set(key, group)
  })
  return [...groups.values()]
}

export function optionPrices(options: { item: { price: number } }[]) {
  return [...new Set(options.map(({ item }) => '₹' + item.price))].join(' / ')
}

export function allergenText(dish: DishDetails) {
  if (!dish.allergen_metadata_known || !dish.allergens) return 'Allergen information unavailable'
  return dish.allergens.length ? 'Contains ' + dish.allergens.join(', ') : 'No declared allergens'
}

export function dietaryText(dish: DishDetails) {
  const diet = { veg: 'Veg', egg: 'Egg', nonveg: 'Non-veg' }[dish.veg_type ?? ''] ?? 'Diet unknown'
  return [diet, dish.jain_friendly ? 'Jain-friendly' : dish.jain_friendly === false ? 'Non-Jain' : '',
    allergenText(dish)].filter(Boolean).join(' · ')
}

export function optionDetails(dish: DishDetails) {
  return [dish.prep_minutes != null && dish.prep_minutes + ' min prep',
    dish.dish_rating != null && '★ ' + dish.dish_rating.toFixed(1),
    dish.spice_level != null && 'Spice ' + dish.spice_level, dietaryText(dish)].filter(Boolean).join(' · ')
}
