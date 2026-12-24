"""Synthetic field scenarios, independent of the pilot pack. No external requests."""

from contextlib import contextmanager
from datetime import datetime
from tempfile import TemporaryDirectory
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import IST, Workflow

NOW = datetime(2026, 12, 21, 9, tzinfo=IST)  # Monday
UNREACHABLE = "CUSTOMER_NOT_REACHABLE"
ADDRESS = "ADDRESS_ISSUE"
CASH = "COD_NOT_READY"
REFUSED = "CUSTOMER_REFUSED"


@pytest.fixture
def start(tmp_path):
    with new_case(tmp_path) as create:
        yield create


@contextmanager
def new_case(tmp_path):
    remote = Simulator([])
    remote.drop_next = True
    tms = Tms("https://sim.test", remote.transport, limit=None, sleep=lambda _: None)

    def create(reason=UNREACHABLE):
        ndr = dict(
            awb="DL21",
            ndr_id="N21",
            brand="Demo",
            reason_code=reason,
            customer={},
            address=dict(city="Chennai"),
            payment_mode="COD",
            cod_amount=815,
        )
        remote.events[ndr["awb"]] = ndr
        cid = w.start("tenant", ndr)["id"]
        return w, remote, cid

    with TemporaryDirectory(dir=tmp_path) as folder:
        try:
            w = Workflow(
                Store(Path(folder) / "field.sqlite", Fernet.generate_key()), tms, NOW.timestamp
            )
            yield create
        finally:
            tms.close()


def confirmed(start, reason, turns, ack, action, payload):
    w, remote, cid = start(reason)
    for turn in turns:
        assert w.receive(cid, turn)
        assert not remote.effects, "Premature write"
    case = w.store.read(cid)
    proposal = case["state"].get("proposal")
    assert proposal and proposal["action"] == action
    assert proposal["payload"] == payload
    assert w.receive(cid, ack)
    assert not w.receive(cid, ack)
    if action == "address_update":
        payload = dict(payload, city="Chennai")
    assert remote.effects == [dict(action=action, awb="DL21", payload=payload)]
    assert w.store.read(cid)["ops"][0]["attempts"] == 2


def test_delivery(tmp_path, subtests):
    cases = [
        (["pls dlvr tmrw mrng"], "yes pls", 22, "morning"),
        (["tomorow evning plz"], "yep", 22, "evening"),
        (["tommorow aftrnoon"], "yes", 22, "afternoon"),
        (["kl subh bhejna"], "haan kr do", 22, "morning"),
        (["parso sham ko plz"], "hanji", 23, "evening"),
        (["naalaiku kaalai varunga"], "seri", 22, "morning"),
        (["நாளைக்கு evening delivery"], "சரி", 22, "evening"),
        (["tomorrow सुबह pls"], "जी हाँ", 22, "morning"),
        (["कल morning", "actually शाम better"], "हाँ", 22, "evening"),
        (["कल सुबह", "no sorry, parso instead"], "yes", 23, "morning"),
        (["tomorrow evening", "no", "same day morning instead"], "yes", 22, "morning"),
        (["tomorrow morning", "wait", "evening instead"], "ok", 22, "evening"),
        (["tomorrow morning", "not morning, evening please"], "yes", 22, "evening"),
        (["kal shaam", "kal nahi parso same time"], "haan", 23, "evening"),
        (["कल शाम", "शाम नहीं सुबह"], "ठीक है", 22, "morning"),
        (["நாளை காலை", "காலை வேண்டாம் மாலை"], "ஆம்", 22, "evening"),
        (["Tomorrow", "before lunch please"], "confirm", 22, "morning"),
        (["kal office ke baad aana"], "haan", 22, "evening"),
        (["कल काम के बाद आना"], "जी", 22, "evening"),
        (["நாளை வேலை முடிந்து பிறகு வரவும்"], "சரி", 22, "evening"),
        (["can you come tomorrow at 6pm?"], "yes", 22, "evening"),
        (["day after tomorrow", "10 am works"], "go ahead", 23, "morning"),
        (["tmrw", "2 pm"], "yes", 22, "afternoon"),
        (["tomorrow evening", "actually 11am instead"], "ok", 22, "morning"),
        (["tomorrow morning", "yes but make that Wednesday afternoon"], "yes", 23, "afternoon"),
        (["return it", "wait don't cancel, try tomorrow evening"], "yes", 22, "evening"),
        (["cancel it", "cancel mat karo kal subah bhejo"], "haan", 22, "morning"),
        (["UPI link bhejo", "UPI nahi, kal shaam ko aana"], "haan", 22, "evening"),
        (["रद्द करें", "रद्द मत करो कल शाम आना"], "हाँ", 22, "evening"),
        (["நாளை காலை", "actually பரவாயில்லை tomorrow afternoon"], "yes", 22, "afternoon"),
        (["kal", "shaam", "how much cash should I keep?"], "yes", 22, "evening"),
        (["tomorrow morning"], "haan 👍", 22, "morning"),
    ]
    for turns, ack, date, slot in cases:
        with subtests.test(turns=turns, ack=ack), new_case(tmp_path) as start:
            confirmed(
                start, UNREACHABLE, turns, ack, "reattempt", dict(date=f"2026-12-{date}", slot=slot)
            )


