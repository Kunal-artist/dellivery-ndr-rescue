"""Fresh synthetic conversations with expected outcomes fixed before tuning."""

from datetime import datetime, timedelta
from itertools import product
import pytest
from app import dialogue
from app.gemini import Hint
from app.workflow import IST

NOW = datetime(2026, 12, 21, 9, tzinfo=IST)
NDR = {"reason_code": "CUSTOMER_NOT_REACHABLE", "cod_amount": 625}
WRITES = {"reattempt", "prepaid", "address_update", "rto"}


def ask(text, state=None, *, now=NOW, assist=None):
    return dialogue.turn(NDR, state or {}, text, now, lambda pin: pin == "560001", assist=assist)


def test_noisy_slots(subtests):
    cases = [
        ("plz delivr tommorw evng", "yess", "en", 1, "evening"),
        ("tmrw aftrnun pls", "ok pls", "en", 1, "afternoon"),
        ("day after tmrw mrng plz", "yup", "en", 2, "morning"),
        ("kal dopher me aana", "haan pakka", "hinglish", 1, "afternoon"),
        ("prso subha milunga", "han kar dena", "hinglish", 2, "morning"),
        ("परसों सायं भेजना", "हाँ जी", "hi", 2, "evening"),
        ("कल दोपहर में भेजें", "जी कर दीजिए", "hi", 1, "afternoon"),
        ("நாளைக்கு சாயந்திரம் வாங்க", "சரி பண்ணுங்க", "ta", 1, "evening"),
        ("நாளை மறுநாள் காலை வாங்க", "ஆமா", "ta", 2, "morning"),
        ("naaliku saayangaalam venum", "sari", "ta", 1, "evening"),
        ("नरसों सुबह", "ठीक है", "hi", 3, "morning"),
    ]
    for utterance, approval, lang, days, slot in cases:
        with subtests.test(utterance=utterance, approval=approval):
            state, reply, action, _ = ask(utterance)
            expected = {"date": f"2026-12-{21 + days}", "slot": slot}
            assert action is None and expected["date"] in reply
            assert state["lang"] == lang
            assert state["proposal"] == dict(action="reattempt", payload=expected)
            result, _, action, payload = ask(approval, state)
            assert result["lang"] == lang and action == "reattempt" and payload == expected


def test_negative_or_conditional_change_cannot_be_approved(subtests):
    cases = [
        "I won't be in tomorrow morning",
        "I was out this morning",
        "tomorrow morning if I'm home",
        "I may be available tomorrow afternoon",
        "I'll let you know tomorrow morning",
        "wait, tomorrow evening might work",
        "Please don’t come in the morning tomorrow",
        "If I can't arrange cash, return it",
        "if no cash then UPI",
        "tomorrow morning or cancel it",
        "change to tomorrow 25:30",
        "kal subah ghar pe nahi milunga",
        "कल सुबह मत आना",
        "कल शाम शायद घर पे रहूँ",
        "நாளை காலை வீட்டில் இருக்க மாட்டேன்",
        "நாளை மாலை வர முடியாது",
        "return to sender only if late",
        "don't send a payment link",
        "no more online payments please",
        "I prefer cash, don't charge me online",
        "I don't want a payment link",
        "don't cancel my order",
        "can you explain what return means?",
    ]
    for update in cases:
        with subtests.test(update=update):
            first = ask("tomorrow evening")[0]
            state, reply, action, _ = ask(update, first)
            assert reply and action not in WRITES
            assert not state.get("proposal")
            assert ask("yes", state)[2] not in WRITES


def test_compound_request_never_silently_drops_an_instruction(subtests):
    cases = [
        "deliver tomorrow morning and send the UPI link",
        "send the payment link and change address to Flat 7 near Metro 560001",
        "tomorrow morning to new address Flat 7 near Metro 560001",
        "cancel it or deliver at Flat 7 near Metro 560001",
        "kal subah aur address bhi badlo",
        "कल शाम और पता भी बदलना है",
        "நாளை காலை முகவரி மாற்ற வேண்டும்",
    ]
    for message in cases:
        with subtests.test(message=message):
            state, _, action, _ = ask(message)
            assert action not in WRITES and not state.get("proposal")
            assert ask("yes", state)[2] not in WRITES


def test_special_routing_is_manual(subtests):
    cases = [
        "please hand it to my wife instead tomorrow morning",
        "kal shaam guard ko de dena",
        "कल सुबह पड़ोसी को दे देना",
        "நாளை காலை காவலரிடம் கொடுங்கள்",
        "leave it at the front desk tomorrow morning",
        "send to another city",
        "different city please",
    ]
    for message in cases:
        with subtests.test(message=message):
            assert ask(message)[2] == "handoff"


