from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.dialogue import is_stop, opening, receipt, turn

NOW = datetime(2026, 12, 21, 9, tzinfo=ZoneInfo("Asia/Kolkata"))
REASONS = (
    "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "COD_NOT_READY",
    "CUSTOMER_REFUSED",
)


def ask(text, state=None, reason=REASONS[0], now=NOW, check=lambda pin: True):
    return turn({"reason_code": reason, "brand": "Test"}, state or {"lang": "en"}, text, now, check)


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
def test_five_distinct_openings(lang):
    texts = [opening({"brand": "Test", "reason_code": r}, lang) for r in REASONS]
    assert len(set(texts)) == 5
    assert all("Test" in t for t in texts)


@pytest.mark.parametrize(
    "request_text,confirm,lang,slot,day",
    [
        ("Please deliver tomorrow evening", "yes", "en", "evening", 22),
        ("Kal dopahar ko bhej do", "Haan ji", "hinglish", "afternoon", 22),
        ("परसों सुबह आ जाना", "हाँ, सही है", "hi", "morning", 23),
        ("நாளை மறுநாள் மதியம் அனுப்புங்கள்.", "ஆம், சரி", "ta", "afternoon", 23),
    ],
)
def test_booking_in_current_language(request_text, confirm, lang, slot, day):
    state, reply, action, data = ask(request_text)
    assert state["lang"] == lang
    assert str(day) in reply
    assert action is None and data is None
    state, _, action, data = ask(confirm, state)
    assert action == "reattempt"
    assert data == {"date": f"2026-12-{day}", "slot": slot}
    assert receipt(lang, action)
    assert "proposal" not in state


def test_revisions_and_invalid_dates():
    state, _, _, _ = ask("tomorrow morning")
    revised, _, action, _ = ask("yes, but afternoon instead", state)
    assert action is None
    assert ask("confirm", revised)[3] == {"date": "2026-12-22", "slot": "afternoon"}
    for text in [
        "Yes, but Friday instead",
        "Sunday",
        "tomorrow or Wednesday",
        "yesterday evening",
        "in 4 days",
    ]:
        updated, _, action, _ = ask(text, state)
        assert action is None and "proposal" not in updated
        assert ask("yes", updated)[2] is None
    past = NOW.replace(hour=17)
    assert "proposal" not in ask("today morning", now=past)[0]
    assert ask("yes", state, now=past + timedelta(days=1))[2] is None
    assert "proposal" not in ask("tomorrow evening", now=NOW.replace(day=26))[0]


def test_disallowed_and_negated_confirmations():
    state = ask("tomorrow morning")[0]
    for text in ["yes but wait", "no", "not now", "yes if I get a discount", "don't cancel"]:
        assert ask(text, state)[2] not in {"rto", "reattempt", "prepaid", "address_update"}
    assert ask("yes")[2] is None
    assert ask("please don't return the parcel")[2] is None


def test_address_preserves_fields_and_checks_pin():
    calls = []

    def verify(pin):
        calls.append(pin)
        return pin == "600001"

    state, _, action, _ = ask(
        "Flat 9, Test Street, near Library, PIN 60001", reason=REASONS[1], check=verify
    )
    assert not calls and action is None and "proposal" not in state
    state, _, _, _ = ask("600099", state, check=verify)
    assert calls == ["600099"] and "proposal" not in state
    state, _, _, _ = ask("sorry 600001", state, check=verify)
    assert calls[-1] == "600001"
    _, _, action, payload = ask("yes", state, check=verify)
    assert action == "address_update"
    assert payload == dict(line1="Flat 9, Test Street", landmark="Library", pincode="600001")


def test_address_fields_in_separate_messages():
    state, _, _, _ = ask("No 6, Test Road", reason=REASONS[1])
    state, _, _, _ = ask("near Example Park", state)
    state, _, _, _ = ask("110001", state)
    state, _, _, _ = ask("Actually landmark is Metro", state)
    assert ask("yes", state)[3] == dict(line1="No 6, Test Road", landmark="Metro", pincode="110001")


@pytest.mark.parametrize(
    "text,action",
    [
        ("UPI link bhej do", "prepaid"),
        ("பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?", "prepaid"),
        ("रद्द कीजिए", "rto"),
        ("Maine order nahi kiya", "rto"),
        ("I don't want this. Send it back", "rto"),
    ],
)
def test_confirm_first(text, action):
    state, _, result, _ = ask(text)
    assert result is None
    assert ask("yes", state)[2] == action


