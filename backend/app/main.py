import asyncio
import contextlib
import json
from typing import Any
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from dotenv import load_dotenv

load_dotenv()

from .auth import router as auth_router
from .commerce import (
    advance_orders_simulation,
    build_cart_summary,
    router as commerce_router,
    svc_add_to_cart,
    svc_cancel_order,
    svc_get_menu,
    svc_place_order,
    svc_preview_order,
    svc_search_restaurants,
    svc_track_order,
)
from .db import Base, SessionLocal, engine
from .models import User
from .seed import seed_database


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    async def _sim_loop():
        while True:
            await asyncio.sleep(30)
            s = SessionLocal()
            try:
                advance_orders_simulation(s)
            finally:
                s.close()

    sim_task = asyncio.create_task(_sim_loop())
    try:
        yield
    finally:
        sim_task.cancel()


app = FastAPI(title="Twiggy Genie API & MCP", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(commerce_router)


@app.get("/health")
def health():
    return {"status": "ok"}


TOOL_SCHEMAS = [
    {
        "name": "search_restaurants",
        "description": "Search open Twiggy restaurants with filters and delivery ETA.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "cuisine": {"type": "string"},
                "veg_only": {"type": "boolean", "default": False},
                "jain_only": {"type": "boolean", "default": False},
                "max_price": {"type": "integer"},
                "min_rating": {"type": "number"},
                "max_eta_minutes": {"type": "integer"},
            },
        },
    },
    {
        "name": "get_menu",
        "description": "Fetch a restaurant menu filtered by user diet and allergens.",
        "inputSchema": {
            "type": "object",
            "required": ["restaurant_id"],
            "properties": {
                "restaurant_id": {"type": "string"},
                "max_spice": {"type": "integer"},
                "max_price": {"type": "integer"},
            },
        },
    },
    {
        "name": "add_to_cart",
        "description": "Add a compliant dish from an open restaurant to the user's cart.",
        "inputSchema": {
            "type": "object",
            "required": ["dish_id"],
            "properties": {
                "dish_id": {"type": "string"},
                "quantity": {"type": "integer", "default": 1},
            },
        },
    },
    {
        "name": "view_cart",
        "description": "View the authenticated user's current cart and budget status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "preview_order",
        "description": "Generate a short-lived confirmation_id for the current cart.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "place_order",
        "description": "Place an order using a valid confirmation_id from preview_order.",
        "inputSchema": {
            "type": "object",
            "required": ["confirmation_id"],
            "properties": {
                "confirmation_id": {"type": "string"},
                "confirm_high_value": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "track_order",
        "description": "Track the lifecycle status of an order belonging to the user.",
        "inputSchema": {
            "type": "object",
            "required": ["order_id"],
            "properties": {"order_id": {"type": "string"}},
        },
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order if not yet dispatched.",
        "inputSchema": {
            "type": "object",
            "required": ["order_id"],
            "properties": {"order_id": {"type": "string"}},
        },
    },
]


def _execute_mcp_tool(user: User, name: str, args: dict[str, Any]) -> dict[str, Any]:
    db = SessionLocal()
    try:
        if name == "search_restaurants":
            return {
                "restaurants": svc_search_restaurants(
                    db,
                    user,
                    city=args.get("city"),
                    cuisine=args.get("cuisine"),
                    veg_only=bool(args.get("veg_only", False)),
                    jain_only=bool(args.get("jain_only", False)),
                    max_price=args.get("max_price"),
                    min_rating=args.get("min_rating"),
                    max_eta_minutes=args.get("max_eta_minutes"),
                )
            }
        if name == "get_menu":
            return svc_get_menu(
                db,
                user,
                restaurant_id=args["restaurant_id"],
                max_spice=args.get("max_spice"),
                max_price=args.get("max_price"),
            )
        if name == "add_to_cart":
            return svc_add_to_cart(
                db,
                user,
                dish_id=args["dish_id"],
                quantity=int(args.get("quantity", 1)),
            )
        if name == "view_cart":
            return build_cart_summary(db, user)
        if name == "preview_order":
            return svc_preview_order(db, user)
        if name == "place_order":
            return svc_place_order(
                db,
                user,
                confirmation_id=args["confirmation_id"],
                confirm_high_value=bool(args.get("confirm_high_value", False)),
            )
        if name == "track_order":
            return svc_track_order(db, user, order_id=args["order_id"])
        if name == "cancel_order":
            return svc_cancel_order(db, user, order_id=args["order_id"])
        raise ValueError(f"Unknown tool: {name}")
    finally:
        db.close()


@app.get("/mcp")
async def mcp_sse_keepalive(request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return JSONResponse({"error": "Missing Bearer token"}, status_code=401)
    token = auth.split(" ", 1)[1].strip()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.token == token).first()
    finally:
        db.close()
    if not user:
        return JSONResponse({"error": "Invalid Bearer token"}, status_code=401)

    async def event_stream():
        yield "event: endpoint\ndata: /mcp\n\n"
        while not await request.is_disconnected():
            await asyncio.sleep(15)
            yield ": ping\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/mcp")
async def mcp_jsonrpc(request: Request):
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return JSONResponse({"error": "Missing Bearer token"}, status_code=401)
    token = auth.split(" ", 1)[1].strip()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.token == token).first()
    finally:
        db.close()
    if not user:
        return JSONResponse({"error": "Invalid Bearer token"}, status_code=401)

    body = await request.json()
    rpc_id = body.get("id")
    method = body.get("method")
    params = body.get("params") or {}

    if method == "initialize":
        return JSONResponse({
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2025-03-26",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "Twiggy Genie MCP", "version": "1.0.0"},
            },
        })

    if method == "notifications/initialized":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {}})

    if method == "tools/list":
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOL_SCHEMAS}})

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            payload = _execute_mcp_tool(user, tool_name, tool_args)
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload)}],
                    "isError": False,
                },
            })
        except Exception as exc:
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            })

    return JSONResponse({
        "jsonrpc": "2.0",
        "id": rpc_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    })
from fastapi import Depends
from pydantic import BaseModel
from .agent import stream_genie_turn
from .auth import get_current_user

class ChatReq(BaseModel):
    message: str
    history: list[dict[str, str]] = []

@app.post("/api/chat/stream")
def chat_stream(req: ChatReq, user: User = Depends(get_current_user)):
    db = SessionLocal()
    def event_gen():
        try:
            yield from stream_genie_turn(db, user, req.history, req.message)
        finally:
            db.close()
    return StreamingResponse(event_gen(), media_type="text/event-stream")