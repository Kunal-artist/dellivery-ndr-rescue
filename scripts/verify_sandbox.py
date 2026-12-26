"""Opt-in live verification. Writes only to fresh synthetic NDRs on the competition host."""

import argparse
import hashlib
import os
import re
import secrets
import socket
import tempfile
import time
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from threading import Thread
from unittest.mock import patch

import httpx
import uvicorn
from cryptography.fernet import Fernet

from app.main import create_app
from app.tms import BASE_URL, Tms, TmsError
from app.workflow import IST
from scripts.smoke import probe


class LoseOneReply(httpx.HTTPTransport):
    """Fault after upstream success, before the application receives the result."""

    lost = False
    attempts = 0
    fingerprint = None

    def handle_request(self, request):
        if request.url.path.endswith("/reattempt"):
            self.attempts += 1
            key = request.headers.get("Idempotency-Key")
            require(key, "Missing booking idempotency key")
            fingerprint = hashlib.sha256(key.encode() + b"\0" + request.content).digest()
            if self.fingerprint:
                require(self.fingerprint == fingerprint, "Booking key or payload changed")
            self.fingerprint = fingerprint
        response = super().handle_request(request)
        if (
            not self.lost
            and request.url.path.endswith("/reattempt")
            and 200 <= response.status_code < 300
        ):
            self.lost = True
            response.close()
            raise httpx.ReadTimeout("Test: lost successful write response")
        return response


def require(condition, message):
    if not condition:
        raise SystemExit(message)


@contextmanager
def loopback(app):
    """Exercise the HTTP boundary without exposing the test server on the LAN."""
    server = uvicorn.Server(
        uvicorn.Config(app, access_log=False, log_level="error", log_config=None)
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                require(
                    thread.is_alive() and time.monotonic() < deadline, "Local judge startup failed"
                )
                time.sleep(0.05)
            with httpx.Client(base_url=origin, timeout=90, trust_env=False) as api:
                require(api.get("/healthz").json()["workers"] == "ok", "Worker check failed")
                require(api.get("/api/ops").status_code == 401, "Operator auth missing")
                yield api
        finally:
            server.should_exit = True
            thread.join(10)
            require(not thread.is_alive(), "Local judge did not shut down")


@contextmanager
def judge_api(tms, hosted):
    if hosted:
        url = httpx.URL(os.getenv("RESCUE_URL", ""))
        require(
            url.scheme == "https"
            and url.host
            and not url.userinfo
            and url.path == "/"
            and not url.query
            and not url.fragment,
            "Set RESCUE_URL to a trusted HTTPS deployment origin.",
        )
        revision = os.getenv("EXPECTED_REVISION", "").strip()
        require(revision, "Set EXPECTED_REVISION to the deployed Git commit.")
        with httpx.Client(base_url=url, trust_env=False, follow_redirects=False, timeout=90) as api:
            probe(api, judge=True, revision=revision)
            yield api
        return
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ,
            RESCUE_HOME=home,
            ENABLE_EVAL="true",
            TMS_API_KEY="",
            GEMINI_API_KEY="",
            OPS_TOKEN=secrets.token_urlsafe(),
            DATA_KEY=Fernet.generate_key().decode(),
        ),
    ):
        with loopback(create_app(live=tms)) as api:
            yield api


def fresh_key(client):
    """Create only synthetic test data. Never print or persist the tenant response here."""
    response = client.post(
        "/v1/sandbox/tenants", json={"name": "verification-" + secrets.token_hex(6)}
    )
    require(
        response.status_code in (200, 201), f"Tenant creation failed (HTTP {response.status_code})"
    )
    data = response.json()
    key = data.get("api_key") or data.get("key") or data.get("tms_api_key")
    require(isinstance(key, str) and key.strip(), "Missing tenant credential")
    return key


