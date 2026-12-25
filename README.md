# Twiggy Genie

India AI Open 2026 Round 2 submission: FastAPI commerce backend, deterministic guardrails, authenticated JSON-RPC MCP server (/mcp), Groq agent (openai/gpt-oss-120b with fallback to openai/gpt-oss-20b), and React + Vite streaming UI with a live MCP tool trace.

## Live Links
- Frontend: [https://twiggy-genie-frontend-three.vercel.app](https://twiggy-genie-frontend-three.vercel.app)
- Backend: [https://twiggy-genie-project.onrender.com](https://twiggy-genie-project.onrender.com)
- MCP Endpoint: POST [https://twiggy-genie-project.onrender.com/mcp](https://twiggy-genie-project.onrender.com/mcp)
- Eval Token: POST [https://twiggy-genie-project.onrender.com/api/eval/token](https://twiggy-genie-project.onrender.com/api/eval/token)

## How to Get a Test Token
curl -X POST [https://twiggy-genie-project.onrender.com/api/eval/token](https://twiggy-genie-project.onrender.com/api/eval/token) -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

## Setup & Env
- Backend (backend/.env.example): GROQ_API_KEY, GROQ_MODEL=openai/gpt-oss-120b
- Frontend (frontend/.env.example): VITE_API_URL=http://localhost:8000

## Feature Status
- M1-M5 (Auth, Commerce API, MCP tools, Genie agent, deterministic guardrails): Implemented and live
- M6 Evals: 25 intents in evals/run_evals.py (23/25 initial baseline in evals/results.json; Intents #1 and #15 re-verified after fixes)
- G1 Streaming and Tool Trace: Live in React UI

## Bugs Fixed
1. Stripped null tool args (400 tool_use_failed).
2. Capped history/results for Groq TPM limits (413) plus fallback model.
3. Added wrote_message fallback so 6-tool loops never end silently.
4. Pinned PYTHON_VERSION=3.12.7 on Render so pydantic-core avoids Rust source builds.

## AI Usage Log
Used AI to scaffold routes, UI components, and docs; verified and fixed runtime bugs, deployment config, and deterministic guardrails manually.