def test_change_action(tmp_path, subtests):
    cases = [
        (["kal shaam", "actually nahi chahiye wapas bhej do"], "haan", "rto"),
        (["tomorrow morning", "i didnt order this"], "yes", "rto"),
        (["UPI please", "changed my mind. cancel the order"], "yes", "rto"),
        (["Mene ye order nhi kiya"], "haan", "rto"),
        (["நான் ஆர்டர் பண்ணவில்லை"], "ஆம்", "rto"),
        (["ये ऑर्डर मैंने नहीं किया"], "हाँ", "rto"),
        (["I don't have any cash, can I pay digitally?"], "yes", "prepaid"),
        (["cancel", "no", "link bhejna online pay karunga"], "haan", "prepaid"),
        (["kal morning", "send me a payment lnk instead"], "ok", "prepaid"),
        (["cash nhi h, upi chalega?"], "haan ji", "prepaid"),
    ]
    for turns, ack, action in cases:
        with subtests.test(turns=turns, ack=ack), new_case(tmp_path) as start:
            confirmed(start, CASH, turns, ack, action, {})


def test_no_stale_or_contradictory_consent(tmp_path, subtests):
    cases = [
        "not tomorrow",
        "I won't be home tomorrow morning",
        "tomorrow evening won't work",
        "kal subah mat aana",
        "कल सुबह मत आना",
        "நாளை காலை வர வேண்டாம்",
        "no morning delivery",
        "I can't do mornings",
        "no more attempts for now",
        "yes only if you can guarantee 8am",
        "maybe tomorrow evening, let me check",
        "tomorrow morning or evening?",
        "don't you dare return it",
        "don't send a payment link",
        "UPI mat bhejna",
        "I don't want to pay online",
        "don't want a refund",
        "link nahi chahiye",
        "online payment வேண்டாம்",
        "I did not ask to cancel",
        "please cancel the reschedule, keep my order",
        "cancel the slot",
        "do not send it back",
        "wait, don't book anything",
        "next Monday morning",
        "tomorrow at 3",
        "today morning at 7am",
        "tomorrow at 11pm",
        "tomorrow morning at 6pm",
        "actually 31/02/2026",
    ]
    for rejection in cases:
        with subtests.test(rejection=rejection), new_case(tmp_path) as start:
            w, remote, cid = start()
            w.receive(cid, "tomorrow morning")
            assert w.receive(cid, rejection)
            assert "proposal" not in w.store.read(cid)["state"]
            w.receive(cid, "yes")
            assert not remote.effects


def test_stop_dominates_pending_and_duplicate_messages(tmp_path, subtests):
    cases = [
        "STOP!",
        "STOP. No more pls",
        "STOP, return this too",
        "pls stop msgs",
        "msg mat kro",
        "ab msg nahi karna",
        "मैसेज मत करो",
        "இனி மெசேஜ் வேண்டாம்",
        "don't whatsapp me",
        "unsubscribe me please",
        "stop contacting me",
    ]
    for text in cases:
        with subtests.test(text=text), new_case(tmp_path) as start:
            w, remote, cid = start()
            w.receive(cid, "UPI please")
            assert w.receive(cid, text)
            assert [x["action"] for x in remote.effects] == ["opt_out"]
            assert not w.receive(cid, "yes")
            assert not w.receive(cid, "STOP")


def test_corrected_fields(tmp_path, subtests):
    cases = [
        (["Flat 4, Green Rd, PIN 600001, near Park"], "Flat 4, Green Rd", "Park", "600001"),
        (["Flat 4, Green Rd", "Park", "600 001"], "Flat 4, Green Rd", "Park", "600001"),
        (
            ["Flat 4, Green Rd, near Park 600001", "oops PIN 600002"],
            "Flat 4, Green Rd",
            "Park",
            "600002",
        ),
        (
            ["Flat 4, Green Rd, near Park 600001", "actually near Metro"],
            "Flat 4, Green Rd",
            "Metro",
            "600001",
        ),
        (
            ["Flat 4, Green Rd, near Park 600001", "no", "PIN 600002"],
            "Flat 4, Green Rd",
            "Park",
            "600002",
        ),
        (
            ["Flat 4, Green Rd, near Park 600001", "wrong pin 999999", "600002"],
            "Flat 4, Green Rd",
            "Park",
            "600002",
        ),
        (["PIN 600001", "Flat 4, Green Rd", "Gate 2"], "Flat 4, Green Rd", "Gate 2", "600001"),
        (
            ["Flat 4, Green Rd, near Park 600001", "No, flat 5, Green Rd"],
            "flat 5, Green Rd",
            "Park",
            "600001",
        ),
    ]
    for turns, line, landmark, pin in cases:
        with subtests.test(turns=turns, line=line), new_case(tmp_path) as start:
            confirmed(
                start,
                ADDRESS,
                turns,
                "yes",
                "address_update",
                dict(line1=line, landmark=landmark, pincode=pin),
            )


@pytest.mark.parametrize(
    "question,lang",
    [
        ("How much do I owe?", "en"),
        ("kitne paise dene hain", "hinglish"),
        ("कितने पैसे देने हैं?", "hi"),
        ("எவ்வளவு பணம் தர வேண்டும்?", "ta"),
    ],
)
def test_local_cod_question(start, question, lang):
    w, remote, cid = start(CASH)
    replies = w.receive(cid, question)
    case = w.store.read(cid)
    assert case["state"]["lang"] == lang
    assert "815" in replies[0] and "proposal" not in case["state"] and not remote.effects


@pytest.mark.parametrize(
    "followup", ["Wait, Wednesday instead", "नहीं रद्द करो", "வேண்டாம்", "wrong address"]
)
def test_change_after_commit_requires_review(start, followup):
    w, remote, cid = start()
    w.receive(cid, "tomorrow morning")
    w.receive(cid, "yes")
    assert w.receive(cid, followup)
    assert w.store.read(cid)["status"] == "needs_ops"
    w.ownership(cid, True)
    from app.workflow import Blocked

    with pytest.raises(Blocked):
        w.ownership(cid, False)
    w.ownership(cid, False, resolution="Dispatch confirmed correction")
    w.receive(cid, "Wednesday afternoon")
    w.receive(cid, "yes")
    assert len(remote.effects) == 1