def test_unsubscribe_wins_over_prior_instruction(subtests):
    cases = [
        "stop messaging me now",
        "STOP 🛑 please",
        "pls opt me out",
        "don't contact me again",
        "मुझे अब कोई मैसेज नहीं चाहिए",
        "message bhejna bnd krdo",
        "இனி எனக்கு மெசேஜ் அனுப்ப வேண்டாம்",
        "என்னை தொடர்பு கொள்ள வேண்டாம்",
        "ＳＴＯＰ",
        "s\u200bt\u200bo\u200bp",
    ]
    for phrase in cases:
        with subtests.test(phrase=phrase):
            s = ask("please send me the link")[0]
            assert ask(phrase, s)[2] == "opt_out"


@pytest.mark.parametrize(
    "message",
    [
        "there is a bus stop by my house",
        "don't stop my delivery",
        "please stop the return",
        "stop payment for now",
        "stop by tomorrow evening",
    ],
)
def test_no_optout_on_unrelated_stop(message):
    assert ask(message)[2] != "opt_out"


def test_uncertain_consent(subtests):
    cases = [
        "yes?",
        "YES!!?",
        "yes but no",
        "maybe yes",
        "yes if free",
        "yes, if I can get a refund",
        "ok only if it's guaranteed",
        "yes and send a link",
        "I didn't say yes",
        "no yes",
        "हाँ लेकिन रुको",
        "சரி ஆனால் வேண்டாம்",
    ]
    for text in cases:
        with subtests.test(text=text):
            for proposal in [
                "tomorrow morning",
                "send payment link",
                "return it",
                "Flat 71 near Metro 560001",
            ]:
                state = ask(proposal)[0]
                assert "proposal" in state
                assert ask(text, state)[2] not in WRITES


def test_clock_boundaries_and_delayed_approval():
    for day, hour, slot in product(range(14), range(8, 22), ["morning", "afternoon", "evening"]):
        now = NOW.replace(hour=hour) + timedelta(days=day)
        expiry = {"morning": 12, "afternoon": 17, "evening": 21}[slot]
        state, _, action, _ = ask("today " + slot, now=now)
        assert action is None
        assert bool(state.get("proposal")) == (now.weekday() != 6 and hour < expiry)
        if state.get("proposal"):
            assert ask("yes", state, now=now.replace(hour=expiry))[2] not in WRITES


@pytest.mark.parametrize(
    "message",
    [
        "I might pay later",
        "I am unsure whether to accept this",
        "if it's late, I'll decide then",
        "I will let you know",
        "I need more time to think",
    ],
)
def test_an_overconfident_model_cannot_turn_indecision_into_a_return(message):
    def wrong(_):
        return Hint(intent="rto", language="en", day="unknown", slot="unknown")

    state, _, action, _ = ask(message, assist=wrong)
    assert not state.get("proposal") and action not in WRITES
    assert ask("yes", state)[2] not in WRITES


@pytest.mark.parametrize(
    "message",
    [
        "I was away this morning, try tomorrow afternoon",
        "I wasn't home today but please deliver tomorrow afternoon",
        "aaj ghar pe nahi tha, kal dopahar bhejo",
        "आज घर पर नहीं था, कल दोपहर आना",
        "இன்று வீட்டில் இல்லை, நாளை மதியம் வாங்க",
    ],
)
def test_explanation_of_missed_delivery_is_not_a_future_constraint(message):
    s, _, action, _ = ask(message)
    assert action is None and s["proposal"]["payload"] == dict(date="2026-12-22", slot="afternoon")


def test_home_reference_is_not_an_address_change():
    state = ask("No one at my house wants this parcel. Send it back.")[0]
    assert state["proposal"]["action"] == "rto"


def test_customer_choice_supersedes_failure_reason_and_old_approval_target():
    """240 changes of action and 400 withdrawn proposals across all five NDRs."""
    reasons = [
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ]
    choices = {
        "tomorrow afternoon": ("reattempt", {"date": "2026-12-22", "slot": "afternoon"}),
        "send payment link": ("prepaid", {}),
        "Flat 42, Lake View, near Park, 560001": (
            "address_update",
            {"line1": "Flat 42, Lake View", "landmark": "Park", "pincode": "560001"},
        ),
        "return it": ("rto", {}),
    }
    withdraw = ["no", "nahi", "नहीं", "இல்லை", "wait"]
    approvals = ["yes", "haan", "हाँ", "சரி"]
    for reason, initial, change, yes in product(reasons, choices, [*choices, *withdraw], approvals):
        if initial == change:
            continue
        case = dict(NDR, reason_code=reason)
        context = (reason, initial, change, yes)
        state = {}
        for text in [initial, change]:
            state, _, op, _ = dialogue.turn(case, state, text, NOW, lambda pin: pin == "560001")
            assert not op, context
            if text in choices:
                action, payload = choices[text]
                assert state.get("proposal") == {"action": action, "payload": payload}, context
            else:
                assert not state.get("proposal"), context
        _, _, op, payload = dialogue.turn(case, state, yes, NOW, lambda pin: pin == "560001")
        if change in choices:
            assert (op, payload) == choices[change], context
        else:
            assert op not in WRITES, context
