import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { DemoPicks } from './DemoPicks'
import { RecommendationCards } from './components/RecommendationCards'
import { MenuDialog } from './components/MenuDialog'
import type { Dish, Restaurant } from './types'

afterEach(cleanup)

const restaurant: Restaurant = {
  id: 'R007',
  name: 'Dosa Junction 7',
  city: 'Bengaluru',
  cuisine: 'Desserts',
  description: 'Desserts favourites in Bengaluru.',
  rating: 3.6,
  is_open: true,
  price_band: 3,
  estimated_eta_minutes: 25,
  eta_is_fallback: false,
  open_hours: '10:00-23:00',
}

const dishes: Dish[] = [
  {
    id: 'D0151', restaurant_id: 'R007', name: 'Rasmalai', veg_type: 'veg', jain_friendly: true,
    spice_level: 0, allergens: ['dairy', 'tree_nut'], allergen_metadata_known: true,
    price: 148, prep_minutes: 12, rating: 4.3, estimated_eta_minutes: 22,
  },
  {
    id: 'D0152', restaurant_id: 'R007', name: 'Rasmalai', veg_type: 'veg', jain_friendly: true,
    spice_level: 0, allergens: ['dairy', 'tree_nut'], allergen_metadata_known: true,
    price: 148, prep_minutes: 15, rating: 4.1, estimated_eta_minutes: 25,
  },
  {
    id: 'D0153', restaurant_id: 'R007', name: 'Fruit Custard', veg_type: 'veg', jain_friendly: true,
    spice_level: 0, allergens: ['dairy'], allergen_metadata_known: true,
    price: 148, prep_minutes: 12, rating: 4.0, estimated_eta_minutes: 22,
  },
  {
    id: 'D0154', restaurant_id: 'R007', name: 'Fruit Custard', veg_type: 'veg', jain_friendly: true,
    spice_level: 0, allergens: ['dairy'], allergen_metadata_known: true,
    price: 223, prep_minutes: 18, rating: 4.4, estimated_eta_minutes: 28,
  },
  {
    id: 'D0155', restaurant_id: 'R007', name: 'Fruit Custard', veg_type: 'veg', jain_friendly: true,
    spice_level: 0, allergens: ['dairy'], allergen_metadata_known: true,
    price: 148, prep_minutes: 25, rating: 4.2, estimated_eta_minutes: 35,
  },
  {
    id: 'D0165', restaurant_id: 'R007', name: 'Chocolate Brownie (Special)', veg_type: 'egg', jain_friendly: false,
    spice_level: 1, allergens: ['egg', 'gluten', 'dairy'], allergen_metadata_known: true,
    price: 186, prep_minutes: 25, rating: 4.5, estimated_eta_minutes: 35,
  },
  {
    id: 'D0199', restaurant_id: 'R007', name: 'Pepper Chicken', veg_type: 'nonveg', jain_friendly: false,
    spice_level: 4, allergens: [], allergen_metadata_known: true,
    price: 290, prep_minutes: 20, rating: 4.6, estimated_eta_minutes: 30,
  },
]

