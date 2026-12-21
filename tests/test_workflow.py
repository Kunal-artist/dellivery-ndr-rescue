from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet

from app.store import Store
from app.simulator import Simulator
from app.tms import Tms, TmsError
from app.workflow import Workflow, Blocked

MONDAY = datetime(2026,12,21,9,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()
NDR = dict(awb="DL100", ndr_id="F1", brand="Plum", customer=dict(name="Test", phone="1234567890",
           preferred_language="en"), reason_code="CUSTOMER_NOT_REACHABLE", cod_amount=599)


@pytest.fixture
def desk(tmp_path):
    remote = Simulator([NDR])
    tms = Tms("https://example.test", remote.transport, limit=None, sleep=lambda _:None)
    workflow = Workflow(Store(tmp_path / "cases.sqlite", Fernet.generate_key()), tms, lambda: MONDAY)
    return workflow, remote, workflow.start("key", NDR)["id"]


def test_competing_confirmation_and_lost_response(desk):
    w, remote, cid = desk
    w.receive(cid, "Tomorrow morning please")
    assert not remote.effects
    remote.drop_next = True
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: w.receive(cid, "Yes, correct"), range(2)))
    assert len(remote.effects) == 1
    assert remote.effects[0]["payload"] == {"date": "2026-12-22", "slot": "morning"}
    case = w.store.read(cid)
    assert case["status"] == "resolved"
    assert len(case["ops"]) == 1
    assert case["ops"][0]["attempts"] == 2


def test_crash_after_remote_commit(desk):
    w, remote, cid = desk
    w.receive(cid, "tomorrow evening")
    apply = w.tms.apply

    def crash(*args, **kwargs):
        apply(*args, **kwargs)
        raise SystemExit()

    w.tms.apply = crash
    with pytest.raises(SystemExit):
        w.receive(cid, "Yes")
    assert w.store.read(cid)["status"] == "pending"
    w.tms.apply = apply
    recovered = Workflow(Store(w.store.path, w.store.secret), w.tms, lambda: MONDAY+1)
    recovered.tick()
    assert len(remote.effects) == 1
    assert recovered.store.read(cid)["status"] == "resolved"


def test_stop_overrides_human_and_blocks_future(desk):
    w, remote, cid = desk
    w.ownership(cid, True)
    assert not w.receive(cid,"tomorrow morning")
    assert w.receive(cid,"STOP")
    assert not w.receive(cid,"hello")
    assert remote.effects[0]["action"] == "opt_out"
    with pytest.raises(Blocked):
        w.human(cid, "checking")
    assert not w.start("key", dict(NDR, ndr_id="F2"))["messages"]
    assert w.start("different", NDR)["messages"]


def test_no_reply_and_handoff(desk):
    w, remote, cid = desk
    for elapsed in [1801,2000,5401,5600]:
        w.clock = lambda: MONDAY+elapsed
        w.tick()
    case = w.store.read(cid)
    assert len(case["messages"]) == 2 and case["status"] == "needs_ops"
    assert not remote.effects


def test_transient_outage_on_stop(desk):
    w, remote, cid = desk
    original = w.tms.apply
    def fail(*args, **kwargs):
        raise TmsError("down", retryable=True, ambiguous=True)
    w.tms.apply = fail
    w.receive(cid, "STOP")
    assert w.receive(cid,"hi") == []
    w.tms.apply = original
    w.clock = lambda: MONDAY+180
    w.tick()
    assert len(remote.effects)==1
    assert w.store.read(cid)["status"] == "stopped"
