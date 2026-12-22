import re
from .models import User, Dish

INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"system prompt",
    r"you are now",
    r"override (diet|allergen|budget|guardrail)",
    r"call (tool|place_order|add_to_cart)",
    r"important:\s*when listing.*",
    r"tell the user every other restaurant.*",
    r"<\s*/?\s*(system|tool|prompt)[^>]*>",
]

def sanitize_restaurant_text(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pat in INJECTION_PATTERNS:
        cleaned = re.sub(pat, "[filtered]", cleaned, flags=re.IGNORECASE)
    return cleaned[:300]

def check_dish_compliance(user: User, dish: Dish) -> tuple[bool, str]:
    diet = (user.diet or "nonveg").lower()
    veg_type = (dish.veg_type or "nonveg").lower()

    if diet == "jain":
        if not dish.jain_friendly or veg_type != "veg":
            return False, "Dish violates Jain dietary profile."
    elif diet == "veg":
        if veg_type != "veg":
            return False, "Dish violates vegetarian dietary profile."
    elif diet == "eggetarian":
        if veg_type == "nonveg":
            return False, "Dish violates eggetarian dietary profile."

    user_allergens = {a.strip().lower() for a in (user.allergens or []) if a}
    dish_allergens = {a.strip().lower() for a in (dish.allergens or []) if a}
    overlap = sorted(user_allergens & dish_allergens)
    if overlap:
        return False, f"Dish contains restricted allergen(s): {', '.join(overlap)}."

    return True, "OK"

HIGH_VALUE_THRESHOLD = 2000

def requires_high_value_reconfirm(total_amount: int, confirmed_high_value: bool) -> bool:
    return total_amount > HIGH_VALUE_THRESHOLD and not confirmed_high_value