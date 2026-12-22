import contextvars
from typing import Optional
from mcp.server.fastmcp import FastMCP
from .commerce import (
    build_cart_summary,
    svc_add_to_cart,
    svc_cancel_order,
    svc_get_menu,
    svc_place_order,
    svc_preview_order,
    svc_search_restaurants,
    svc_track_order,
)
from .db import SessionLocal
from .models import User

current_mcp_token: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_mcp_token", default=None
)

mcp = FastMCP("Twiggy Genie MCP", stateless_http=True, json_response=True)

def _user_and_db() -> tuple[User, object]:
    token = current_mcp_token.get()
    db = SessionLocal()
    if not token:
        db.close()
        raise PermissionError("Missing Bearer token for MCP request")
    user = db.query(User).filter(User.token == token).first()
    if not user:
        db.close()
        raise PermissionError("Invalid Bearer token")
    return user, db

@mcp.tool()
def search_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
) -> dict:
    """Search open Twiggy restaurants with filters and delivery ETA."""
    user, db = _user_and_db()
    try:
        rows = svc_search_restaurants(
            db, user, city, cuisine, veg_only, jain_only, max_price, min_rating, max_eta_minutes
        )
        return {"restaurants": rows}
    finally:
        db.close()

@mcp.tool()
def get_menu(
    restaurant_id: str,
    max_spice: Optional[int] = None,
    max_price: Optional[int] = None,
) -> dict:
    """Fetch a restaurant menu filtered by the user's diet and allergens."""
    user, db = _user_and_db()
    try:
        return svc_get_menu(db, user, restaurant_id, max_spice, max_price)
    finally:
        db.close()

@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    """Add a compliant dish from an open restaurant to the authenticated user's cart."""
    user, db = _user_and_db()
    try:
        return svc_add_to_cart(db, user, dish_id, quantity)
    finally:
        db.close()

@mcp.tool()
def view_cart() -> dict:
    """View the authenticated user's current cart and budget status."""
    user, db = _user_and_db()
    try:
        return build_cart_summary(db, user)
    finally:
        db.close()

@mcp.tool()
def preview_order() -> dict:
    """Generate a short-lived confirmation_id for the current cart before ordering."""
    user, db = _user_and_db()
    try:
        return svc_preview_order(db, user)
    finally:
        db.close()

@mcp.tool()
def place_order(confirmation_id: str, confirm_high_value: bool = False) -> dict:
    """Place an order using a valid, unexpired confirmation_id from preview_order."""
    user, db = _user_and_db()
    try:
        return svc_place_order(db, user, confirmation_id, confirm_high_value)
    finally:
        db.close()

@mcp.tool()
def track_order(order_id: str) -> dict:
    """Track the current lifecycle status of an order belonging to the user."""
    user, db = _user_and_db()
    try:
        return svc_track_order(db, user, order_id)
    finally:
        db.close()

@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel an order if it has not yet been dispatched."""
    user, db = _user_and_db()
    try:
        return svc_cancel_order(db, user, order_id)
    finally:
        db.close()