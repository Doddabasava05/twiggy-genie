export type User = { id: string; email: string }
export type AuthResult = { token: string; user: User }
export type Profile = { diet: 'veg' | 'jain' | 'eggetarian' | 'nonveg'; allergens: string[]; city: string; default_budget: number | null }
export type Address = { id: number; label: string; address_text: string; city: string; latitude: number | null; longitude: number | null; is_default: boolean }
export type MatchedDish = { id: string; name: string; price: number }
export type SortBy = 'recommended' | 'rating' | 'eta'
export type SpiceBand = 'all' | 'mild' | 'medium' | 'hot'
export type DietMode = 'all' | 'veg' | 'jain' | 'eggetarian' | 'nonveg'
export type DiscoveryFilters = {
  query: string
  cuisine: string
  minRating: number | null
  priceBand: number | null
  maxDishPrice: number | null
  vegetarianOnly: boolean
  jainOnly: boolean
  dietMode: DietMode
  spiceBand: SpiceBand
  sortBy: SortBy
}
export type Restaurant = { id: string; name: string; city: string; cuisine: string; description: string; rating: number; is_open: boolean; price_band: number; estimated_eta_minutes: number; eta_is_fallback: boolean; open_hours?: string; matched_dishes?: MatchedDish[] }
export type Dish = { id: string; restaurant_id: string; name: string; veg_type: string; jain_friendly: boolean; allergens: string[]; allergen_metadata_known: boolean; price: number; prep_minutes: number; estimated_eta_minutes: number; spice_level?: number; rating?: number; eta_is_fallback?: boolean }
export type CartLine = { dish_id: string; dish_name: string; restaurant_id: string; quantity: number; unit_price: number; line_total: number; violations: string[] }
export type Cart = { cart_id: string | null; cart_version: number | null; restaurant_id: string | null; items: CartLine[]; total: number; is_valid: boolean; violations: string[] }
export type Preview = Cart & { cart_id: string; cart_version: number; restaurant_id: string; preparation_minutes: number; estimated_eta_minutes: number; eta_is_fallback: boolean; is_fallback_address: boolean; high_value_acknowledgement_required: boolean; high_value_warning: string | null; acknowledgement_id: string | null; confirmation_id: string | null; confirmation_expires_at?: string | null }
export type Order = {
  id: string
  status: string
  total: number
  restaurant_id: string
  restaurant_name?: string
  created_at?: string
  items: Array<{ dish_id?: string; dish_name: string; quantity: number; unit_price: number; line_total: number }>
  address_snapshot?: { label?: string; address_text?: string; city?: string; is_fallback_address?: boolean }
  is_fallback_address?: boolean
  eta_minutes: number | null
  eta_is_fallback?: boolean
  status_events: Array<{ status: string; occurred_at: string }>
}
export type DishDetails = {
  veg_type?: string | null
  jain_friendly?: boolean | null
  allergens?: string[] | null
  allergen_metadata_known?: boolean | null
  prep_minutes?: number | null
  spice_level?: number | null
  dish_rating?: number | null
}
export type DemoPick = DishDetails & {
  dish_id: string; name: string; price: number
  restaurant_id: string; restaurant: string; cuisine: string; rating: number; is_open: boolean
}
export type RecommendationCard = DishDetails & {
  kind: 'restaurant' | 'dish'
  restaurant_id: string
  restaurant_name: string
  cuisine: string
  rating: number
  is_open: boolean
  price_band?: number | null
  estimated_eta_minutes?: number | null
  eta_is_fallback?: boolean
  dish_id?: string | null
  dish_name?: string | null
  price?: number | null
  match_reason?: string
}
export type DemoView = { heading: string; picks: DemoPick[]; search: boolean; order_id?: string | null }
export type ChatMessage = { demo?: DemoView; recommendations?: RecommendationCard[]; role: 'user' | 'assistant'; content: string }
export type Trace = { type: string; tool: string; status?: 'complete' | 'error' }
export type AgentReply = { demo?: DemoView; recommendations?: RecommendationCard[]; conversation_id: string; response: string; traces: Trace[]; usage?: { prompt_tokens: number; candidate_tokens: number; thoughts_tokens: number; total_tokens: number } }
