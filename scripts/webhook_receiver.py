"""Throwaway local webhook receiver for live 2-way testing.

Captures every callback POSTed by the Core to ./webhook_hits.log (JSON lines)
and echoes it to stdout. Run: python scripts/webhook_receiver.py
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, Request

app = FastAPI()
LOG_PATH = "webhook_hits.log"


@app.post("/cb")
async def callback(request: Request) -> dict:
    body = await request.json()
    stamped = {"received_at": datetime.now(timezone.utc).isoformat(), "payload": body}
    line = json.dumps(stamped)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print("WEBHOOK HIT:", line, flush=True)
    return {"ok": True}


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9000, log_level="warning")
