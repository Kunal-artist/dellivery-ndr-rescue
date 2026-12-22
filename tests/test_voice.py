"""No external calls. Real case journal, clock and transport simulator."""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.phone import TrialPhone
from app.views import call_state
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


@pytest.fixture
def trial(monkeypatch):
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + "1" * 32)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_FROM", "+12025550121")
    monkeypatch.setenv("VOICE_TRIAL_TO", "+12025550122")
    monkeypatch.setenv("VOICE_TRIAL_AWB", "DL42")
    monkeypatch.delenv("VOICE_TRIAL_CONSENT", raising=False)
    assert TrialPhone.configured() is None
    monkeypatch.setenv("VOICE_TRIAL_CONSENT", "true")
    return TrialPhone.configured()


@pytest.mark.parametrize("result", ["submitted", "blocked", "unverified", "rejected"])
def test_trial_wire_and_lost_response(desk, trial, monkeypatch, result, caplog):
    calls = []

    class Wire:
        def __init__(self, host, timeout):
            assert host == "api.twilio.com" and timeout <= 5

        def request(self, method, path, body, headers):
            assert headers["Authorization"].startswith("Basic ")
            assert path.startswith("/2010-04-01/Accounts/" + trial.sid)
            calls.append(method)
            self.status = 200
            self.data = {
                "type": "Full" if result == "blocked" else "Trial",
                "status": "active",
                "sid": trial.sid,
            }
            if method == "POST":
                assert path.endswith("/Calls.json")
                fields = parse_qs(body)
                assert fields["To"] == [trial.destination] and fields["From"] == [trial.origin]
                assert "STOP" in fields["Twiml"][0] and trial.awb not in body
                if result == "unverified":
                    raise TimeoutError(trial.destination)
                self.status = 400 if result == "rejected" else 201
                self.data = {"account_sid": trial.sid, "sid": "CA" + "5" * 32, "status": "queued"}
            else:
                assert path.endswith(trial.sid + ".json")

        def getresponse(self):
            return self

        def read(self, n):
            return json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr("app.phone.HTTPSConnection", Wire)
    w, cid, _ = desk
    w.trial_phone = trial
    advance(w, 1800)
    assert not calls
    advance(w, 3600)
    restarted = Workflow(
        Store(w.store.path, w.store.secret), w.tms, voice_key="tenant", trial_phone=trial
    )
    advance(restarted, 3610)
    c = w.store.read(cid)
    assert any(t["label"] == "Trial phone call " + result for t in c["timeline"])
    if result in ("rejected", "blocked"):
        assert call_state(c)["status"] == "ringing"
    else:
        assert call_state(c) is None
        with pytest.raises(Blocked):
            restarted.voice_action(cid, "answer")
    advance(restarted, 5400)
    assert w.store.read(cid)["status"] == "needs_ops"
    assert calls == (["GET"] if result == "blocked" else ["GET", "POST"])
    for secret in (trial.origin, trial.destination, trial.token, trial.sid):
        assert secret not in caplog.text + repr(c) + repr(trial)


def test_phone_is_never_routed_by_demo_other_awb_or_opt_out(desk, trial, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Unexpected phone request")

    monkeypatch.setattr("app.phone.HTTPSConnection", reject)
    w, cid, _ = desk
    w.trial_phone = trial
    w.demo_call(cid, None)
    assert call_state(w.store.read(cid))["status"] == "ringing"
    w.receive(cid, "STOP")
    other = w.start("tenant", dict(NDR, awb="DL43", ndr_id="N2"))
    advance(w, 1800)
    advance(w, 3600)
    assert call_state(w.store.read(other["id"]))["status"] == "ringing"
    monkeypatch.setenv("VOICE_TRIAL_TO", "not a number")
    with pytest.raises(RuntimeError):
        TrialPhone.configured()


def test_crash_after_phone_reservation_does_not_redial(desk, trial, monkeypatch):
    def crash(*args):
        raise RuntimeError("simulated shutdown")

    w, cid, _ = desk
    monkeypatch.setattr(TrialPhone, "submit", crash)
    w.trial_phone = trial
    advance(w, 1800)
    with pytest.raises(RuntimeError, match="simulated shutdown"):
        advance(w, 3600)
    assert w.store.read(cid)["call"]["status"] == "unverified"
    restarted = Workflow(
        Store(w.store.path, w.store.secret), w.tms, voice_key="tenant", trial_phone=trial
    )
    advance(restarted, 5399)
    advance(restarted, 5400)
    assert w.store.read(cid)["status"] == "needs_ops"