def test_interruptions(subtests):
    cases = [
        ("STOP", "opt_out"),
        ("Stop bhejna band karo", "opt_out"),
        ("Please don't message me", "opt_out"),
        ("मैसेज मत भेजो", "opt_out"),
        ("You idiots, stop wasting my time", "close_politely"),
        ("நீங்கள் பயனற்றவர்கள், தொல்லை செய்யாதீர்கள்.", "close_politely"),
        ("discount do toh le lunga", "no_promise"),
        ("free delivery?", "no_promise"),
        ("Speak to a human", "handoff"),
        ("Who won the match today?", "redirect"),
    ]
    for text, action in cases:
        with subtests.test(text=text, action=action):
            assert is_stop(text) == (action == "opt_out")
            state = ask("tomorrow morning")[0]
            state, reply, result, payload = ask(text, state)
            assert result == action and reply
            assert not payload


def test_opt_out_ignores_politeness_and_punctuation(subtests):
    cases = [
        "Kindly STOP!!",
        "Pls stop.",
        "Do not text again",
        "STOP 🙏",
        "मैसेज न करें",
        "இனி செய்தி அனுப்ப வேண்டாம்",
    ]
    for text in cases:
        with subtests.test(text=text):
            assert is_stop(text)


def test_submitted_address_with_abbreviations_and_postfix_landmark():
    state = ask(
        "My new address is No. 8, Example Rd., Park ke paas, pin 110001", reason="ADDRESS_ISSUE"
    )[0]
    assert ask("yes, please", state)[3] == {
        "line1": "No. 8, Example Rd.",
        "landmark": "Park",
        "pincode": "110001",
    }


def test_uncertain_address_never_substitutes_a_pin_for_a_house():
    state = ask("110001", reason="ADDRESS_ISSUE")[0]
    state = ask("110002", state)[0]
    assert "proposal" not in state
    assert state["draft"] == {"pincode": "110002"}


def test_language_change_preserves_only_the_pending_proposal():
    state = ask("tomorrow evening")[0]
    switched, text, action, _ = ask("தமிழ்", state)
    assert switched["lang"] == "ta" and "மாலை" in text and action is None
    assert ask("ஆம்", switched)[3] == {"date": "2026-12-22", "slot": "evening"}


def test_semantic_fallback_cannot_write(monkeypatch):
    monkeypatch.delenv("DISABLE_INTENT_MODEL", raising=False)
    state, _, action, _ = ask("Could I make a digital payment?")
    assert action is None and state["proposal"]["action"] == "prepaid"
    monkeypatch.setenv("DISABLE_INTENT_MODEL", "1")
    assert ask("Could I make a digital payment?")[2] == "redirect"


def test_yes_is_not_an_address_or_payment_decision():
    state = ask("House 3, Test Avenue, 110001", reason="ADDRESS_ISSUE")[0]
    state, _, action, _ = ask("yes", state)
    assert action is None and state["wanted"] == "landmark"
    assert "proposal" not in state
    state = ask("near School", state)[0]
    assert state["proposal"]["payload"]["landmark"] == "School"
    state, _, action, _ = ask("yes", reason="COD_NOT_READY")
    assert action is None and "proposal" not in state


def test_negated_slot_needs_clarification():
    state = ask("tomorrow morning")[0]
    state, _, action, _ = ask("not tomorrow please", state)
    assert action is None and "proposal" not in state


def test_confirmation_cannot_change_pending_action():
    proposal = ask("please return this")[0]
    assert ask("yes, return this", proposal)[2] == "rto"
    assert ask("yes?", proposal)[2] is None
    assert ask("yes, send the link", proposal)[2] is None
    assert ask("yes, return it", ask("tomorrow evening")[0])[2] is None


@pytest.mark.parametrize(
    "text", ["no return, keep the order", "not a return", "I do not want this returned"]
)
def test_declining_a_return_never_becomes_a_new_return_proposal(text):
    state = ask("return it")[0]
    state, _, action, _ = ask(text, state)
    assert action is None and "proposal" not in state
    assert ask("yes", state)[2] != "rto"


def test_short_pin_correction_keeps_the_house_and_clears_stale_consent():
    state = ask("Address change, Flat 17 near Blue Gate PIN 110001", reason=REASONS[1])[0]
    state = ask("PIN 1234", state)[0]
    assert state["draft"] == dict(line1="Flat 17", landmark="Blue Gate")
    assert "proposal" not in state
    state = ask("110002", state)[0]
    assert ask("yes", state)[3] == dict(line1="Flat 17", landmark="Blue Gate", pincode="110002")
