"""Signed Contro1 callback receiver for Microsoft AGT bridge examples."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

from flask import Flask, abort, request


app = Flask(__name__)
WEBHOOK_SECRET = os.environ["CONTRO1_WEBHOOK_SECRET"]
MAX_SKEW_SECONDS = 300
seen_delivery_ids: set[str] = set()


def verify_signature(raw_body: bytes, signature: str, timestamp: str) -> bool:
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > MAX_SKEW_SECONDS:
        return False

    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    expected = hmac.new(WEBHOOK_SECRET.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@app.post("/webhooks/contro1")
def handle_contro1_callback():
    raw_body = request.get_data()
    signature = request.headers.get("X-CentCom-Signature", "")
    timestamp = request.headers.get("X-CentCom-Timestamp", "")
    delivery_id = request.headers.get("X-CentCom-Request-Id", "")

    if not verify_signature(raw_body, signature, timestamp):
        abort(401)
    if not delivery_id or delivery_id in seen_delivery_ids:
        abort(409)
    seen_delivery_ids.add(delivery_id)

    event = json.loads(raw_body.decode("utf-8"))
    status = event.get("status")

    if status == "approved":
        # Resume the protected action here.
        return {"ok": True, "action": "resume"}

    # Denied, cancelled, timed_out, malformed, or unknown statuses fail closed.
    return {"ok": True, "action": "fail_closed", "status": status}
