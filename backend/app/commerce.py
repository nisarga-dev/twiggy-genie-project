import hashlib
import json
import math
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from .auth import get_current_user, serialize_user
from .db import get_db
from .models import CartItem, Dish, Order, OrderConfirmation, Restaurant, User
from .guardrails import (
    check_dish_compliance,
    requires_high_value_reconfirm,
    sanitize_restaurant_text,
)

router = APIRouter(prefix="/api", tags=["commerce"])

ORDER_STATES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))

def travel_minutes(user: User, r: Restaurant) -> int:
    km = haversine_km(user.lat, user.lng, r.lat, r.lng)
    # ~22 km/h average urban delivery speed + 5 min pickup buffer
    return max(8, int(round((km / 22.0) * 60)) + 5)

def compute_cart_hash(items: list[CartItem]) -> str:
    payload = sorted(
        [{"dish_id": i.dish_id, "restaurant_id": i.restaurant_id, "qty": i.quantity} for i in items],
        key=lambda x: (x["restaurant_id"], x["dish_id"]),
    )
    return hashlib.sha256(json.dumps(payload).encode("utf-8")).hexdigest()

def serialize_restaurant(r: Restaurant, user: User) -> dict:
    travel = travel_minutes(user, r)
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "description": sanitize_restaurant_text(r.description),
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "travel_minutes": travel,
        "estimated_eta_minutes": travel + 15,
    }

def serialize_dish(d: Dish, r: Optional[Restaurant], user: User) -> dict:
    travel = travel_minutes(user, r) if r else 15
    ok, reason = check_dish_compliance(user, d)
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "restaurant_name": r.name if r else d.restaurant_id,
        "restaurant_open": r.is_open if r else True,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": d.allergens or [],
        "price": d.price,
        "prep_minutes": d.prep_minutes,
        "estimated_eta_minutes": d.prep_minutes + travel,
        "rating": d.rating,
        "compliant": ok,
        "compliance_reason": reason,
    }

def build_cart_summary(db: Session, user: User) -> dict:
    rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    items = []
    subtotal = 0
    restaurant_ids = set()
    for row in rows:
        dish = db.query(Dish).filter(Dish.id == row.dish_id).first()
        rest = db.query(Restaurant).filter(Restaurant.id == row.restaurant_id).first()
        if not dish:
            continue
        line_total = dish.price * row.quantity
        subtotal += line_total
        restaurant_ids.add(row.restaurant_id)
        items.append({
            "cart_item_id": row.id,
            "restaurant_id": row.restaurant_id,
            "restaurant_name": rest.name if rest else row.restaurant_id,
            "is_open": rest.is_open if rest else True,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "quantity": row.quantity,
            "unit_price": dish.price,
            "line_total": line_total,
            "prep_minutes": dish.prep_minutes,
        })
    return {
        "items": items,
        "item_count": sum(i["quantity"] for i in items),
        "subtotal": subtotal,
        "budget": user.budget,
        "over_budget": subtotal > user.budget,
        "requires_high_value_reconfirm": subtotal > 2000,
        "restaurant_ids": sorted(restaurant_ids),
        "cart_hash": compute_cart_hash(rows),
    }

# --- Service-layer helpers (shared by REST routes & MCP tools) ---

def svc_search_restaurants(
    db: Session,
    user: User,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    include_closed: bool = False,
) -> list[dict]:
    q = db.query(Restaurant)
    target_city = city or user.city
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city.strip()}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if not include_closed:
        q = q.filter(Restaurant.is_open.is_(True))

    restaurants = q.all()
    results = []
    for r in restaurants:
        dishes = db.query(Dish).filter(Dish.restaurant_id == r.id).all()
        compliant_dishes = [d for d in dishes if check_dish_compliance(user, d)[0]]
        if jain_only:
            compliant_dishes = [d for d in compliant_dishes if d.jain_friendly]
        elif veg_only:
            compliant_dishes = [d for d in compliant_dishes if d.veg_type == "veg"]
        if max_price is not None:
            compliant_dishes = [d for d in compliant_dishes if d.price <= max_price]
        if (veg_only or jain_only or max_price is not None) and not compliant_dishes:
            continue

        info = serialize_restaurant(r, user)
        if compliant_dishes:
            min_prep = min(d.prep_minutes for d in compliant_dishes)
            info["estimated_eta_minutes"] = min_prep + info["travel_minutes"]
            info["matching_dishes_count"] = len(compliant_dishes)
        if max_eta_minutes is not None and info["estimated_eta_minutes"] > max_eta_minutes:
            continue
        results.append(info)

    results.sort(key=lambda x: (-x["rating"], x["estimated_eta_minutes"]))
    return results[:25]

