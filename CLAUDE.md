# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Centralized Notification Centre & AI Gateway: a Telegram-bot-fronted backend that lets external apps and AI agents push alerts to users and receive replies. See `PRD.md` for the original product spec and `INTEGRATION.md` for the external HTTP/MCP contract.

## Commands

Use the project venv interpreter directly — there is no activation step baked into the commands:

```bash
# Run the test suite (pytest is configured in pyproject.toml: asyncio_mode=auto, testpaths=["tests"])
.venv/Scripts/python.exe -m pytest -q

# Run a single test file / test
.venv/Scripts/python.exe -m pytest tests/test_webhook_dispatcher.py -q
.venv/Scripts/python.exe -m pytest tests/test_webhook_dispatcher.py::test_retries_then_succeeds -q

# Run the Core process (FastAPI HTTP API + Telegram bot polling, one process)
.venv/Scripts/python.exe run_core.py          # serves on $CORE_HOST:$CORE_PORT (default 0.0.0.0:8000)

# Run the standalone MCP server (separate process; transport from $MCP_TRANSPORT, default stdio)
.venv/Scripts/python.exe run_mcp.py
```

Config comes exclusively from `.env` (copy `.env.example`). There is no lint/format tooling wired up; tests are the only automated gate.

### Manual / live testing helpers (in `scripts/`)
- `scripts/webhook_receiver.py` — throwaway FastAPI app on `127.0.0.1:9000` that logs 2-way callbacks to `webhook_hits.log`. Use as the `webhook_url` target when testing the notify → reply → webhook loop locally.
- `scripts/mcp_client_test.py` — spawns `run_mcp.py` over stdio and calls all three MCP tools against a running Core. Core must be up first.

## Architecture — the big picture

### Two isolated processes, one shared package
The system is **two separate processes** that must never import each other's runtime:
1. **Core** (`run_core.py` → `app/main.py`): the FastAPI app and the python-telegram-bot `Application` run together under a single asyncio loop, started/stopped in the FastAPI **lifespan** (`app/main.py:lifespan`). The bot uses **long polling**, not webhooks.
2. **MCP** (`run_mcp.py` → `mcp_server/`): a standalone MCP server. It reaches Core **only over HTTP** via `mcp_server/core_client.py` (carrying `X-API-Key`) — it never imports `app.bot`/`app.main`. Preserving this isolation boundary is a core design constraint, not an accident.

Both processes share the `app` package (config, models, DB, logging) and the same SQLite DB file.

### Config singleton wired everywhere
`app/config.py` exposes `get_settings()` (an `lru_cache`'d pydantic-settings `Settings`). Every module pulls config through it — there are no hardcoded secrets/values. When adding a setting, add it to `Settings`, document it in `.env.example`, and read it via `get_settings()`.

### The 2-way notification flow (the heart of the system)
This is the path that spans the most files; understand it before touching notify/reply code:
1. `POST /api/v1/notify` (`app/api/routes.py`, behind `require_api_key` + an in-memory rate limiter) →
2. `notifier.send_notification` (`app/services/notifier.py`): persists a `NotificationRecord`, sends the Telegram message (with an inline keyboard built from `choices`), then stores the returned `telegram_message_id`. Callback data is compact (`r:<tracking_id>:<index>`) so it fits Telegram's 64-byte limit — the choice **label** is looked up from the record at click time, never embedded.
3. The user responds two ways, both handled in `app/bot/handlers.py`:
   - **Button** → `on_callback_query` parses callback data, looks up the record, marks `RESPONDED (button)`.
   - **Text** → `on_message` → `_handle_reply_to_alert` matches the user's *reply-to* `message_id` against `(chat_id, telegram_message_id)`, marks `RESPONDED (text)`. (A plain message that is **not** a Telegram *Reply* will not match — this is expected, not a bug.)
4. Either path fires `webhook_dispatcher.deliver_response` as a fire-and-forget asyncio task. On non-2xx/timeout it retries `WEBHOOK_MAX_RETRIES` times with exponential `2^n`s backoff; on exhaustion it sets the record to `DELIVERY_FAILED` and DMs the user.

`app/services/tracking.py` centralizes all DB lookups/mutations for `NotificationRecord` (by `tracking_id` and by `(chat_id, message_id)`) and is the only place that touches notification state — go through it, not raw queries.

### Bot authorization gate
Every bot interaction (commands, alert button clicks, replies, `/chat`) is gated by `_ensure_authorized` in `app/bot/handlers.py`, which calls `app/services/auth.py`. A chat is authorized if its `chat_id` is in the `AUTHORIZED_CHAT_IDS` allowlist (the owner, auto-authorized) **or** it has passed `/authenticate <password>` (checked against `AUTH_PASSWORD`, constant-time compare) and been persisted to the `AuthorizedUser` table — so authorization survives restarts. `app/services/auth.py` is the only place that touches `AuthorizedUser` (ORM only); add new entry points by gating them through `_ensure_authorized`. Unauthorized chats are rejected and never reach notification/chat logic.

The same gate also guards the **outbound** direction: `POST /api/v1/notify` (`app/api/routes.py`) calls `auth.is_authorized(request.user_id)` and returns `403` for an unauthorized recipient, so a valid `X-API-Key` cannot be used to message an arbitrary `chat_id` — the bot can only ever send to allowlisted/authenticated users.

### State & status lifecycle
`NotificationRecord.status` (`app/models.py`) moves `SENT|AWAITING_RESPONSE → RESPONDED | DELIVERY_FAILED`. The GET endpoints and the MCP `poll_user_feedback`/`retrieve_alert_logs` tools read this. DB access is async ORM only (`app/db.py` `session_scope` context manager); no raw/f-string SQL anywhere.

### AI companion (`/chat`)
`app/bot/handlers.py` routes `/chat`-mode messages to `app/bot/chat.py`, which keeps a sliding-window history (`ChatTurn` rows) and calls `app/ai/openai_client.py`. The OpenAI client is **OpenAI-compatible but endpoint-agnostic** — `OPENAI_BASE_URL` + `OPENAI_MODEL` let it target OpenAI, DeepSeek, etc. Any AI failure is caught and surfaced to the user as a fixed "temporarily unresponsive" message (`chat.AI_UNAVAILABLE_MESSAGE`); tracebacks never reach users. Image input is gated by MIME allow-list + size cap; non-OpenAI endpoints (e.g. DeepSeek) are text-only, so the image path won't work there.

## Operational gotchas

- **One bot-token consumer at a time.** Telegram long polling means only one Core instance can run per `TELEGRAM_BOT_TOKEN`. A second instance will conflict — kill stale Core processes (and free port `CORE_PORT`) before starting a new one.
- **Single worker only.** The bot instance, the in-memory rate limiter (`app/services/rate_limit.py`), and the in-memory `/chat` active-session set are per-process and not multi-worker safe. `run_core.py` pins `workers=1`; don't scale it horizontally without externalizing that state.
- **Telegram text safety.** All text sent to Telegram goes through `app/telegram_safe.py` (`safe_message`: HTML-escape + length clamp) because messages are sent with `ParseMode.HTML`. Don't send raw user/AI text directly.
- Dev defaults are SQLite + in-memory rate limiting; both are documented swap-points for production in `INTEGRATION.md`.
