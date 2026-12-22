from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Float, Boolean, Text, ForeignKey, JSON
from .db import Base

def utcnow():
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    city = Column(String, default="Pune")
    address = Column(String, default="Pune, Maharashtra")
    lat = Column(Float, default=18.5204)
    lng = Column(Float, default=73.8567)
    diet = Column(String, default="veg")          # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, default=list)       # e.g. ["peanut"]
    budget = Column(Integer, default=500)
    is_eval_user = Column(Boolean, default=False)

class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True)        # R001..R120
    name = Column(String, nullable=False)
    city = Column(String, index=True, nullable=False)
    cuisine = Column(String, index=True, nullable=False)
    description = Column(Text, default="")
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, default=4.0)
    open_hours = Column(String, default="10:00-23:00")
    is_open = Column(Boolean, default=True)
    price_band = Column(Integer, default=2)

class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True)        # D0001..D3000
    restaurant_id = Column(String, ForeignKey("restaurants.id"), index=True, nullable=False)
    name = Column(String, nullable=False)
    veg_type = Column(String, nullable=False)    # veg | egg | nonveg
    jain_friendly = Column(Boolean, default=False)
    spice_level = Column(Integer, default=2)
    allergens = Column(JSON, default=list)
    price = Column(Integer, nullable=False)
    prep_minutes = Column(Integer, default=15)
    rating = Column(Float, default=4.0)

class CartItem(Base):
    __tablename__ = "cart_items"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    dish_id = Column(String, ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, default=1, nullable=False)

class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    confirmation_id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    cart_hash = Column(String, nullable=False)
    total_amount = Column(Integer, nullable=False)
    expires_at = Column(String, nullable=False)  # ISO UTC string
    used = Column(Boolean, default=False)

class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    items_json = Column(JSON, nullable=False)
    total_amount = Column(Integer, nullable=False)
    status = Column(String, default="PLACED")    # PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    created_at = Column(String, default=lambda: utcnow().isoformat())
    updated_at = Column(String, default=lambda: utcnow().isoformat())