def verify(key, *, opt_out="STOP", hosted=False, fresh=False):
    require(bool(key) != fresh, "Choose a disposable SMOKE_KEY or --fresh-tenant.")
    today = datetime.now(IST).date()
    target = today + timedelta(days=2 if today.weekday() == 5 else 1)
    day = target.isoformat()
    weekday = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")[target.weekday()]
    transport = None if hosted else LoseOneReply()
    tms = Tms(BASE_URL, transport=transport)
    routes = "/api/eval/conversations"
    cases = [
        (
            "CUSTOMER_NOT_REACHABLE",
            "en",
            [day + " evening", f"Yes, please book {weekday} evening."],
            "REATTEMPT_SCHEDULED",
        ),
        (
            "COD_NOT_READY",
            "hinglish",
            ["UPI link bhej do", "ஆம், லிங்க் அனுப்புங்கள்"],
            "PAYMENT_LINK_SENT",
        ),
        (
            "ADDRESS_ISSUE",
            "en",
            [
                "Flat 8, Demo Road, near Demo Gate, {city}, PIN {pin}",
                "Actually wrong house number, use flat 19",
                "No, the landmark is Green Tower, not Demo Gate.",
                "हाँ, पता अपडेट कर दो",
            ],
            "ADDRESS_UPDATED",
        ),
        (
            "ADDRESS_ISSUE",
            "en",
            ["Flat 17, Spring Street near park, {other_city}, {other_pin}", "yes"],
            "REVIEW",
        ),
        ("CUSTOMER_REFUSED", "hi", ["वापस भेज दीजिए", "हाँ, वापस भेज दें।"], "RTO_CONFIRMED"),
        ("CUSTOMER_NOT_REACHABLE", "ta", [opt_out], "CUSTOMER_OPTED_OUT"),
    ]
    write_events = {event for _, _, _, event in cases if event != "REVIEW"}

    def effects(shipment):
        return [x["event"] for x in shipment["timeline"] if x["event"] in write_events]

    with closing(tms), judge_api(tms, hosted) as api:
        if fresh:
            key = fresh_key(tms.client)
        print(
            "Checking",
            "hosted judge" if hosted else "local judge with forced response loss",
            "against",
            BASE_URL,
        )
        rows, cursor = next(tms.pages(key))
        require(len(rows) == 50 and cursor == "2", "Unexpected first page")
        more, _ = next(tms.pages(key, cursor))
        require(len(more) == 50 and rows[0]["awb"] != more[0]["awb"], "Pagination failed")
        print("Verified first two pages")
        for reason, language, turns, event in cases:
            # The remote worker and this verifier cannot share a rate limiter.
            if hosted and event == "REVIEW":
                time.sleep(61)
            for attempt in range(3):
                tms.budget.acquire(hashlib.sha256(key.encode()).digest(), False)
                r = tms.client.post(
                    "/v1/sandbox/ndr",
                    headers={"Authorization": "Bearer " + key},
                    json=dict(reason_code=reason, language=language, customer_name="Test Shopper"),
                )
                if r.status_code < 500:
                    break
                time.sleep(1 + attempt)
            require(r.status_code == 201, f"Fixture creation failed ({r.status_code})")
            ndr = r.json()
            awb = ndr["awb"]
            pin = ndr["address"]["pincode"]
            if event == "ADDRESS_UPDATED":
                if not tms.serviceable(key, pin):
                    pin = next(
                        (
                            pin[:3] + end
                            for end in ("001", "002", "003")
                            if tms.serviceable(key, pin[:3] + end)
                        ),
                        None,
                    )
                require(pin, "No same-zone serviceable test PIN")
            other_city, other_pin = (
                ("Mumbai", "400013") if ndr["address"]["city"] == "Delhi" else ("Delhi", "110033")
            )
            start = api.post(routes, json=dict(awb=awb, tms_api_key=key))
            require(
                start.status_code == 200 and start.json()["messages"],
                f"Start failed for {event} (HTTP {start.status_code})",
            )
            script = {"hi": r"[\u0900-\u097f]", "ta": r"[\u0b80-\u0bff]"}.get(language)
            if script:
                require(re.search(script, start.json()["messages"][0]["text"]), "Greeting script")
            path = routes + "/" + start.json()["conversation_id"] + "/messages"
            for index, turn in enumerate(turns):
                reply = api.post(
                    path,
                    json=dict(
                        text=turn.format(
                            pin=pin,
                            city=ndr["address"]["city"],
                            other_city=other_city,
                            other_pin=other_pin,
                        )
                    ),
                )
                if event == "REVIEW" and index == 1:
                    require(
                        reply.status_code == 200 and reply.json() == {"messages": []},
                        "Unsafe cross-city approval",
                    )
                    continue
                require(
                    reply.status_code == 200 and reply.json()["messages"],
                    f"{event} turn failed ({reply.status_code})",
                )
                if script and not (event == "CUSTOMER_OPTED_OUT" and opt_out != "STOP"):
                    require(
                        re.search(script, reply.json()["messages"][-1]["text"]),
                        "Reply script",
                    )
                if event == "ADDRESS_UPDATED" and index == 1:
                    require(
                        "Flat 19, Demo Road" in reply.json()["messages"][0]["text"],
                        "Lost street in proposal",
                    )
                    require("Demo Gate" in reply.json()["messages"][0]["text"], "Missing landmark")
                    require(
                        f"Demo Gate, {ndr['address']['city']}"
                        not in reply.json()["messages"][0]["text"],
                        "City in landmark",
                    )
                if event == "ADDRESS_UPDATED" and index == 2:
                    prompt = reply.json()["messages"][0]["text"]
                    require(
                        "Green Tower" in prompt and "Demo Gate" not in prompt,
                        "Rejected landmark retained",
                    )
                if index == len(turns) - 2 and event not in ("REVIEW", "CUSTOMER_OPTED_OUT"):
                    initial = tms.shipment(key, awb)
                    require(
                        not effects(initial),
                        f"{event} before consent",
                    )
            duplicate = api.post(path, json={"text": turns[-1]})
            require(
                duplicate.status_code == 200 and duplicate.json() == {"messages": []},
                "Duplicate approval was not silent",
            )
            if event == "CUSTOMER_OPTED_OUT":
                require(
                    api.post(path, json={"text": "hello"}).json()["messages"] == [],
                    "Suppression failed",
                )
            state = tms.shipment(key, awb)
            if event == "REVIEW":
                require(not effects(state), "Unexpected cross-city write")
                print("Cross-city change held without a write")
                continue
            require(
                effects(state) == [event],
                f"{event} expected exactly once",
            )
            if event == "REATTEMPT_SCHEDULED":
                require(
                    state["next_attempt"] == dict(date=day, slot="evening"),
                    "Booking mismatch",
                )
                if not hosted:
                    require(
                        transport.lost and transport.attempts >= 2,
                        "Missing booking replay after fault",
                    )
                    print(
                        "Dropped a successful booking response. Same key and body across",
                        transport.attempts,
                        "attempts.",
                    )
            if event == "PAYMENT_LINK_SENT":
                require(
                    state.get("payment_mode") == "PREPAID_PENDING" and state.get("payment_link"),
                    "Payment request mismatch",
                )
            if event == "RTO_CONFIRMED":
                require(state.get("status") == "RTO_CONFIRMED", "Return mismatch")
            if event == "CUSTOMER_OPTED_OUT":
                require(state.get("opted_out") is True, "Missing opt-out flag")
            if event == "ADDRESS_UPDATED":
                require(
                    state["address"]
                    == dict(
                        line1="Flat 19, Demo Road",
                        city=ndr["address"]["city"],
                        landmark="Green Tower",
                        pincode=pin,
                    ),
                    "Address mismatch",
                )
            print(event, "verified once after repeated final message")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        required=True,
        action="store_true",
        help="Create synthetic NDRs and write to the sandbox",
    )
    parser.add_argument(
        "--hosted", action="store_true", help="Use the trusted RESCUE_URL deployment"
    )
    parser.add_argument(
        "--fresh-tenant",
        action="store_true",
        help="Create a disposable tenant instead of using SMOKE_KEY",
    )
    args = parser.parse_args()
    try:
        verify(
            None if args.fresh_tenant else os.getenv("SMOKE_KEY"),
            hosted=args.hosted,
            fresh=args.fresh_tenant,
        )
    except (httpx.HTTPError, TmsError, ValueError, AttributeError, KeyError, StopIteration):
        raise SystemExit(
            "Sandbox or judge request failed. Check the service and response contract."
        ) from None
