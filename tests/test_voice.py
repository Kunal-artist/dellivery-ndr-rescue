"""No external calls. Real case journal, clock and transport simulator."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.main import create_app
from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import Blocked, Workflow

NDR = dict(
    awb="DL42",
    ndr_id="N1",
    reason_code="CUSTOMER_NOT_REACHABLE",
    customer={"preferred_language": "hi"},
)


@pytest.fixture
def desk(tmp_path):
    sim = Simulator([NDR])
    tms = Tms("https://test.invalid", sim.transport, limit=None)
    w = Workflow(
        Store(tmp_path / "cases.db", Fernet.generate_key()), tms, lambda: 0, voice_key="tenant"
    )
    cid = w.start("tenant", NDR)["id"]
    yield w, cid, sim
    tms.close()


def advance(w, now):
    w.clock = lambda: now
    w.tick()


def test_silence_once_and_handoff_after_restart(desk):
    w, cid, sim = desk
    other = w.start("eval", NDR)
    advance(w, 1800)
    advance(w, 3599)
    assert not w.store.read(cid).get("call")
    w.clock = lambda: 3600
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: w.tick(), range(2)))
    assert w.store.read(cid)["call"]["status"] == "ringing"
    assert not w.store.read(other["id"]).get("call")
    restarted = Workflow(
        Store(w.store.path, w.store.secret), w.tms, lambda: 3661, voice_key="tenant"
    )
    restarted.tick()
    assert w.store.read(cid)["call"]["status"] == "missed"
    advance(restarted, 5400)
    c = w.store.read(cid)
    assert c["status"] == "needs_ops" and len(c["messages"]) == 2
    assert sum(t["label"] == "Voice call started" for t in c["timeline"]) == 1
    assert not sim.effects


@pytest.mark.parametrize("turn", ["hello", "STOP", "claim"])
@pytest.mark.parametrize("before", [True, False])
def test_interrupt_silence(desk, turn, before):
    w, cid, sim = desk
    advance(w, 1800)
    if not before:
        advance(w, 3600)
    if turn == "claim":
        w.ownership(cid, True)
    else:
        w.receive(cid, turn)
    advance(w, 3615)
    c = w.store.read(cid)
    assert (c.get("call") or {}).get("status") not in ("ringing", "answered")
    with pytest.raises(Blocked):
        w.voice_action(cid, "answer")
    assert len(sim.effects) == int(turn == "STOP")


def test_late_timer_never_bursts_or_rings_after_expiry(desk):
    w, cid, _ = desk
    advance(w, 7200)
    assert not w.store.read(cid).get("call")
    advance(w, 10900)
    c = w.store.read(cid)
    assert not c.get("call") and c["status"] == "needs_ops"


def test_answer_and_dtmf_do_not_authorize_a_booking(desk):
    w, cid, sim = desk
    advance(w, 1800)
    advance(w, 3600)
    w.voice_action(cid, "answer")
    w.voice_action(cid, "reschedule")
    c = w.store.read(cid)
    assert c["replied"] and c["state"]["wanted"] == "day" and c["state"]["lang"] == "hi"
    assert c["call"]["status"] == "ended"
    with pytest.raises(Blocked):
        w.voice_action(cid, "operator")
    assert not sim.effects


def test_demo_and_customer_auth(tmp_path, monkeypatch):
    for key in ("GEMINI_API_KEY", "TMS_API_KEY", "OPS_TOKEN", "ENABLE_VOICE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    with TestClient(create_app()) as api:
        cid = api.post("/api/ops", json={"reason": "ADDRESS_ISSUE", "lang": "ta"}).json()["id"]
        url = "/api/ops/" + cid
        auth = {"Authorization": "Bearer " + api.get(url).json()["token"]}
        assert api.post("/api/chat/call", json={"text": "answer"}).status_code == 401
        assert api.post(url + "/voice", json={"text": "demo"}).is_success
        assert api.post(url + "/voice", json={"text": "demo"}).status_code == 409
        call = api.get("/api/chat", headers=auth).json()["call"]
        assert call["status"] == "ringing" and call["lang"] == "ta"
        for step in ("answer", "operator"):
            assert api.post("/api/chat/call", json={"text": step}, headers=auth).is_success
        assert api.get(url).json()["status"] == "needs_ops"
