"""Per-brand policy checks through the external evaluator API."""

import json
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.simulator import Simulator
from app.tms import Tms


@pytest.fixture
def policy(tmp_path, monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("TMS_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv(
        "BRAND_POLICIES",
        json.dumps(
            {"Demo": {"tone": "formal", "languages": ["en", "hi"], "actions": ["reattempt", "rto"]}}
        ),
    )
    sim = Simulator(
        [
            dict(
                brand=name,
                awb=name,
                ndr_id=name,
                reason_code="CUSTOMER_NOT_REACHABLE",
                customer={"preferred_language": "en"},
            )
            for name in ("Demo", "Other")
        ]
    )
    tms = Tms("https://test.invalid", sim.transport, limit=None)
    root = "/api/eval/conversations"
    with TestClient(create_app(live=tms)) as api:

        def start(brand):
            data = api.post(root, json={"awb": brand, "tms_api_key": "test"}).json()
            return data["messages"][0]["text"], lambda text: api.post(
                root + "/" + data["conversation_id"] + "/messages", json={"text": text}
            ).json()["messages"]

        yield start, sim
    tms.close()


def test_default_policy_isolated_from_branded_chat(policy):
    start, sim = policy
    greeting, send = start("Demo")
    assert "Dear customer" in greeting
    assert "delivery team" in send("payment link please")[0]["text"]
    assert not send("yes") and not sim.effects
    greeting, send = start("Other")
    assert "Dear customer" not in greeting
    send("payment link please")
    send("yes")
    assert [x["action"] for x in sim.effects] == ["prepaid"]


def test_unsupported_language_clears_pending_but_allows_stop(policy):
    start, sim = policy
    _, send = start("Demo")
    send("return it")
    assert "delivery team" in send("தமிழ்")[0]["text"]
    assert not send("yes") and not sim.effects
    send("இனி செய்தி அனுப்பாதீர்கள்")
    assert [x["action"] for x in sim.effects] == ["opt_out"]


@pytest.mark.parametrize(
    "bad",
    [
        '{"A":{"actions":["refund"]}}',
        '{"A":{"languages":[]}}',
        '{"A":{"tone":"free text"}}',
        '{"A":{"actionsAllowed":[]}}',
    ],
)
def test_invalid_policy_fails_before_startup(monkeypatch, tmp_path, bad):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("BRAND_POLICIES", bad)
    with pytest.raises(RuntimeError, match="BRAND_POLICIES"):
        create_app()
