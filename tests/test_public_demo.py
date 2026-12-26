"""Public demo is an isolated, disposable simulator with no external integrations."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.simulator import Simulator
from app.tms import Tms
from scripts.smoke import check_demo


def auth(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def guest_app(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("OPS_TOKEN", "private-operator-for-test")
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("ENABLE_VOICE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("TMS_API_KEY", "")
    monkeypatch.delenv("PUBLIC_DEMO", raising=False)
    transport = Simulator([])
    live = Tms("https://test.invalid", transport.transport, limit=None)
    try:
        with TestClient(create_app(live)) as client:
            yield client
        assert not transport.effects
    finally:
        live.close()


def session(client):
    result = client.post("/api/demo", json={})
    assert result.status_code == 200
    return auth(result.json()["token"])


def test_demo_has_its_own_desk_customer_and_history(guest_app):
    client = guest_app
    check_demo(client)
    one, two = session(client), session(client)
    staff = auth("private-operator-for-test")
    assert one != two and client.get("/api/ops").status_code == 401
    path = "/api/ops"

    def inbox(who):
        return client.get(path, headers=who).json()["cases"]

    before = inbox(two)
    own = inbox(one)
    assert len(own) == len(before) == 16
    assert set(c["id"] for c in own).isdisjoint(c["id"] for c in before)
    case = (
        path + "/" + client.post(path, headers=one, json={"reason": "COD_NOT_READY"}).json()["id"]
    )
    for other in (two, staff):
        assert client.get(case, headers=other).status_code == 404
        assert client.post(case + "/claim", headers=other, json={"text": "ok"}).status_code == 404
    link = client.get(case, headers=one).json()["token"]
    chat = auth(link)
    assert client.get(path, headers=chat).status_code == 401
    assert client.get("/api/chat", headers=one).status_code == 401
    for text in ("UPI link bhej do", "हाँ, लिंक भेज दो"):
        assert client.post("/api/chat", headers=chat, json={"text": text}).status_code == 200
    detail = client.get(case, headers=one).json()
    assert detail["status"] == "resolved" and len(detail["operations"]) == 1
    assert inbox(two) == before and len(inbox(staff)) == 16
    assert client.delete("/api/demo", headers=one).status_code == 204
    assert client.get(path, headers=one).status_code == 401
    assert client.get("/api/chat", headers=chat).status_code == 401
    assert inbox(two) == before


def test_public_limits_and_expiry_do_not_lock_other_desks(guest_app, monkeypatch):
    client = guest_app
    pool = client.app.state.guests
    now = [100.0]
    monkeypatch.setattr(pool, "clock", lambda: now[0])
    one, two = session(client), session(client)
    for _ in range(pool.WRITES):
        assert (
            client.post(
                "/api/ops/serviceability", headers=one, json={"pincode": "560001"}
            ).status_code
            == 200
        )
    assert (
        client.post("/api/ops/serviceability", headers=one, json={"pincode": "560001"}).status_code
        == 429
    )
    assert (
        client.post("/api/ops/serviceability", headers=two, json={"pincode": "560001"}).status_code
        == 200
    )
    now[0] += 61
    assert (
        client.post("/api/ops/serviceability", headers=one, json={"pincode": "560001"}).status_code
        == 200
    )
    monkeypatch.setattr(pool, "STARTS", 1)
    session(client)
    assert client.post("/api/demo", json={}).status_code == 429
    now[0] += pool.IDLE + 1
    pool.tick()
    assert client.get("/api/ops", headers=one).status_code == 401
    assert client.get("/api/ops", headers=session(client)).status_code == 200


def test_public_bootstrap_fails_closed_for_private_or_connected_desks(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("OPS_TOKEN", "private-operator-for-test")
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    monkeypatch.setenv("TMS_API_KEY", "")
    with TestClient(create_app()) as client:
        assert client.post("/api/demo", json={}).json() == {"token": None}
        assert client.get("/api/ops").status_code == 401
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    monkeypatch.setenv("TMS_API_KEY", "synthetic-connected-desk")
    transport = Simulator([])
    live = Tms("https://test.invalid", transport.transport, limit=None)
    try:
        with TestClient(create_app(live)) as client:
            assert client.post("/api/demo", json={}).json() == {"token": None}
            assert client.get("/api/ops").status_code == 401
    finally:
        live.close()


def test_guest_capability_cannot_be_rebuilt_from_a_chat_link(guest_app, monkeypatch):
    client = guest_app
    pool = client.app.state.guests
    operator = session(client)
    cid = client.get("/api/ops", headers=operator).json()["cases"][0]["id"]
    chat = client.get("/api/ops/" + cid, headers=operator).json()["token"]
    forged = auth(chat.replace("chat.", "demo.", 1))
    assert client.delete("/api/demo", headers=forged).status_code == 401
    assert client.get("/api/ops", headers=forged).status_code == 401
    assert client.get("/api/chat", headers=auth(chat)).status_code == 200
    monkeypatch.setattr(pool, "READS", 1)
    assert client.get("/api/ops", headers=operator).status_code == 429
    monkeypatch.setattr(pool, "CAPACITY", 1)
    assert client.post("/api/demo", json={}).status_code == 429
    guest = next(iter(pool.sessions.values())).desk
    assert guest.workflow.gemini is None and guest.workflow.trial_phone is None
    assert client.delete("/api/demo", headers=operator).status_code == 204
    assert session(client) != operator


def test_weekend_seed_preserves_bookings_without_sunday_deliveries():
    from datetime import datetime, date
    from app import demo
    from app.guests import MemoryStore
    from app.workflow import IST, Workflow

    for moment in ("2026-12-26T19:00", "2026-12-27T00:02", "2026-12-27T01:35"):
        now = datetime.fromisoformat(moment).replace(tzinfo=IST).timestamp()
        sim = Simulator([])
        tms = Tms("https://simulator.test", sim.transport, limit=None)
        try:
            workflow = Workflow(MemoryStore(), tms, lambda: now)
            demo.seed(workflow, sim, "weekend")
            booked = [
                row
                for row in workflow.store.inbox(workflow.tenant("weekend"))
                if row["outcome"] == "reattempt"
            ]
            assert len(booked) == 4, moment
            assert all(
                date.fromisoformat(row["ops"][0]["payload"]["date"]).weekday() != 6
                for row in booked
            )
        finally:
            tms.close()
