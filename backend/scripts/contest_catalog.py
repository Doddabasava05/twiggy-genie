"""Original fictional catalog for the public demo. No assessment files are read."""

CITIES = (
    ("Bengaluru", 12.97, 77.59), ("Chennai", 13.08, 80.27), ("Delhi", 28.61, 77.21),
    ("Hyderabad", 17.39, 78.49), ("Mumbai", 19.08, 72.88), ("Pune", 18.52, 73.86),
)
KITCHENS = (
    ("Cedar Tiffin", "South Indian"), ("Saffron Courtyard", "North Indian"),
    ("Paper Lantern Wok", "Chinese"), ("Mango Spoon", "Desserts"),
    ("Marigold Street Kitchen", "Street Food"),
)
NEIGHBORHOODS = ("Lakeside", "Orchard", "Market Square", "Garden Walk")
RECIPES = {
    "South Indian": ("Lemon Rice", "Coconut Idli", "Masala Dosa"),
    "North Indian": ("Jeera Rice", "Paneer Tikka", "Chana Bowl"),
    "Chinese": ("Ginger Rice", "Sesame Greens", "Pepper Noodles"),
    "Desserts": ("Mango Sorbet", "Coconut Pudding", "Cardamom Custard"),
    "Street Food": ("Corn Chaat", "Paneer Roll", "Lemon Potato Bowl"),
}


def catalog():
    restaurants, dishes = [], []
    for city, lat, lng in CITIES:
        for name, cuisine in KITCHENS:
            for zone in NEIGHBORHOODS:
                number = len(restaurants) + 1
                restaurant_id = f"SIMR{number:03}"
                restaurants.append(dict(
                    id=restaurant_id, name=f"{name} · {zone}", city=city, cuisine=cuisine,
                    description="Fictional restaurant for the offline ordering simulator.",
                    lat=lat + (number % 4) * .01, lng=lng, rating=4.1 + (number % 5) / 10,
                    open_hours="09:00-23:00", is_open=True, price_band=2,
                ))
                starters = [(label, "veg", False, ["dairy"] if "Paneer" in label or "Custard" in label else
                             ["sesame"] if "Sesame" in label else ["gluten"] if "Noodles" in label else [])
                            for label in RECIPES[cuisine]]
                # Each entry represents a separate fictional recipe and explicit diet/allergen labels.
                recipes = starters + [
                    ("Jain Cumin Rice", "veg", True, []), ("Jain Steamed Lentil Cakes", "veg", True, []),
                    ("Egg Herb Rice", "egg", False, ["egg"]), ("Roast Chicken Rice", "nonveg", False, []),
                    ("Peanut Crunch Salad", "veg", False, ["peanut"]),
                    ("Soy Glazed Tofu", "veg", False, ["soy"]), ("Prawn Pepper Rice", "nonveg", False, ["shellfish"]),
                    ("Mint Millet", "veg", True, []), ("Coconut Rice Bowl", "veg", False, []),
                    ("Crisp Okra", "veg", False, []), ("Roasted Pumpkin", "veg", True, []),
                    ("Cumin Peas", "veg", True, []), ("Tomato Lentils", "veg", False, []),
                    ("Carrot and Peas Bowl", "veg", False, []), ("Cardamom Rice Pudding", "veg", False, ["dairy"]),
                    ("Cashew Rice", "veg", False, ["tree_nut"]), ("Spiced Chickpeas", "veg", False, []),
                    ("Mustard Greens", "veg", False, ["mustard"]), ("Egg Omelette", "egg", False, ["egg"]),
                    ("Herb Fish Bowl", "nonveg", False, ["fish"]), ("Cucumber Millet Salad", "veg", True, []),
                    ("Banquet Vegetable Platter", "veg", False, ["dairy", "gluten"]),
                ]
                for index, (dish, diet, jain, allergens) in enumerate(recipes):
                    dishes.append(dict(
                        id=f"SIMD{len(dishes)+1:04}", restaurant_id=restaurant_id, name=dish,
                        veg_type=diet, jain_friendly=jain, allergens=allergens, spice_level=index % 4,
                        price=749 if index == 24 else 99 + 11 * index, prep_minutes=10 + index % 12, rating=4.3,
                    ))
    assert len(restaurants) == 120 and len(dishes) == 3000
    return {"restaurants": restaurants, "dishes": dishes}
