"""Independent customer turns through the encrypted workflow and simulated TMS."""

from datetime import datetime

import pytest
from cryptography.fernet import Fernet

from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import IST, Workflow

NOW = datetime(2026, 12, 21, 10, tzinfo=IST).timestamp()
NDR = dict(
    awb="S1",
    ndr_id="N1",
    reason_code="CUSTOMER_NOT_REACHABLE",
    address=dict(city="Mumbai", pincode="400001"),
    customer={"phone": "9876500000"},
)


@pytest.fixture
def case(tmp_path):
    sim = Simulator([NDR])
    tms = Tms("https://sim.test", sim.transport, limit=None, sleep=lambda _: None)
    w = Workflow(
        Store(tmp_path / "desk.db", Fernet.generate_key()), tms, lambda: NOW, voice_key="desk"
    )
    cid = w.start("desk", NDR)["id"]
    yield w, sim, cid
    tms.close()


@pytest.mark.parametrize(
    "text",
    [
        "mujhe aur msgs nahi chahiye, band karo",
        "कृपया मुझे और संदेश ना भेजें",
        "मुझे मैसेज नहीं चाहिए",
        "ab aur msgs nhi chahiye",
        "I don't want any more texts",
        "do not send me any more msgs",
        "எனக்கு இனி செய்திகள் வேண்டாம்",
        "enakku messages vendam",
        "mujhe calls aur messages dono band karne hain",
    ],
)
def test_withdrawal_beats_return_and_silences_related_cases(case, text):
    w, sim, cid = case
    other = w.start("desk", dict(NDR, awb="S2", ndr_id="N2"))
    w.receive(cid, "return it")
    w.receive(cid, text, expected_version=1)
    w.receive(cid, "haan")
    assert [e["action"] for e in sim.effects] == ["opt_out"]
    assert w.store.read(other["id"])["status"] == "stopped"


@pytest.mark.parametrize(
    "text", ["stop these, I don't want them", "messages? nahi", "don't stop messages"]
)
def test_unclear_consent_goes_to_review(case, text):
    w, sim, cid = case
    w.receive(cid, "return it")
    w.receive(cid, text)
    w.receive(cid, "yes")
    w.clock = lambda: NOW + 3700
    w.tick()
    c = w.store.read(cid)
    assert not sim.effects and c["status"] == "needs_ops"
    assert "proposal" not in c["state"] and not c.get("call") and not c["reminded"]


@pytest.mark.parametrize(
    "text",
    [
        "I will NOT be there tomorrow morning",
        "I am not going to be home tomorrow morning",
        "tomorrow morning I will be out of the house",
        "tomorrow morning doesn't work for me",
        "tomorrow morning is not feasible",
        "tomorrow morning not good",
        "कल सुबह घर पर नहीं हूँ",
        "kal subah office mein hu",
        "நாளை காலை வேண்டாம்",
    ],
)
def test_rejected_slot_never_booked(case, text):
    w, sim, cid = case
    w.receive(cid, "tomorrow morning")
    w.receive(cid, text)
    assert "proposal" not in w.store.read(cid)["state"]
    w.receive(cid, "ok")
    assert not sim.effects


@pytest.mark.parametrize(
    "text",
    [
        "I will only be home from 7pm tomorrow",
        "कल सुबह घर पर नहीं हूँ, शाम को आइए",
        "kal subah office mein hu, ghar pe sirf shaam ko milunga",
        "நாளை காலை வேண்டாம். மாலையில் கொண்டு வாருங்கள்",
        "I won't be there tomorrow morning, please come in the evening",
        "tomorrow evening is fine, I won't be there in the morning",
    ],
)
def test_only_the_accepted_window_is_proposed(case, text):
    w, sim, cid = case
    reply = w.receive(cid, text)
    proposal = w.store.read(cid)["state"].get("proposal")
    assert proposal == dict(action="reattempt", payload={"date": "2026-12-22", "slot": "evening"})
    if "7pm" in text:
        assert "19:00" in reply[0] and "guarantee" in reply[0]
    assert not sim.effects
    w.receive(cid, "yes")
    assert sim.effects == [dict(awb="S1", **proposal)]


def test_negative_daypart_carries_only_the_day(case):
    w, sim, cid = case
    w.receive(cid, "I will NOT be there tomorrow morning")
    w.receive(cid, "ok")
    assert not sim.effects
    w.receive(cid, "evening instead")
    w.receive(cid, "yes")
    assert sim.effects == [
        dict(awb="S1", action="reattempt", payload=dict(date="2026-12-22", slot="evening"))
    ]


@pytest.mark.parametrize(
    "text",
    [
        "tomorrow morning is fine, actually morning won't work",
        "tomorrow evening is bad, evening won't work",
        "not available tomorrow, evening please",
        "cannot be home from 7pm tomorrow",
        "tomorrow morning and evening I am not there",
    ],
)
def test_ambiguous_rejections_clear_approval(case, text):
    w, sim, cid = case
    w.receive(cid, "tomorrow morning")
    w.receive(cid, text)
    w.receive(cid, "yes")
    assert not sim.effects
