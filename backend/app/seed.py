import json
from pathlib import Path
from sqlalchemy.orm import Session
from .models import Restaurant, Dish

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

def seed_database(db: Session) -> dict:
    rest_path = DATA_DIR / "restaurants.json"
    dish_path = DATA_DIR / "dishes.json"

    restaurants = json.loads(rest_path.read_text(encoding="utf-8"))
    dishes = json.loads(dish_path.read_text(encoding="utf-8"))

    existing_r = {r.id for r in db.query(Restaurant.id).all()}
    added_r = 0
    for r in restaurants:
        if r["id"] not in existing_r:
            db.add(Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r.get("rating", 4.0)),
                open_hours=r.get("open_hours", "10:00-23:00"),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            ))
            added_r += 1

    db.flush()

    existing_d = {d.id for d in db.query(Dish.id).all()}
    added_d = 0
    for d in dishes:
        if d["id"] not in existing_d:
            allergens = d.get("allergens") or []
            if isinstance(allergens, str):
                allergens = [a.strip().lower() for a in allergens.split(";") if a.strip()]
            else:
                allergens = [str(a).strip().lower() for a in allergens if str(a).strip()]
            db.add(Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 2)),
                allergens=allergens,
                price=int(d["price"]),
                prep_minutes=int(d.get("prep_minutes", 15)),
                rating=float(d.get("rating", 4.0)),
            ))
            added_d += 1

    db.commit()
    return {"restaurants_added": added_r, "dishes_added": added_d}