"""Opt-in live verification. Writes only to fresh synthetic NDRs on the competition host."""

import hashlib
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from app.tms import BASE_URL, Tms
from app.workflow import IST


class LoseOneReply(httpx.HTTPTransport):
    """Fault after upstream success, before the application receives the result."""

    lost = False

    def handle_request(self, request):
        response = super().handle_request(request)
        if (
            not self.lost
            and request.url.path.endswith("/reattempt")
            and response.status_code == 200
        ):
            self.lost = True
            response.close()
            raise httpx.ReadTimeout("Test: lost successful write response")
        return response


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def verify(key):
    today = datetime.now(IST).date()
    day = (today + timedelta(days=2 if today.weekday() == 5 else 1)).isoformat()
    transport = LoseOneReply()
    tms = Tms(BASE_URL, transport=transport)
    routes = "/api/eval/conversations"
    cases = [
        ("CUSTOMER_NOT_REACHABLE", "en", [day + " evening", "yes"], "REATTEMPT_SCHEDULED"),
        ("COD_NOT_READY", "hinglish", ["UPI link bhej do", "Haan"], "PAYMENT_LINK_SENT"),
        (
            "ADDRESS_ISSUE",
            "en",
            ["Flat 19, Demo Road, near Demo Gate, PIN {pin}", "Yes"],
            "ADDRESS_UPDATED",
        ),
        ("CUSTOMER_REFUSED", "hi", ["वापस भेज दीजिए", "हाँ"], "RTO_CONFIRMED"),
        ("CUSTOMER_NOT_REACHABLE", "ta", ["STOP"], "CUSTOMER_OPTED_OUT"),
    ]
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(RESCUE_HOME=home, ENABLE_EVAL="true", TMS_API_KEY="", GEMINI_API_KEY="")
        with TestClient(create_app(live=tms)) as api:
            rows, cursor = next(tms.pages(key))
            require(len(rows) == 50 and cursor == "2", "Unexpected first page")
            more, _ = next(tms.pages(key, cursor))
            require(len(more) == 50 and rows[0]["awb"] != more[0]["awb"], "Pagination failed")
            print("Verified first two pages")
            for reason, language, turns, event in cases:
                for attempt in range(3):
                    tms.budget.acquire(hashlib.sha256(key.encode()).digest(), False)
                    r = tms.client.post(
                        "/v1/sandbox/ndr",
                        headers={"Authorization": "Bearer " + key},
                        json=dict(
                            reason_code=reason, language=language, customer_name="Test Shopper"
                        ),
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
                            (v for v in ["560001", "400001", "110002"] if tms.serviceable(key, v)),
                            None,
                        )
                    require(pin, "No serviceable test PIN")
                start = api.post(routes, json=dict(awb=awb, tms_api_key=key))
                require(start.status_code == 200 and start.json()["messages"], "Start failed")
                path = routes + "/" + start.json()["conversation_id"] + "/messages"
                for turn in turns:
                    reply = api.post(path, json=dict(text=turn.format(pin=pin)))
                    require(
                        reply.status_code == 200 and reply.json()["messages"],
                        f"{event} turn failed ({reply.status_code})",
                    )
                if event == "CUSTOMER_OPTED_OUT":
                    require(
                        api.post(path, json={"text": "hello"}).json()["messages"] == [],
                        "Suppression failed",
                    )
                state = tms.shipment(key, awb)
                require(
                    sum(x["event"] == event for x in state["timeline"]) == 1,
                    f"{event} expected exactly once",
                )
                if event == "REATTEMPT_SCHEDULED":
                    require(
                        transport.lost and state["next_attempt"] == dict(date=day, slot="evening"),
                        "Booking mismatch",
                    )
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
    tms.close()


if __name__ == "__main__":
    require(sys.argv[1:] == ["--live"], "Pass --live to create sandbox test shipments.")
    key = os.getenv("SMOKE_KEY")
    require(key, "Set SMOKE_KEY to a disposable sandbox key.")
    verify(key)
