# Architecture — Twiggy Genie

## System Diagram
Frontend (Vercel: [https://twiggy-genie-frontend-three.vercel.app](https://twiggy-genie-frontend-three.vercel.app))
  -> POST /api/eval/token (profile -> Bearer token)
  -> POST /api/chat/stream (SSE streaming chat + Live MCP Tool Trace)
  -> FastAPI Backend (Render: [https://twiggy-genie-project.onrender.com](https://twiggy-genie-project.onrender.com))
       - Auth & Profile (Bearer tokens, per-user isolation)
       - Commerce Service (backend/app/commerce.py: guardrails + order simulator)
       - MCP Server (POST /mcp: JSON-RPC 2.0, Bearer auth, 8 tools)
       - Groq Agent (backend/app/agent.py: openai/gpt-oss-120b with fallback to openai/gpt-oss-20b)
       - SQLite DB (twiggy.db: 120 restaurants, 3,000 dishes, users, cart_items, order_previews, orders)

## Data Model
- users: id, email, password_hash, token, city, diet, allergens, budget, address
- restaurants: id, name, city, cuisine, description, rating, open_hours, is_open, price_band, travel_minutes
- dishes: id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating
- cart_items: scoped to user_id
- order_previews: confirmation_id, user_id, cart_hash, total_amount, expires_at, used
- orders: order_id, user_id, restaurant_id, items, total_amount, status, created_at

## Trade-offs
- Confirmation ID in code: Prevents the LLM from skipping approval under prompt injection or drift.
- Guardrails before LLM: Non-compliant dishes are blocked in Python before the model sees them.
- SQLite on Render free tier: Zero DB cost and instant auto-seeding; resets on container restart.
- Groq TPM caps: History capped at 4 turns, 8 restaurants, 12 dishes, with fallback to openai/gpt-oss-20b.
