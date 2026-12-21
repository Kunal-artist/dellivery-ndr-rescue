"""Explicit local-only TMS transport. No network fallback in either direction."""

import hashlib
import json
import re
import threading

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
        token = request.headers.get("Authorization", "")
        if not token.startswith("Bearer "):
            return httpx.Response(401)
        path = request.url.path
        if request.method == "GET":
            if path == "/v1/ndr":
                params = request.url.params
                if "awb" in params:
                    event = self.events.get(params["awb"])
                    return httpx.Response(
                        200, json={"data": [event] if event else [], "next_page": None}
                    )
                page = int(params["page"])
                size = min(50, int(params["per_page"]))
                start = (page - 1) * size
                end = start + size
                rows = list(self.events.values())
                return httpx.Response(
                    200,
                    json={
                        "data": rows[start:end],
                        "next_page": page + 1 if end < len(rows) else None,
                    },
                )
            if path.startswith("/v1/pincodes/"):
                return httpx.Response(200, json={"serviceable": self._served(path.split("/")[-1])})

        match = re.fullmatch(
            r"/v1/shipments/([^/]+)/(reattempt|address|payment-mode|rto|opt-out)", path
        )
        if request.method != "POST" or not match:
            return httpx.Response(404)
        awb, resource = match.groups()
        action = {"address": "address_update", "payment-mode": "prepaid", "opt-out": "opt_out"}.get(
            resource, resource
        )
        if awb not in self.events:
            return httpx.Response(404)
        intent = request.headers.get("Idempotency-Key")
        if not intent:
            return httpx.Response(400)
        payload = json.loads(request.content)
        if action == "reattempt":
            if not payload.pop("note", None):
                return httpx.Response(422)
        if action == "rto":
            if not payload.pop("reason", None):
                return httpx.Response(422)
        if action == "prepaid":
            if payload.pop("mode", None) != "prepaid":
                return httpx.Response(422)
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
            receipt = {"awb": awb, "status": "NDR"}
            receipt.update(
                {
                    "reattempt": {"status": "REATTEMPT_SCHEDULED", "next_attempt": payload},
                    "prepaid": {
                        "payment_mode": "PREPAID_PENDING",
                        "payment_link": "simulation-only",
                    },
                    "address_update": {"address": payload},
                    "rto": {"status": "RTO_CONFIRMED"},
                    "opt_out": {"opted_out": True},
                }[action]
            )
            self.effects.append(effect)
            self._receipts[key] = (effect, receipt)
            if self.drop_next:
                self.drop_next = False
                raise httpx.ReadTimeout("Simulated lost response", request=request)
            return httpx.Response(201, json=receipt)
