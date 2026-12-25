# Architecture — Twiggy Genie

## System Diagram
```mermaid
flowchart LR
    U[User / Evaluator] --> FE[React + Vite Frontend<br/>Vercel]
    FE -->|POST /api/eval/token| API[FastAPI Backend<br/>Render]
    FE -->|POST /api/chat/stream| API
    MCPClient[MCP Client / Hidden Tests] -->|POST /mcp + Bearer Token| MCP[MCP JSON-RPC Server<br/>8 Typed Tools]
    API --> MCP
    API --> AG[Groq Agent<br/>gpt-oss-120b / fallback 20b]
    AG --> SVC[Commerce & Guardrails<br/>commerce.py]
    MCP --> SVC
    SVC --> DB[(SQLite: twiggy.db<br/>120 restaurants, 3,000 dishes)]
```

## Data Model
- **users**: `id`, `email`, `password_hash`, `token`, `city`, `diet`, `allergens`, `budget`, `address`
- **restaurants**: `id`, `name`, `city`, `cuisine`, `description` (untrusted text), `rating`, `open_hours`, `is_open`, `price_band`, `travel_minutes`
- **dishes**: `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating`
- **cart_items**: scoped strictly to `user_id`
- **order_previews**: `confirmation_id`, `user_id`, `cart_hash`, `total_amount`, `expires_at`, `used`
- **orders**: `order_id`, `user_id`, `restaurant_id`, `items`, `total_amount`, `status`, `created_at`

## Key Design Decisions & Trade-offs
- **Confirmation ID in code:** `preview_order` writes a `confirmation_id` + `cart_hash` + expiry to SQLite. `place_order` rejects any call without a valid, unexpired, single-use ID—so prompt injection or multi-turn drift cannot bypass user approval.
- **Guardrails before the LLM:** Diet, allergen, and closed-restaurant rules run in deterministic Python code before dishes reach the model (`blocked_by_guardrails`).
- **SQLite on Render free tier:** Zero DB cost and instant auto-seeding; resets on container restart.
- **Groq TPM caps:** History capped at 4 turns, 8 restaurants, 12 dishes, with fallback to `openai/gpt-oss-20b`.