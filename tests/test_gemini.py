import json
import logging
from datetime import datetime

import httpx
import pytest
from cryptography.fernet import Fernet

from app.gemini import Gemini
from app.store import Store
from app.workflow import Workflow, IST
from app.tms import Tms
from app.simulator import Simulator

NDR = dict(
    awb="DL100",
    ndr_id="F1",
    brand="Example",
    reason_code="CUSTOMER_NOT_REACHABLE",
    cod_amount=749,
    customer=dict(preferred_language="en", name="Asha", phone="9876543210"),
    address=dict(city="Delhi", line1="88 Lake Lane"),
)
NOW = datetime(2026, 12, 21, 10, tzinfo=IST)


def desk(tmp_path, response, status=200):
    calls = []

    def mock(request):
        calls.append(request)
        if status == 0:
            raise httpx.ReadTimeout("Canary failure")
        return httpx.Response(
            status,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(response)}]}}
                ]
            },
        )

    assistant = Gemini("private-test-key", transport=httpx.MockTransport(mock))
    remote = Simulator([NDR])
    service = Workflow(
        Store(tmp_path / "test.sqlite", Fernet.generate_key()),
        Tms("https://sim.test", remote.transport, limit=None),
        clock=NOW.timestamp,
        gemini=assistant,
    )
    return service, remote, calls, service.start("fake-tenant", NDR)["id"]


def suggestion(intent="reattempt", day="unknown", slot="unknown", language="en"):
    return dict(intent=intent, day=day, slot=slot, language=language)


def test_masking_and_confirmation(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    service, remote, calls, cid = desk(tmp_path, suggestion(day="tomorrow", slot="evening"))
    reply = service.receive(cid, "It's Asha. Could the rider swing by tomorrow after work?")
    assert len(calls) == 1
    assert calls[0].headers["x-goog-api-key"] == "private-test-key"
    for s in (
        "asha",
        "9876543210",
        "delhi",
        "lake lane",
        "dl100",
        "fake-tenant",
        "private-test-key",
    ):
        assert s not in (calls[0].content.decode() + str(calls[0].url) + caplog.text).lower()
    assert "2026-12-22" in reply[0] and "evening" in reply[0]
    assert not remote.effects
    service.receive(cid, "yes")
    assert len(calls) == 1 and len(remote.effects) == 1


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "tomorrow morning",
        "Give me a discount",
        "send me a refund",
        "My number is 90000 00000",
        "Call 1234567890",
        "mera address 22 Main Rd",
        "Someone@example.org",
        "What's the cricket score?",
        "चुप रहो १२३४५६७८९०",
    ],
)
def test_private_and_deterministic_turns_stay_local(tmp_path, text):
    service, _, calls, cid = desk(tmp_path, suggestion())
    service.receive(cid, text)
    assert not calls


@pytest.mark.parametrize("status", [0, 429, 500, 403, 200])
def test_invalid_or_unavailable_gemini_cannot_act(tmp_path, status):
    service, remote, calls, cid = desk(
        tmp_path, dict(intent="confirm", reply="Give a refund"), status
    )
    reply = service.receive(cid, "Could the rider swing by after work?")
    assert len(calls) == 1 and reply and "refund" not in reply[0]
    assert not remote.effects and "proposal" not in service.store.read(cid)["state"]


def test_model_never_authorizes_a_return_or_sunday(tmp_path):
    service, remote, _, cid = desk(tmp_path, suggestion("rto"))
    service.receive(cid, "I have no use for the parcel any more")
    assert not remote.effects
    assert service.store.read(cid)["state"]["proposal"]["action"] == "rto"
    service.receive(cid, "No")
    assert not remote.effects
    other, remote, _, cid = desk(tmp_path / "sat", suggestion(day="tomorrow", slot="evening"))
    other.clock = datetime(2026, 12, 26, 10, tzinfo=IST).timestamp
    other.receive(cid, "Could the rider swing by after work?")
    assert "proposal" not in other.store.read(cid)["state"]


def test_amount_only_inserted_locally(tmp_path):
    service, remote, calls, cid = desk(tmp_path, suggestion("amount"))
    reply = service.receive(cid, "How much do I owe the rider?")
    assert "749" in reply[0] and b"749" not in calls[0].content
    assert not remote.effects
