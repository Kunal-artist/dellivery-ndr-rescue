from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet

from app.store import Store
from app.simulator import Simulator
from app.tms import Tms, TmsError
from app.workflow import Workflow, Blocked

MONDAY = datetime(2026, 12, 21, 9, tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()
NDR = dict(
    awb="DL100",
    ndr_id="F1",
    brand="Plum",
    customer=dict(name="Test", phone="1234567890", preferred_language="en"),
    reason_code="CUSTOMER_NOT_REACHABLE",
    cod_amount=599,
)


@pytest.fixture
def desk(tmp_path):
    remote = Simulator([NDR])
    tms = Tms("https://example.test", remote.transport, limit=None, sleep=lambda _: None)
    workflow = Workflow(
        Store(tmp_path / "cases.sqlite", Fernet.generate_key()), tms, lambda: MONDAY
    )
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
    version = w.store.read(cid)["version"]
    with pytest.raises(SystemExit):
        w.receive(cid, "Yes", client_id="original-yes", expected_version=version)
    assert w.store.read(cid)["status"] == "pending"
    w.tms.apply = apply
    recovered = Workflow(Store(w.store.path, w.store.secret), w.tms, lambda: MONDAY + 1)
    recovered.tick()
    assert not recovered.receive(cid, "Yes", client_id="original-yes", expected_version=version)
    assert (
        sum(m.get("client_id") == "original-yes" for m in recovered.store.read(cid)["messages"])
        == 1
    )
    assert len(remote.effects) == 1
    assert recovered.store.read(cid)["status"] == "resolved"


def test_pin_lookup_outage_does_not_create_consent(desk, monkeypatch):
    workflow, remote, cid = desk

    def unavailable(*args):
        raise TmsError("PIN outage", retryable=True)

    monkeypatch.setattr(workflow.tms, "serviceable", unavailable)
    workflow.receive(cid, "Flat 42, Palm Road near City Hall, pincode 560001")
    case = workflow.store.read(cid)
    assert case["status"] == "needs_ops"
    assert any(t["label"] == "PIN check unavailable" for t in case["timeline"])
    assert not case["state"].get("proposal")
    workflow.receive(cid, "yes")
    assert not remote.effects


def test_only_matching_duplicate_is_silent_after_booking(desk):
    w, remote, cid = desk
    w.receive(cid, "tomorrow afternoon")
    assert w.receive(cid, "yes book the slot")
    assert not w.receive(cid, "yes book the slot")
    assert not w.receive(cid, "Thanks")
    assert w.receive(cid, "yes, cancel it")
    assert w.store.read(cid)["status"] == "needs_ops"
    assert w.receive(cid, "STOP")
    assert not w.receive(cid, "hi")
    assert [x["action"] for x in remote.effects] == ["reattempt", "opt_out"]


def test_stop_overrides_human_and_blocks_future(desk):
    w, remote, cid = desk
    w.ownership(cid, True)
    assert not w.receive(cid, "tomorrow morning")
    assert w.receive(cid, "STOP")
    assert not w.receive(cid, "hello")
    assert remote.effects[0]["action"] == "opt_out"
    with pytest.raises(Blocked):
        w.human(cid, "checking")
    assert not w.start("key", dict(NDR, ndr_id="F2"))["messages"]
    assert w.start("different", NDR)["messages"]


def test_no_reply_and_handoff(desk):
    w, remote, cid = desk
    for elapsed in [1801, 2000, 5401, 5600]:
        w.clock = lambda: MONDAY + elapsed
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
    assert w.receive(cid, "hi") == []
    w.tms.apply = original
    w.clock = lambda: MONDAY + 180
    w.tick()
    assert len(remote.effects) == 1
    assert w.store.read(cid)["status"] == "stopped"


def test_uncertainty_survives_a_later_rejection(desk):
    w, remote, cid = desk
    w.receive(cid, "tomorrow evening")
    original = w.tms.apply

    def lost(*args, **kwargs):
        original(*args, **kwargs)
        raise TmsError("response lost", retryable=True, ambiguous=True)

    w.tms.apply = lost
    with pytest.raises(TmsError):
        w.receive(cid, "Yes")

    def expired(*args, **kwargs):
        raise TmsError("auth expired", 401)

    w.tms.apply = expired
    w.clock = lambda: MONDAY + 120
    w.tick()
    assert w.store.read(cid)["status"] == "uncertain"
    with pytest.raises(Blocked):
        w.ownership(cid, True)
    assert len(remote.effects) == 1


def test_operator_is_not_a_customer_reply(desk):
    w, _, cid = desk
    w.ownership(cid, True)
    assert not w.store.read(cid)["replied"]
    w.ownership(cid, False)
    w.clock = lambda: MONDAY + 7200
    w.tick()
    assert len(w.store.read(cid)["messages"]) == 1


def test_poll_restart_deduplicates_opening(desk):
    w, remote, cid = desk
    for n in range(65):
        event = dict(NDR, awb=f"DLX{n}", ndr_id=f"ND{n}")
        remote.events[event["awb"]] = event
    w.poll("key")
    w.poll("key")
    assert len(w.store.inbox(w.tenant("key"))) == 66
    assert len(w.store.read(cid)["messages"]) == 1


def test_resolved_chat_journals_ack_once_and_escalates_a_question(desk):
    w, remote, cid = desk
    w.receive(cid, "tomorrow morning")
    w.receive(cid, "yes")
    for _ in range(2):
        assert w.receive(cid, "Thanks!", client_id="acknowledged") == []
    case = w.store.read(cid)
    assert case["status"] == "resolved"
    assert [m["text"] for m in case["messages"] if m.get("client_id") == "acknowledged"] == [
        "Thanks!"
    ]
    assert w.receive(cid, "Book it?", client_id="question")
    assert w.store.read(cid)["status"] == "needs_ops"
    assert len(remote.effects) == 1


def test_new_browser_id_repeats_verified_consent_without_reopening(desk, subtests):
    w, remote, _ = desk
    for i, (request, yes, repeat, action, phrase, correction) in enumerate(
        [
            ("वापस भेज दीजिए", "हाँ, वापस भेज दें।", "हाँ, वापस भेज दें।", "rto", "पहले", "हाँ, वापस भेज दें?"),
            (
                "return it",
                "yes",
                "ஆம், திருப்பி அனுப்புங்கள்",
                "rto",
                "ஏற்கனவே",
                "I changed my mind, please deliver",
            ),
            (
                "UPI link bhej do",
                "haan link bhej do",
                "Haan, link bhej do!",
                "prepaid",
                "pehle",
                "send me the link",
            ),
            (
                "tomorrow morning",
                "yes book it",
                "yes book it",
                "reattempt",
                "already",
                "yes book it?",
            ),
            (
                "tomorrow evening",
                "சரி நாளை மாலை கொண்டு வாருங்கள்",
                "சரி நாளை மாலை கொண்டு வாருங்கள்",
                "reattempt",
                "ஏற்கனவே",
                "சரி நாளை காலை கொண்டு வாருங்கள்",
            ),
        ]
    ):
        with subtests.test(repeat=repeat):
            ndr = dict(NDR, awb=f"REPLAY{i}", ndr_id=f"R{i}", customer={"preferred_language": "en"})
            remote.events[ndr["awb"]] = ndr
            cid = w.start("key", ndr)["id"]
            w.receive(cid, request, client_id="request-1")
            w.receive(cid, yes, client_id="approval-1")
            first = w.store.read(cid)
            assert first["status"] == "resolved" and first["outcome"] == action
            version = first["version"]
            reply = w.receive(cid, repeat, client_id="approval-2", expected_version=version)
            assert len(reply) == 1 and phrase in reply[0].lower()
            assert w.receive(cid, repeat, client_id="approval-2", expected_version=version) == []
            case = w.store.read(cid)
            assert case["status"] == "resolved" and case["resolved"] == first["resolved"]
            assert case["ops"] == first["ops"]
            assert [m["text"] for m in case["messages"][-2:]] == [repeat, reply[0]]
            assert w.receive(cid, correction, client_id="question-1")
            assert w.store.read(cid)["status"] == "needs_ops"
            assert len([op for op in remote.effects if op["awb"] == ndr["awb"]]) == 1