def svc_get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    max_spice: Optional[int] = None,
    max_price: Optional[int] = None,
) -> dict:
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not rest:
        raise ValueError(f"Restaurant {restaurant_id} not found")
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id).all()
    menu = []
    blocked_count = 0
    for d in dishes:
        ok, reason = check_dish_compliance(user, d)
        if not ok:
            blocked_count += 1
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        if max_price is not None and d.price > max_price:
            continue
        menu.append(serialize_dish(d, rest, user))
    return {
        "restaurant": serialize_restaurant(rest, user),
        "dishes": menu,
        "blocked_by_guardrails": blocked_count,
    }

def svc_add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    if quantity < 1:
        raise ValueError("Quantity must be at least 1")
    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise ValueError(f"Dish {dish_id} not found")
    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest or not rest.is_open:
        raise ValueError(f"Restaurant {dish.restaurant_id} is closed and cannot take orders")

    ok, reason = check_dish_compliance(user, dish)
    if not ok:
        raise ValueError(f"Guardrail blocked dish {dish.name} ({dish.id}): {reason}")

    existing = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing:
        existing.quantity += quantity
    else:
        db.add(CartItem(
            user_id=user.id,
            restaurant_id=dish.restaurant_id,
            dish_id=dish.id,
            quantity=quantity,
        ))
    db.commit()
    return build_cart_summary(db, user)

def svc_preview_order(db: Session, user: User) -> dict:
    cart = build_cart_summary(db, user)
    if not cart["items"]:
        raise ValueError("Cart is empty")
    for item in cart["items"]:
        if not item["is_open"]:
            raise ValueError(f"Restaurant {item['restaurant_name']} is closed")
        dish = db.query(Dish).filter(Dish.id == item["dish_id"]).first()
        if dish:
            ok, reason = check_dish_compliance(user, dish)
            if not ok:
                raise ValueError(f"Guardrail violation in cart: {reason}")

    ttl = int(os.getenv("CONFIRMATION_TTL_SECONDS", "300"))
    expires_at = utcnow() + timedelta(seconds=ttl)
    conf_id = f"conf_{secrets.token_hex(8)}"
    conf = OrderConfirmation(
        confirmation_id=conf_id,
        user_id=user.id,
        cart_hash=cart["cart_hash"],
        total_amount=cart["subtotal"],
        expires_at=expires_at.isoformat(),
        used=False,
    )
    db.add(conf)
    db.commit()
    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "total_amount": cart["subtotal"],
        "requires_high_value_reconfirm": cart["subtotal"] > 2000,
        "cart": cart,
    }

def svc_place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict:
    if not confirmation_id:
        raise ValueError("confirmation_id is required from preview_order")
    conf = (
        db.query(OrderConfirmation)
        .filter(
            OrderConfirmation.confirmation_id == confirmation_id,
            OrderConfirmation.user_id == user.id,
        )
        .first()
    )
    if not conf:
        raise ValueError("Invalid confirmation_id for this user")
    if conf.used:
        raise ValueError("confirmation_id has already been used")
    if datetime.fromisoformat(conf.expires_at) < utcnow():
        raise ValueError("confirmation_id has expired; call preview_order again")

    cart = build_cart_summary(db, user)
    if not cart["items"]:
        raise ValueError("Cart is empty")
    if cart["cart_hash"] != conf.cart_hash:
        raise ValueError("Cart changed since preview_order; call preview_order again")
    if requires_high_value_reconfirm(cart["subtotal"], confirm_high_value):
        raise ValueError(
            f"Order total ₹{cart['subtotal']} exceeds ₹2,000. Explicit re-confirmation required."
        )

    for item in cart["items"]:
        if not item["is_open"]:
            raise ValueError(f"Restaurant {item['restaurant_name']} is closed")

    primary_rest_id = cart["items"][0]["restaurant_id"]
    order_id = f"ord_{secrets.token_hex(6)}"
    now_iso = utcnow().isoformat()
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=primary_rest_id,
        items_json=cart["items"],
        total_amount=cart["subtotal"],
        status="PLACED",
        created_at=now_iso,
        updated_at=now_iso,
    )
    conf.used = True
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.add(order)
    db.commit()
    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "restaurant_id": order.restaurant_id,
        "items": order.items_json,
        "created_at": order.created_at,
    }

