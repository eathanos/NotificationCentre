# Product Requirement Document (PRD)

## Project: Centralized Notification Centre & AI Gateway

**Backend Framework:** Python-FastAPI

**Interface:** Telegram Bot API

---

## 1. Overview & Objective

The **Notification Centre** is a centralized backend service designed to bridge external applications, automated workflows, and artificial intelligence agents with end-users via a Telegram Bot.

The platform serves three distinct pillars:

1. **Push & Interaction Gateway:** A reliable REST API for external applications to push real-time alerts to users with support for immediate, asymmetric 2-way reply tracking.
2. **Internal AI Companion:** A conversational, multimodal companion accessible via a `/chat` command powered directly by the OpenAI SDK.
3. **Decoupled MCP Interface:** A separate, standalone Model Context Protocol (MCP) server that exposes the Notification Centre's capabilities as formal tools, allowing *external* AI applications and autonomous agent frameworks to interact with the gateway programmatically.

---

## 2. System Architecture & Tech Stack

```
   [ External Apps ]            [ External AI Ecosystems ]
           │                                 │
           ▼ (HTTPS / API Key)               ▼ (Model Context Protocol)
┌──────────────────────┐          ┌──────────────────────┐
│  Core FastAPI Server │ ◄─────── │  Standalone MCP Server│
└──────────┬───────────┘          └──────────────────────┘
           │
           ├──────────────────────────────┐
           ▼ (Telegram Bot API)           ▼ (OpenAI SDK)
       [ End User ]                [ GPT-4o Multimodal ]

```

### Tech Stack

* **Core Framework:** FastAPI (Python 3.11+) using asynchronous patterns (`asyncio`).
* **Bot Framework:** `python-telegram-bot`
* **Database:** SQLite (Development) using `SQLModel` or `SQLAlchemy` (Async session engine).
* **AI Engine:** OpenAI SDK (`deepseek-v4-flash` or latest multimodal equivalent; configurable in env file).
* **Protocol Interface:** `mcp` Python SDK (Standalone service deployment over SSE or Stdio).

---

## 3. Detailed Feature Requirements

### Feature 1: Core Notification Gateway & 2-Way Communication

* **Inbound Push API:** FastAPI exposes a secured route (`POST /api/v1/notify`) accepting payloads from external systems.
* **Interactive Markup:** Support for structural inline keyboards (buttons) embedded directly beneath messages (e.g., `["Confirm", "Deny"]`).
* **State Tracking:** The system must record message state maps linking the outbound Telegram `message_id`, internal `tracking_id`, and the origin client's `webhook_url`.
* **Asymmetric Response Routing:**
* **Button Interactivity:** When a user clicks an inline option, a `CallbackQuery` is intercepted by the bot, mapped to its source payload, and dispatched instantly to the application's registered webhook.
* **Text Continuity:** If a user natively replies to an alert using Telegram's *Reply* feature, the system extracts the parent message metadata, identifies the tracking map, and forwards the raw text context back to the originating system's webhook.



### Feature 2: Internal AI Companion (`/chat`)

* **Session Initialization:** Sending the `/chat` command triggers a dedicated conversational state for that specific `chat_id`.
* **Multimodal Pipelines:** The companion natively handles text queries, images, and documents. Media assets uploaded by the user are safely downsampled or converted into base64 data payloads inline before transit to the OpenAI multimodal endpoints.
* **Context Isolation:** A sliding-window message memory keeps conversations coherent without bloating context windows or memory allocations.

### Feature 3: Standalone MCP Server

* **Isolation Boundary:** The MCP Server runs as an entirely isolated microservice process completely independent from the core FastAPI polling/webhook engines.
* **Interface Availability:** Communicates via **SSE (Server-Sent Events)** or **Stdio transport**, allowing third-party tools (like Claude Desktop or enterprise AI platforms) to orchestrate notifications natively.
* **Exposed Schema Tools:**
* `send_system_notification(user_id, message, choices)`: Directs the remote Core Gateway to dispatch a notification to a specific Telegram recipient.
* `poll_user_feedback(tracking_id)`: Permits external agents to programmatically query the resolution status of an asymmetric 2-way communication lifecycle.
* `retrieve_alert_logs(user_id, limit)`: Exposes safe telemetry trails regarding past system dispatches for contextual vector processing.



---

## 4. Security, Resilience & Quality Requirements

### 4.1 Ensure adequate Timeout Boundaries & Rate Limiting
### 4.2 Safe-Coding & Hardening
* **Pydantic Validation:** Inbound HTTP contexts map strictly through Pydantic v2 schemas validating maximum string structures (capped at **4000 characters** for Telegram message safety limits).
* **Data Access Injection Shield:** Raw string queries (`f-strings`) inside SQL processing are forbidden. Database interactions utilize SQLAlchemy async ORM expression abstractions to completely nullify SQL injection profiles.
* **Media Handling Guardrails:** Only explicit image MIME structures (`image/jpeg`, `image/png`, `image/webp`) are processed by the companion engine, utilizing strict memory stream buffering capped at **10MB per object**.

### 4.3 Fail-Safes & Resiliency
* **Fault Isolation:** If downstream infrastructure experiences an outage during `/chat` contexts, the engine must intercept exceptions safely, outputting a sanitized system status notification (*"The AI engine is temporarily unresponsive. Please retry shortly."*) instead of exposing trace elements.
* **Reliability Backoffs:** When external webhooks return non-2xx codes or time out, the transaction queues into an explicit background scheduler executing up to **3 retry operations via exponential backoff ($2^n$ seconds delay)**. If exhausted, it updates the state record to `DELIVERY_FAILED` and alerts the user of the sync failure.

### 4.4 Access Governance
* **Token Governance:** The entry point `/api/v1/notify` is locked behind an `X-API-Key` verification paradigm. Unauthorized attempts immediately yield a `401 Unauthorized` token fault payload.
* **Secrets Compliance:** API tokens, cryptographic credentials, and access vectors must never exist hardcoded within code blocks. Configuration files inject objects gracefully via `pydantic-settings` pulling exclusively from an externalised `.env` environment layout.
* **Format Escaping:** Structural text passed down to Telegram components undergoes automated HTML entity sanitization routines to eliminate cross-site rendering failures or formatting injection compromises.

## 5. Documentation 
Create an integration MD file that is easily read by GenAI Coding tools for easy implementation and integration to other applications. 
