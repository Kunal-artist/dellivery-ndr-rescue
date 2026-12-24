"""Opt-in live verification. Writes only to fresh synthetic NDRs on the competition host."""

import hashlib
import os
import re
import secrets
import socket
import sys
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
from app.tms import BASE_URL, Tms
from app.workflow import IST
from scripts.smoke import probe


class LoseOneReply(httpx.HTTPTransport):
    """Fault after upstream success, before the application receives the result."""

    lost = False

    def handle_request(self, request):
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
        with httpx.Client(base_url=url, trust_env=False, follow_redirects=False, timeout=90) as api:
            probe(api, judge=True, revision=os.getenv("EXPECTED_REVISION"))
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


def verify(key, *, opt_out="STOP", hosted=False):
    today = datetime.now(IST).date()
    day = (today + timedelta(days=2 if today.weekday() == 5 else 1)).isoformat()
    transport = None if hosted else LoseOneReply()
    tms = Tms(BASE_URL, transport=transport)
    routes = "/api/eval/conversations"
    cases = [
        (
            "CUSTOMER_NOT_REACHABLE",
            "en",
            [day + " evening", "हाँ, डिलीवरी कर दीजिए"],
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
                "Flat 8, Demo Road, near Demo Gate, PIN {pin}",
                "Actually wrong house number, use flat 19",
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
        ("CUSTOMER_REFUSED", "hi", ["वापस भेज दीजिए", "हाँ, वापस भेज दें"], "RTO_CONFIRMED"),
        ("CUSTOMER_NOT_REACHABLE", "ta", [opt_out], "CUSTOMER_OPTED_OUT"),
    ]
    with closing(tms), judge_api(tms, hosted) as api:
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
                        text=turn.format(pin=pin, other_city=other_city, other_pin=other_pin)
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
                if index == 0 and event == "REATTEMPT_SCHEDULED":
                    initial = tms.shipment(key, awb)
                    require(
                        not any(x["event"] == event for x in initial["timeline"]),
                        "Booked before consent",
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
                require(
                    not any(
                        x["event"]
                        in {
                            "ADDRESS_UPDATED",
                            "REATTEMPT_SCHEDULED",
                            "RTO_CONFIRMED",
                            "PAYMENT_LINK_SENT",
                            "CUSTOMER_OPTED_OUT",
                        }
                        for x in state["timeline"]
                    ),
                    "Unexpected cross-city write",
                )
                print("Cross-city change held without a write")
                continue
            require(
                sum(x["event"] == event for x in state["timeline"]) == 1,
                f"{event} expected exactly once",
            )
            if event == "REATTEMPT_SCHEDULED":
                require(
                    state["next_attempt"] == dict(date=day, slot="evening"),
                    "Booking mismatch",
                )
                if not hosted:
                    require(transport.lost, "Fault injection did not run")
            if event == "CUSTOMER_OPTED_OUT":
                require(state.get("opted_out") is True, "Missing opt-out flag")
            if event == "ADDRESS_UPDATED":
                require(
                    state["address"]
                    == dict(
                        line1="Flat 19, Demo Road",
                        city=ndr["address"]["city"],
                        landmark="Demo Gate",
                        pincode=pin,
                    ),
                    "Address mismatch",
                )
            print(event, "verified once")


if __name__ == "__main__":
    require(
        sys.argv[1:] in (["--live"], ["--live", "--hosted"]),
        "Pass --live and optionally --hosted to create test shipments.",
    )
    key = os.getenv("SMOKE_KEY")
    require(key, "Set SMOKE_KEY to a disposable sandbox key.")
    verify(key, hosted="--hosted" in sys.argv)
