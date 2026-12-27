export const DATASET_CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi',
  'Hyderabad',
  'Pune',
  'Chennai',
] as const

export type CuisineMeta = {
  name: string
  emoji: string
  bg: string
  accent: string
  tagline: string
}

export const CUISINE_CATALOG: CuisineMeta[] = [
  { name: 'South Indian', emoji: '🫓', bg: 'linear-gradient(135deg, #e7f4ea 0%, #cce8d4 100%)', accent: '#1a6845', tagline: 'Dosas, idlis & comforting classics' },
  { name: 'North Indian', emoji: '🥘', bg: 'linear-gradient(135deg, #fdf0e1 0%, #f5d8b8 100%)', accent: '#9a541d', tagline: 'Rich curries, breads & bowls' },
  { name: 'Biryani', emoji: '🍚', bg: 'linear-gradient(135deg, #fbe9e2 0%, #f1cbb9 100%)', accent: '#8e3d21', tagline: 'Aromatic rice & layered spices' },
  { name: 'Healthy', emoji: '🥗', bg: 'linear-gradient(135deg, #e3f5ec 0%, #c1e7d5 100%)', accent: '#146444', tagline: 'Fresh bowls & lighter plates' },
  { name: 'Chinese', emoji: '🍜', bg: 'linear-gradient(135deg, #f3e8fa 0%, #e1ccf2 100%)', accent: '#5d3480', tagline: 'Noodles, stir-fries & dim sum' },
  { name: 'Street Food', emoji: '🥟', bg: 'linear-gradient(135deg, #fdf3dc 0%, #f4dfae 100%)', accent: '#825e11', tagline: 'Quick bites & bold flavours' },
  { name: 'Seafood', emoji: '🍤', bg: 'linear-gradient(135deg, #e0f1f8 0%, #c0e2f0 100%)', accent: '#195c78', tagline: 'Coastal grills & curries' },
  { name: 'Desserts', emoji: '🍨', bg: 'linear-gradient(135deg, #fce7f0 0%, #f4c9dc 100%)', accent: '#882c58', tagline: 'Sweet finishes & treats' },
]

const BY_NAME = new Map(CUISINE_CATALOG.map(item => [item.name.toLowerCase(), item]))

export function getCuisineMeta(cuisine: string): CuisineMeta {
  return BY_NAME.get(cuisine.trim().toLowerCase()) || {
    name: cuisine,
    emoji: '🍽️',
    bg: 'linear-gradient(135deg, #eef2ec 0%, #dbe4d9 100%)',
    accent: '#275943',
    tagline: 'Freshly prepared nearby',
  }
}

export function priceBandLabel(band: number): string {
  return '₹'.repeat(Math.max(1, Math.min(band, 4)))
}

export function priceBandText(band: number): string {
  if (band <= 1) return 'Budget-friendly'
  if (band === 2) return 'Moderate'
  return 'Premium'
}

export function formatDietLabel(diet?: string): string {
  switch (diet) {
    case 'veg': return 'Vegetarian'
    case 'jain': return 'Jain'
    case 'eggetarian': return 'Eggetarian'
    case 'nonveg': return 'Non-veg'
    default: return 'All diets'
  }
}