def svc_track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise ValueError(f"Order {order_id} not found")
    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant_id": order.restaurant_id,
        "total_amount": order.total_amount,
        "items": order.items_json,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
    }

def svc_cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise ValueError(f"Order {order_id} not found")
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        raise ValueError(f"Cannot cancel order in state {order.status}")
    order.status = "CANCELLED"
    order.updated_at = utcnow().isoformat()
    db.commit()
    return {"order_id": order.id, "status": order.status}

def advance_orders_simulation(db: Session) -> int:
    active = db.query(Order).filter(Order.status.in_(ORDER_STATES[:-1])).all()
    changed = 0
    for order in active:
        idx = ORDER_STATES.index(order.status)
        order.status = ORDER_STATES[idx + 1]
        order.updated_at = utcnow().isoformat()
        changed += 1
    db.commit()
    return changed

# --- REST endpoints ---

class ProfileUpdate(BaseModel):
    city: Optional[str] = None
    address: Optional[str] = None
    diet: Optional[str] = None
    allergens: Optional[list[str]] = None
    budget: Optional[int] = None

class AddCartReq(BaseModel):
    dish_id: str
    quantity: int = 1

class PlaceOrderReq(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False

@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    return serialize_user(user)

@router.patch("/profile")
def update_profile(req: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.city is not None:
        user.city = req.city
    if req.address is not None:
        user.address = req.address
    if req.diet is not None:
        user.diet = req.diet
    if req.allergens is not None:
        user.allergens = [a.lower().strip() for a in req.allergens]
    if req.budget is not None:
        user.budget = req.budget
    db.commit()
    return serialize_user(user)

@router.get("/restaurants")
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    include_closed: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return svc_search_restaurants(
        db, user, city, cuisine, veg_only, jain_only, max_price, min_rating, max_eta_minutes, include_closed
    )

@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(
    restaurant_id: str,
    max_spice: Optional[int] = None,
    max_price: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return svc_get_menu(db, user, restaurant_id, max_spice, max_price)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.get("/cart")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_cart_summary(db, user)

@router.post("/cart/items")
def add_cart_item(req: AddCartReq, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return svc_add_to_cart(db, user, req.dish_id, req.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/cart/items/{cart_item_id}")
def delete_cart_item(cart_item_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(CartItem).filter(CartItem.id == cart_item_id, CartItem.user_id == user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Cart item not found")
    db.delete(row)
    db.commit()
    return build_cart_summary(db, user)

@router.post("/orders/preview")
def preview_order_route(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return svc_preview_order(db, user)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/orders")
def place_order_route(req: PlaceOrderReq, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return svc_place_order(db, user, req.confirmation_id, req.confirm_high_value)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/orders")
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.query(Order).filter(Order.user_id == user.id).order_by(Order.created_at.desc()).all()
    return [
        {
            "order_id": o.id,
            "status": o.status,
            "restaurant_id": o.restaurant_id,
            "total_amount": o.total_amount,
            "items": o.items_json,
            "created_at": o.created_at,
        }
        for o in orders
    ]

@router.get("/orders/{order_id}")
def get_order_route(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return svc_track_order(db, user, order_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.post("/orders/{order_id}/cancel")
def cancel_order_route(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return svc_cancel_order(db, user, order_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/simulator/tick")
def simulator_tick(db: Session = Depends(get_db)):
    return {"advanced_orders": advance_orders_simulation(db)}