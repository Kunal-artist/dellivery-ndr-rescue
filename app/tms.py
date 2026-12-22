"""Dellivery sandbox transport. Map internal intents to the verified HTTP contract."""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote

import httpx


BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"
ACTIONS = {
    "reattempt": "reattempt",
    "address_update": "address",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}
ROUTES = {
    "lookup": "/v1/ndr",
    "shipment": "/v1/shipments/{awb}",
    "pages": "/v1/ndr",
    "serviceable": "/v1/pincodes/{pin}",
    "apply": "/v1/shipments/{awb}/{action}",
}

# httpx emits the complete URL at INFO, which could include a PIN, AWB or cursor.
_private = ContextVar("tms_request", default=False)
logging.getLogger("httpx").addFilter(lambda _: not _private.get())


class TmsError(Exception):
    """Expose a stable failure category, never upstream bodies, URLs or credentials."""

    def __init__(self, message: str, status: int = 502, *, retryable=False, ambiguous=False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.ambiguous = ambiguous


class _Budget:
    """Reserve a slot atomically. Use a file to share reservations across restarts."""

    def __init__(self, path, limit, clock, sleep):
        self.limit, self.clock, self.sleep = limit, clock, sleep
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path or ":memory:", check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tms_budget(tenant BLOB, expires REAL);
            CREATE INDEX IF NOT EXISTS budget_expiry ON tms_budget(expires);
            CREATE TABLE IF NOT EXISTS tms_pause(tenant BLOB PRIMARY KEY, until_ts REAL);
        """)
        self.waiting = {}

    def delay(self, tenant, seconds):
        with self.lock, self.db:
            self.db.execute(
                """
                INSERT INTO tms_pause VALUES(?,?)
                ON CONFLICT(tenant) DO UPDATE SET until_ts=max(until_ts,excluded.until_ts)
            """,
                (tenant, self.clock() + seconds),
            )

    def _reserve(self, tenant, background):
        with self.lock, self.db:
            now = self.clock()
            self.db.execute("DELETE FROM tms_pause WHERE until_ts<=?", (now,))
            pause = self.db.execute(
                "SELECT until_ts FROM tms_pause WHERE tenant=?", (tenant,)
            ).fetchone()
            if pause:
                return pause[0] - now
            if not self.limit:
                return 0
            self.db.execute("DELETE FROM tms_budget WHERE expires<=?", (now,))
            used, expiry = self.db.execute(
                "SELECT count(*),min(expires) FROM tms_budget WHERE tenant=?", (tenant,)
            ).fetchone()
            if used >= self.limit:
                return expiry - now
            if background and self.waiting.get(tenant):
                return 0.05
            self.db.execute("INSERT INTO tms_budget VALUES(?,?)", (tenant, now + 60))
            return 0

    def acquire(self, tenant, background):
        if not background:
            with self.lock:
                self.waiting[tenant] = self.waiting.get(tenant, 0) + 1
        try:
            while wait := self._reserve(tenant, background):
                if wait > 60:
                    raise TmsError("Tenant cooldown in progress", 429, retryable=True)
                self.sleep(wait)
        finally:
            if not background:
                with self.lock:
                    self.waiting[tenant] -= 1
                    if not self.waiting[tenant]:
                        del self.waiting[tenant]


def _retry_seconds(value, now):
    if not value:
        return 0
    try:
        if value.isdecimal():
            return min(int(value), 2**31)
        return max(0, parsedate_to_datetime(value).timestamp() - now)
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def _event(row):
    if not isinstance(row, dict) or not all(
        isinstance(row.get(field), str) and row[field] for field in ("awb", "ndr_id", "reason_code")
    ):
        raise TmsError("Invalid NDR")
    return row


def _segment(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", text):
        raise TmsError("Invalid shipment reference", 400)
    return quote(text, safe="")


class Tms:
    def __init__(
        self,
        base_url: str,
        transport=None,
        *,
        routes: dict[str, str] | None = None,
        auth_header: str = "Authorization",
        auth_prefix: str = "Bearer ",
        quota_path: str | Path | None = None,
        limit: int | None = 30,
        clock=time.time,
        sleep=time.sleep,
    ):
        url = httpx.URL(base_url)
        if not url.host or url.userinfo or (url.scheme != "https" and transport is None):
            raise ValueError("Expected HTTPS TMS base URL")
        if transport is None and (not limit or not 1 <= limit <= 30):
            raise ValueError("Live traffic requires a limit of 1–30 requests per minute")
        self.routes = {**ROUTES, **(routes or {})}
        self.auth_header, self.auth_prefix = auth_header, auth_prefix
        self.clock, self.sleep = clock, sleep
        self.client = httpx.Client(
            base_url=url,
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(5, connect=2),
            trust_env=False,
        )
        self.budget = _Budget(quota_path, limit, clock, sleep)

    def close(self):
        self.client.close()
        self.budget.db.close()

    def _request(
        self,
        key,
        route,
        *,
        params=None,
        fields=None,
        payload=None,
        idempotency_key=None,
        on_attempt=None,
    ):
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,1024}", key):
            raise TmsError("Invalid API key", 401)
        tenant = hashlib.sha256(key.encode()).digest()
        path = self.routes[route].format(**(fields or {}))
        if not path.startswith("/") or path.startswith("//") or httpx.URL(path).is_absolute_url:
            raise ValueError("TMS routes must be relative to the configured origin")
        write = route == "apply"
        headers = {self.auth_header: self.auth_prefix + key}
        body = None
        if write:
            if not isinstance(idempotency_key, str) or not re.fullmatch(
                r"[!-~]{1,255}", idempotency_key
            ):
                raise TmsError("Idempotency key required", 400)
            headers.update({"Idempotency-Key": idempotency_key, "Content-Type": "application/json"})
            body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ambiguous = False
        for attempt in range(1, 5):
            try:
                self.budget.acquire(tenant, route == "pages")
            except TmsError as exc:
                exc.ambiguous = ambiguous
                raise
            if on_attempt:
                on_attempt(attempt)
            scope = _private.set(True)
            try:
                request = self.client.build_request(
                    "POST" if write else "GET",
                    path,
                    params=params,
                    headers=headers,
                    content=body,
                )
                # Reuse sockets across tenants without carrying any server-set session.
                request.headers.pop("Cookie", None)
                response = self.client.send(request)
            except httpx.TransportError:
                response = None
            finally:
                _private.reset(scope)

            status = response.status_code if response is not None else 503
            if 200 <= status < 300:
                try:
                    result = response.json()
                except (ValueError, UnicodeError):
                    result = None
                if isinstance(result, dict):
                    return result
                # An empty/truncated success may have committed. Replay the same
                # bytes and idempotency key, and retain ambiguity on a later denial.
                status = 502

            retryable = status in (408, 429) or status >= 500
            ambiguous |= write and (status in (408, 409) or status >= 500)
            wait = (
                _retry_seconds(response.headers.get("Retry-After"), self.clock()) if response else 0
            )
            if retryable and wait:
                self.budget.delay(tenant, wait)
            if not retryable or attempt == 4 or wait > 60:
                raise TmsError(
                    "TMS request failed", status, retryable=retryable, ambiguous=ambiguous
                )
            self.sleep(random.uniform(0, min(4, 0.25 * 2 ** (attempt - 1))))

    def lookup(self, key: str, awb: str) -> dict:
        rows = self._request(key, "lookup", params={"awb": _segment(awb)}).get("data")
        if rows == []:
            raise TmsError("No NDR", 404)
        if not isinstance(rows, list) or len(rows) != 1:
            raise TmsError("Expected one NDR")
        record = _event(rows[0])
        if record["awb"] != awb:
            raise TmsError("Unexpected AWB")
        return record

    def shipment(self, key: str, awb: str) -> dict:
        result = self._request(key, "shipment", fields={"awb": _segment(awb)})
        if result.get("awb") != awb or not isinstance(result.get("timeline"), list):
            raise TmsError("Unexpected shipment")
        return result

    def pages(self, key: str, cursor=None) -> Iterator[tuple[list[dict], str | None]]:
        page = int(cursor or 1)
        ids = set()
        while True:
            params = {"status": "open", "page": page, "per_page": 50}
            result = self._request(key, "pages", params=params)
            if not isinstance(result.get("data"), list) or "next_page" not in result:
                raise TmsError("Malformed NDR page")
            rows = []
            for row in result["data"]:
                ndr_id = _event(row)["ndr_id"]
                if ndr_id not in ids:
                    ids.add(ndr_id)
                    rows.append(row)
            nxt = result["next_page"]
            if nxt is not None and (type(nxt) is not int or nxt != page + 1):
                raise TmsError("Invalid next page")
            yield rows, str(nxt) if nxt else None
            if nxt is None:
                return
            page = nxt

    def serviceable(self, key: str, pin: str) -> bool:
        if not re.fullmatch(r"[1-9][0-9]{5}", pin):
            return False
        result = self._request(key, "serviceable", fields={"pin": pin})
        if not isinstance(result.get("serviceable"), bool) or result.get("pincode", pin) != pin:
            raise TmsError("Invalid serviceability response")
        return result["serviceable"] and result.get("valid", True) is True

    def apply(
        self,
        key: str,
        awb: str,
        action: str,
        payload: dict,
        idempotency_key: str,
        on_attempt: Callable[[int], None] | None = None,
    ) -> dict:
        if action not in ACTIONS:
            raise TmsError("Unsupported action", 400)
        body = {
            "reattempt": dict(payload, note="Customer confirmed"),
            "address_update": payload,
            "prepaid": {"mode": "prepaid"},
            "rto": {"reason": "Customer confirmed return"},
            "opt_out": {},
        }[action]
        if action == "address_update" and not all(
            body.get(k) for k in ("line1", "landmark", "pincode", "city")
        ):
            raise TmsError("Missing address field", 422)
        result = self._request(
            key,
            "apply",
            fields={"awb": _segment(awb), "action": ACTIONS[action]},
            payload=body,
            idempotency_key=idempotency_key,
            on_attempt=on_attempt,
        )
        matches = {
            "reattempt": result.get("status") == "REATTEMPT_SCHEDULED"
            and result.get("next_attempt") == payload,
            "address_update": result.get("address") == payload,
            "prepaid": result.get("payment_mode") == "PREPAID_PENDING"
            and bool(result.get("payment_link")),
            "rto": result.get("status") == "RTO_CONFIRMED",
            "opt_out": result.get("opted_out") is True,
        }
        if result.get("awb") != awb or not matches[action]:
            raise TmsError("Unverified TMS receipt", ambiguous=True)
        # The sandbox returns shipment state without a receipt identifier.
        fingerprint = hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]
        return {"status": "applied", "action": action, "receipt_id": fingerprint}
