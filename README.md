# Centralized Notification Centre & AI Gateway

A resilient backend that bridges external apps and AI agents to end-users via a
Telegram bot. Three pillars:

1. **Push & Interaction Gateway** — a secured REST API to push alerts to users,
   with asymmetric 2-way reply tracking (inline buttons **and** native text replies).
2. **Internal AI Companion (`/chat`)** — a multimodal conversational companion
   powered by an OpenAI-compatible model.
3. **Standalone MCP Server** — an isolated process exposing the gateway as MCP
   tools for external AI platforms (Claude Desktop, agent frameworks, …).

> Built with FastAPI, python-telegram-bot (async, long polling), SQLModel/SQLAlchemy
> (async), the OpenAI SDK, and the MCP Python SDK.

## Architecture

Two **independent processes** sharing a package and a SQLite DB:

- **Core** (`run_core.py`): FastAPI HTTP API **+** the Telegram bot (long
  polling), running together under one asyncio loop.
- **MCP** (`run_mcp.py`): the standalone MCP server. It reaches the Core **only
  over HTTP** (`X-API-Key`) — it never imports the Core runtime.

```
[External Apps] ──HTTPS+X-API-Key──▶ Core FastAPI ──Telegram──▶ [User]
[External AI]   ──MCP (stdio/SSE)──▶ MCP Server ──HTTP──▶ Core ──┘
                                          /chat ──OpenAI SDK──▶ [model]
```

## Setup

```bash
# 1. Create / activate the venv (already present as .venv)
.venv\Scripts\Activate.ps1          # Windows PowerShell

# 2. Install dependencies
python -m pip install fastapi "uvicorn[standard]" "python-telegram-bot[ext]" \
  sqlmodel "sqlalchemy[asyncio]" aiosqlite pydantic pydantic-settings openai \
  httpx mcp python-multipart pytest pytest-asyncio respx

# 3. Configure
copy .env.example .env              # then fill in real values
```

Required `.env` values: `TELEGRAM_BOT_TOKEN`, `API_KEY`, `OPENAI_API_KEY`
(see `.env.example` for the full, documented list).

## Running

```bash
# Core (HTTP API + Telegram bot)
python run_core.py
#   → API at http://localhost:8000 , docs at /docs , health at /healthz

# MCP server (separate process; defaults to stdio)
python run_mcp.py
#   set MCP_TRANSPORT=sse or streamable-http for network transports
```

## Tests

```bash
python -m pytest -q
```

Covers: API-key auth (401/200), schema caps (4000-char / choices), webhook
exponential-backoff retry + DELIVERY_FAILED, and the tracking-store round-trip.

## Integration

See **[INTEGRATION.md](./INTEGRATION.md)** for the full API contract, webhook
callback shapes, the `tracking_id` lifecycle, and MCP client configuration —
written to be easily consumed by GenAI coding tools.

## Security & resilience (PRD §4)

- `X-API-Key` on every `/api/v1` route (constant-time compare); 401 otherwise.
- Pydantic v2 strict validation; message text capped at 4000 chars.
- ORM-only DB access — no raw/f-string SQL.
- Media guardrails: image MIME allow-list (`jpeg/png/webp`), 10 MB cap.
- HTML-entity escaping on all Telegram-bound text.
- Webhook retries: 3× exponential backoff (2ⁿ s) → `DELIVERY_FAILED` + user alert.
- AI fault isolation: sanitized "temporarily unresponsive" message; no traces leaked.
- Explicit timeouts on all outbound HTTP/AI calls; in-memory rate limit on `/notify`.
- Secrets only via `.env` (`pydantic-settings`); nothing hardcoded.