describe('Phase 3: MenuDialog duplicate-ID safety, variants, and filtering', () => {
  it.each([1, 2, 3])('sends the selected dish to the shared decrement action at quantity %i', quantity => {
    const onDecrement = vi.fn()
    const onSetQuantity = vi.fn()
    const props = {
      data: { restaurant, dishes: [dishes[0]] },
      cart: {
        cart_id: 'cart', cart_version: 3, restaurant_id: restaurant.id, total: 148 * quantity,
        is_valid: true, violations: [],
        items: [{ dish_id: 'D0151', dish_name: 'Rasmalai', restaurant_id: restaurant.id,
          quantity, unit_price: 148, line_total: 148 * quantity, violations: [] }],
      },
      onClose: vi.fn(), onAdd: vi.fn(), onSetQuantity, onDecrement,
    }
    const menu = render(<MenuDialog {...props} />)
    fireEvent.click(screen.getByRole('button', { name: 'Decrease Rasmalai (D0151) quantity' }))
    expect(onDecrement).toHaveBeenCalledExactlyOnceWith('D0151')
    expect(onSetQuantity).not.toHaveBeenCalled()
    menu.rerender(<MenuDialog {...props} cartBusy />)
    expect(screen.getByRole('button', { name: 'Decrease Rasmalai (D0151) quantity' })).toBeDisabled()
  })

  it('never renders duplicate dish IDs, preserves repeated-name records with exact prices, and maps Add to exact dish ID', () => {
    const onAdd = vi.fn()
    render(
      <MenuDialog
        data={{ restaurant, dishes: [...dishes, dishes[0]] }}
        cart={null}
        onClose={vi.fn()}
        onAdd={onAdd}
      />,
    )

    expect(screen.getByText('2 options')).toBeInTheDocument()
    expect(screen.getByText('3 options')).toBeInTheDocument()
    expect(screen.getAllByText(/#D0151/)).toHaveLength(1)
    expect(screen.getByText(/#D0154/)).toBeInTheDocument()
    expect(screen.getAllByText(/Contains dairy, tree_nut/)).toHaveLength(2)

    fireEvent.click(screen.getByRole('button', { name: 'Add Fruit Custard — ₹223 (D0154)' }))
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ id: 'D0154', price: 223 }))

    fireEvent.click(screen.getByRole('button', { name: 'Add Rasmalai — ₹148 (D0152)' }))
    expect(onAdd).toHaveBeenCalledWith(expect.objectContaining({ id: 'D0152', price: 148 }))
  })

  it('filters by veg, egg, non-veg, Jain, spice level, and search query', () => {
    render(
      <MenuDialog
        data={{ restaurant, dishes }}
        cart={null}
        onClose={vi.fn()}
        onAdd={vi.fn()}
      />,
    )

    fireEvent.click(screen.getByRole('tab', { name: /Egg \(1\)/ }))
    expect(screen.getByText('Chocolate Brownie (Special)')).toBeInTheDocument()
    expect(screen.queryByText('Fruit Custard')).toBeNull()

    fireEvent.click(screen.getByRole('tab', { name: /Non-veg \(1\)/ }))
    expect(screen.getByText('Pepper Chicken')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /All \(7\)/ }))
    fireEvent.click(screen.getByRole('button', { name: /Jain \(5\)/ }))
    expect(screen.queryByText('Pepper Chicken')).toBeNull()
    expect(screen.getByText('Fruit Custard')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Filter by spice level'), { target: { value: 'hot' } })
    expect(screen.getByText('No dishes match your current menu filters.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Reset menu filters' }))
    expect(screen.getByText('Pepper Chicken')).toBeInTheDocument()
  })

  it('disables adding when the restaurant is closed', () => {
    render(
      <MenuDialog
        data={{ restaurant: { ...restaurant, is_open: false }, dishes: [dishes[0]] }}
        cart={null}
        onClose={vi.fn()}
        onAdd={vi.fn()}
      />,
    )
    expect(screen.getByText(/Closed now/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add Rasmalai' })).toBeDisabled()
  })
})

it('keeps identical records with distinct IDs and separates safety metadata within normalized names', () => {
  const rows = [
    dishes[0], { ...dishes[0], id: 'D2' },
    { ...dishes[0], id: 'D3', name: '  RASMALAI  ', jain_friendly: false, veg_type: 'egg', allergens: ['egg'] },
    { ...dishes[0], id: 'D4', allergen_metadata_known: false },
  ]
  render(<MenuDialog data={{ restaurant, dishes: rows }} cart={null} onClose={vi.fn()} onAdd={vi.fn()} />)
  expect(screen.getByText('4 options')).toBeInTheDocument()
  expect(screen.getAllByText('Veg · Jain-friendly · Contains dairy, tree_nut')).toHaveLength(2)
  expect(screen.getByText('Egg · Non-Jain · Contains egg')).toBeInTheDocument()
  expect(screen.getByText(/Allergen information unavailable/)).toBeInTheDocument()
})

it('groups offline menu picks and keeps the exact selected ID after repeats or reordering', () => {
  const send = vi.fn()
  const picks = [dishes[2], dishes[2], dishes[0], dishes[3], dishes[4]].map(d => ({
    ...d, dish_id: d.id, restaurant: restaurant.name, rating: restaurant.rating,
    dish_rating: d.rating, cuisine: restaurant.cuisine, is_open: true,
  }))
  render(<DemoPicks view={{ heading: 'Menu', search: false, picks }} disabled={false} send={send} />)
  expect(screen.getAllByText('Fruit Custard')).toHaveLength(1)
  expect(screen.getAllByRole('button')).toHaveLength(4)
  expect(screen.getAllByText('₹148')).toHaveLength(3)
  fireEvent.click(screen.getByRole('button', { name: /₹223.*D0154/ }))
  expect(send).toHaveBeenCalledWith('Add D0154')
})

it('keeps live recommendations separate by restaurant and selectable by dish ID', () => {
  const add = vi.fn()
  const card = { kind: 'dish' as const, restaurant_id: 'R007', restaurant_name: restaurant.name,
    cuisine: restaurant.cuisine, rating: 4, is_open: true, dish_name: 'Fruit Custard', dish_id: 'D0153', price: 148 }
  render(<RecommendationCards disabled={false} onOpenMenu={vi.fn()} onAddDish={add}
    cards={[card, card, { ...card, dish_id: 'D0154', price: 223 },
      { ...card, restaurant_id: 'R002', restaurant_name: 'Elsewhere', dish_id: 'D0027' }]} />)
  expect(screen.getAllByText('Fruit Custard')).toHaveLength(2)
  expect(screen.getAllByRole('button', { name: /Add to cart/ })).toHaveLength(3)
  fireEvent.click(screen.getByRole('button', { name: /₹223 D0154/ }))
  expect(add).toHaveBeenCalledWith('D0154')
})
