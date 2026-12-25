# Twiggy Genie — Guardrail-First AI Food Ordering Assistant

India AI Open 2026 Round 2 submission. A full-stack food ordering chatbot backed by a FastAPI commerce API, deterministic safety guardrails, an authenticated JSON-RPC MCP server (`/mcp`), a Groq tool-calling agent (`openai/gpt-oss-120b` with fallback to `openai/gpt-oss-20b`), and a React + Vite streaming UI with a live MCP tool trace.

## Live Links
- **Frontend (Vercel):** https://twiggy-genie-frontend-three.vercel.app
- **Backend API (Render):** https://twiggy-genie-project.onrender.com
- **MCP Endpoint:** `POST https://twiggy-genie-project.onrender.com/mcp`
- **Eval Token Endpoint:** `POST https://twiggy-genie-project.onrender.com/api/eval/token`

## Architecture & Guardrails
- **Backend (`backend/app/`):** FastAPI + SQLAlchemy + SQLite (`twiggy.db`), auto-seeded with 120 restaurants and 3,000 dishes.
- **Safety & Guardrails:** Strict server-side filtering for diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, open/closed status, budget warnings, prompt-injection defense (restaurant descriptions treated as untrusted text), and confirmation-locked ordering (`preview_order` -> explicit user `yes` -> `place_order`).
- **MCP Server (`/mcp`):** Authenticated JSON-RPC endpoint exposing 8 ordering tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
- **Frontend (`frontend/`):** React + Vite UI with profile selector, streaming chat (`POST /api/chat/stream`), quick-action buttons, and a real-time **Live MCP Tool Trace** sidebar.

## Evaluation Results (`evals/`)
- **Harness:** `evals/run_evals.py` running 25 intents from `data/intents.json` end-to-end against `/api/eval/token` + `/api/chat/stream`.
- **Initial Baseline:** **23/25 passed (92.0%)**, saved in `evals/results.json`.
- **Post-fix Verification:** Both failing intents (#1 and #15) were fixed in `backend/app/agent.py` and re-verified individually with zero errors.

## What Broke & How I Fixed It
1. **400 `tool_use_failed` on optional `null` args (Intent #1):** Groq emitted `cuisine: null` and `min_rating: null`. Fixed by stripping `None` values from tool arguments before execution.
2. **413 TPM rate limit (Intent #15):** Large tool outputs hit Groq's 8,000 TPM free-tier cap (8,512 tokens). Fixed by capping conversation history to the last 4 turns, limiting `search_restaurants` to 8 results and `get_menu` to 12 dishes, and adding fallback to `openai/gpt-oss-20b`.
3. **Silent loop exit:** When a query hit the 6-iteration tool cap without a final message, the stream ended silently. Added a `wrote_message` flag to emit a helpful fallback message before `done`.
4. **422 diet enum mismatch during testing:** Confirmed `/api/eval/token` strictly enforces `veg`, `jain`, `eggetarian`, or `nonveg`.
5. **Render build failure (Python 3.14):** Pinned `PYTHON_VERSION=3.12.7` on Render so `pydantic-core` installs via prebuilt wheels instead of attempting a Rust/maturin source build.
