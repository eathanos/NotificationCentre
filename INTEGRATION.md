# Integration Guide — Notification Centre & AI Gateway

This document is written to be directly consumable by GenAI coding tools and
human integrators. It describes the HTTP API, the webhook callback contract, the
`tracking_id` lifecycle, and the MCP tool interface.

---

## 1. Base & authentication

- **Base URL:** `http://<host>:8000` (default).
- **Auth:** every `/api/v1/*` route requires the header `X-API-Key: <API_KEY>`
  (the value of `API_KEY` in the server's `.env`). Missing/incorrect → `401`.

---

## 2. Push a notification

`POST /api/v1/notify`

**Request body** (`application/json`):

| Field         | Type            | Required | Notes                                              |
|---------------|-----------------|----------|----------------------------------------------------|
| `user_id`     | string          | yes      | Target Telegram `chat_id` (numeric id as a string). Must be an **authorized** recipient (see below), else `403`.|
| `message`     | string          | yes      | 1–4000 chars. HTML-escaped before sending.         |
| `choices`     | string[]        | no       | ≤10 unique inline-button labels (≤64 chars each).  |
| `webhook_url` | string (URL)    | no       | Where the user's response is POSTed.               |

```bash
curl -X POST http://localhost:8000/api/v1/notify \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{
        "user_id": "123456789",
        "message": "Deploy build #42 to production?",
        "choices": ["Confirm", "Deny"],
        "webhook_url": "https://your-app.example.com/nc/callback"
      }'
```

**Response** `200`:

```json
{ "tracking_id": "9f1c...e2", "status": "AWAITING_RESPONSE" }
```

**Errors:** `401` (bad key), `403` (`user_id` is not an authorized recipient),
`422` (validation, e.g. message >4000 chars), `429` (rate limit; `Retry-After`
header), `502` (Telegram dispatch failed).

> **Authorized recipients.** The bot is private. A `user_id` is accepted only if
> it is in the `AUTHORIZED_CHAT_IDS` allowlist or has authenticated in-chat via
> `/authenticate <password>` (`AUTH_PASSWORD`). A valid API key alone cannot push
> a message to an arbitrary `chat_id` — unauthorized recipients get `403`.

---

## 3. The `tracking_id` lifecycle

| Status              | Meaning                                                    |
|---------------------|------------------------------------------------------------|
| `SENT`              | Delivered; no response expected (no choices, no webhook).  |
| `AWAITING_RESPONSE` | Delivered; expecting a button click or text reply.         |
| `RESPONDED`         | User responded (button or native text reply).              |
| `DELIVERY_FAILED`   | Webhook delivery exhausted all retries; user was notified. |

The user can respond in two ways (**asymmetric 2-way**):

1. **Button** — taps an inline `choices` button → `response_type: "button"`,
   `response_value` is the chosen label.
2. **Text** — uses Telegram's *Reply* on the alert → `response_type: "text"`,
   `response_value` is the raw reply text.

---

## 4. Webhook callback contract

When the user responds and a `webhook_url` was provided, the Core **POSTs** this
JSON to that URL:

```json
{
  "tracking_id": "9f1c...e2",
  "user_id": "123456789",
  "response_type": "button",          // or "text"
  "response_value": "Confirm",        // button label or raw reply text
  "original_message": "Deploy build #42 to production?"
}
```

- Respond with any `2xx` to acknowledge.
- Non-2xx / timeout → the Core retries up to `WEBHOOK_MAX_RETRIES` times with
  **exponential backoff** (`2, 4, 8 …` seconds). On exhaustion the record becomes
  `DELIVERY_FAILED` and the user is told the sync failed.

---

## 5. Poll status & logs

```bash
# Single record
curl http://localhost:8000/api/v1/notifications/<tracking_id> -H "X-API-Key: $API_KEY"

# Recent records for a user (alert logs)
curl "http://localhost:8000/api/v1/notifications?user_id=123456789&limit=20" \
  -H "X-API-Key: $API_KEY"
```

A record view:

```json
{
  "tracking_id": "9f1c...e2",
  "user_id": "123456789",
  "message": "Deploy build #42 to production?",
  "choices": ["Confirm", "Deny"],
  "status": "RESPONDED",
  "response_type": "button",
  "response_value": "Confirm",
  "created_at": "2026-06-21T10:00:00+00:00",
  "updated_at": "2026-06-21T10:01:12+00:00"
}
```

---

## 6. AI Companion (`/chat`)

In the Telegram chat:

- `/chat` — enter companion mode. `/endchat` — leave it.
- While active, text and images are sent to the configured OpenAI-compatible
  model. Images must be `jpeg/png/webp` and ≤10 MB; conversations use a
  sliding-window memory.
- If the AI engine is unavailable, the user sees:
  *"The AI engine is temporarily unresponsive. Please retry shortly."*

The model and endpoint are configurable via `OPENAI_MODEL` and `OPENAI_BASE_URL`
(works with OpenAI, DeepSeek, or any OpenAI-compatible API).

---

## 7. MCP tools (standalone server)

Run `python run_mcp.py` (defaults to **stdio**). The server exposes three tools,
each a thin wrapper over the Core HTTP API:

| Tool                                                  | Maps to                                   |
|-------------------------------------------------------|-------------------------------------------|
| `send_system_notification(user_id, message, choices)` | `POST /api/v1/notify`                     |
| `poll_user_feedback(tracking_id)`                     | `GET /api/v1/notifications/{tracking_id}` |
| `retrieve_alert_logs(user_id, limit)`                 | `GET /api/v1/notifications?user_id&limit` |

### Claude Desktop config (stdio)

```json
{
  "mcpServers": {
    "notification-centre": {
      "command": "python",
      "args": ["run_mcp.py"],
      "cwd": "C:/path/to/NotificationCentre",
      "env": {
        "API_KEY": "your-api-key",
        "MCP_CORE_BASE_URL": "http://127.0.0.1:8000",
        "TELEGRAM_BOT_TOKEN": "unused-but-loaded",
        "OPENAI_API_KEY": "unused-but-loaded"
      }
    }
  }
}
```

> The MCP process loads the shared `Settings`, so `TELEGRAM_BOT_TOKEN` /
> `OPENAI_API_KEY` may be present (they're unused by the MCP path). `API_KEY` and
> `MCP_CORE_BASE_URL` are the ones that matter. The **Core must be running** for
> the tools to succeed.

For network transports set `MCP_TRANSPORT=sse` (or `streamable-http`) and point
clients at `http://<MCP_HOST>:<MCP_PORT>`.

---

## 8. Notes / limitations (this build)

- Telegram updates use **long polling** (no public URL needed for dev).
- Rate limiting is **in-process / single-worker** (dev-grade) — use Redis or a
  gateway limiter for multi-worker production.
- SQLite is the dev database; swap `DATABASE_URL` for Postgres (async driver) in
  production. The `/chat` companion handles images now; document ingestion is
  minimal in this pass.
