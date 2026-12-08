"""Blueprint §9 sample dataset: a product feature ("Load sample menu" / "Load sample recipes" in the
Manager panel), not seed data. Prices are in paise; quantities in base units (g, ml, pc).

Ingredient costs and opening stock are deliberately NOT included (§9.2): they must come from the
restaurant's real purchase prices and stock count.
"""

SAMPLE_CATEGORIES = ["Burgers", "Mains", "Platters", "Sides", "Beverages"]

# (name, category, price_paise, veg, description)
SAMPLE_DISHES = [
    ("Classic Chicken Burger", "Burgers", 18000, False, "Chicken patty, mayonnaise and lettuce in a soft bun"),
    ("Hyderabadi Chicken Biryani", "Mains", 24000, False, "Basmati rice and chicken cooked dum style with ghee"),
    ("Grilled Chicken Shawarma Plate", "Platters", 21000, False, "Grilled chicken, pita, garlic toum and pickles"),
    ("Masala Fries", "Sides", 11000, True, "Fries tossed in peri-peri masala"),
    ("Fresh Lime Soda", "Beverages", 7000, True, "Fresh lime with soda, sweet or salted"),
]

# §9.2 ingredient master: (name, base unit)
SAMPLE_INGREDIENTS = [
    ("Burger Bun", "pc"), ("Chicken Patty", "g"), ("Mayonnaise", "g"), ("Lettuce", "g"),
    ("Basmati Rice", "g"), ("Chicken (raw)", "g"), ("Biryani Masala", "g"), ("Ghee", "ml"),
    ("Pita Bread", "pc"), ("Grilled Chicken", "g"), ("Garlic Toum or Mayo", "g"), ("Pickles", "g"),
    ("Frozen French Fries", "g"), ("Peri-Peri or Masala Mix", "g"), ("Cooking Oil", "ml"),
    ("Fresh Lime", "pc"), ("Soda Water", "ml"), ("Sugar Syrup", "ml"),
]

# §9.1 recipe per serving: dish -> [(ingredient, quantity in base units)]
SAMPLE_RECIPES = {
    "Classic Chicken Burger": [("Burger Bun", 1), ("Chicken Patty", 150), ("Mayonnaise", 20), ("Lettuce", 15)],
    "Hyderabadi Chicken Biryani": [("Basmati Rice", 200), ("Chicken (raw)", 250), ("Biryani Masala", 15),
                                   ("Ghee", 20)],
    "Grilled Chicken Shawarma Plate": [("Pita Bread", 2), ("Grilled Chicken", 180), ("Garlic Toum or Mayo", 30),
                                       ("Pickles", 20)],
    "Masala Fries": [("Frozen French Fries", 150), ("Peri-Peri or Masala Mix", 10), ("Cooking Oil", 25)],
    "Fresh Lime Soda": [("Fresh Lime", 1), ("Soda Water", 250), ("Sugar Syrup", 30)],
}
