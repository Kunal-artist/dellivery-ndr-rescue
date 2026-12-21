"""Explicit local-only TMS transport. No network fallback in either direction."""

import hashlib
import json
import re
import threading
import uuid

import httpx


class Simulator:
    """Keep remote effects distinct from the application's local operation journal."""

    def __init__(self, events: list[dict]):
        self.events = {event["awb"]: event for event in events}
        self.effects: list[dict] = []
        self.drop_next = False
        self.transport = httpx.MockTransport(self._handle)
        self._receipts = {}
        self._lock = threading.Lock()

    @staticmethod
    def _served(pin):
        return bool(re.fullmatch(r"[1-9][0-9]{5}", pin)) and pin not in {"123456", "999999"}

    def _handle(self, request: httpx.Request) -> httpx.Response:
        token = request.headers.get("X-API-Key")
        if not token:
            return httpx.Response(401)
        path = request.url.path
        if request.method == "GET":
            if path == "/v1/ndr":
                params = request.url.params
                start = int(params.get("cursor", "0"))
                end = start + min(50, int(params["limit"]))
                rows = list(self.events.values())
                return httpx.Response(
                    200,
                    json={
                        "items": rows[start:end],
                        "next_cursor": str(end) if end < len(rows) else None,
                    },
                )
            if path.startswith("/v1/ndr/"):
                event = self.events.get(path.split("/")[-1])
                return httpx.Response(200, json=event) if event else httpx.Response(404)
            if path.startswith("/v1/pincodes/"):
                return httpx.Response(200, json={"serviceable": self._served(path.split("/")[-1])})

        match = re.fullmatch(
            r"/v1/shipments/([^/]+)/(reattempt|address_update|prepaid|rto|opt_out)", path
        )
        if request.method != "POST" or not match:
            return httpx.Response(404)
        awb, action = match.groups()
        if awb not in self.events:
            return httpx.Response(404)
        intent = request.headers.get("Idempotency-Key")
        if not intent:
            return httpx.Response(400)
        payload = json.loads(request.content)
        key = (hashlib.sha256(token.encode()).digest(), intent)
        effect = {"awb": awb, "action": action, "payload": payload}
        with self._lock:
            if key in self._receipts:
                previous, receipt = self._receipts[key]
                if previous != effect:
                    return httpx.Response(409)
                return httpx.Response(200, json=receipt)
            if action == "address_update" and not self._served(str(payload.get("pincode", ""))):
                return httpx.Response(422)
            receipt = {
                "awb": awb,
                "action": action,
                "status": "applied",
                "receipt_id": uuid.uuid4().hex,
            }
            self.effects.append(effect)
            self._receipts[key] = (effect, receipt)
            if self.drop_next:
                self.drop_next = False
                raise httpx.ReadTimeout("Simulated lost response", request=request)
            return httpx.Response(201, json=receipt)
