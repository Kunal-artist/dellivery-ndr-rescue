"""Fresh customer turns with independently specified intent and consent boundaries."""

from datetime import datetime

import pytest

from app.dialogue import turn

MONDAY = datetime(2026, 12, 21, 9)


def run(*turns, reason="CUSTOMER_NOT_REACHABLE"):
    state = {}
    for text in turns:
        state, reply, action, payload = turn(
            {"reason_code": reason}, state, text, MONDAY, lambda p: p in {"560001", "600001"}
        )
    return state, reply, action, payload


@pytest.mark.parametrize(
    "request_text", ["return it", "send payment link", "Flat 7 near Mall 560001"]
)
@pytest.mark.parametrize("approval", ["book it", "yes book it"])
def test_booking_words_cannot_authorize_another_action(request_text, approval):
    assert run(request_text)[0].get("proposal")
    state, _, action, _ = run(request_text, approval)
    assert not action and "proposal" not in state


def test_replies_confirm_only_the_matching_proposal(subtests):
    cases = [
        ("I never ordered this", "please send it back", "rto", "en"),
        ("आर्डर नहीं किया", "हाँ वापस भेजो", "rto", "hi"),
        ("payment link please", "yes send me the link", "prepaid", "en"),
        ("upi se pay karunga", "haan link bhej dena", "prepaid", "hinglish"),
        ("कल शाम आएं", "हाँ पक्का", "reattempt", "hi"),
        ("நாளைக்கு சாயங்காலம்", "சரி அனுப்புங்க", "reattempt", "ta"),
        ("naalaiku evening", "seri", "reattempt", "ta"),
        ("tomorrow evening", "book it", "reattempt", "en"),
        ("कल शाम आएं", "हाँ, कल शाम को भेज दीजिए।", "reattempt", "hi"),
        ("कल शाम आएं", "हां, डिलीवरी कर दो", "reattempt", "hi"),
        ("कल शाम आएं", "हाँ, रीशेड्यूल कर दें", "reattempt", "hi"),
        ("நாளை மாலை", "ஆம், மீண்டும் டெலிவரி செய்யுங்கள்", "reattempt", "ta"),
        ("நாளை மாலை", "சரி, நாளை மாலை கொண்டு வாருங்கள்", "reattempt", "ta"),
        ("payment link please", "हाँ, पेमेंट लिंक भेज दीजिए", "prepaid", "hi"),
        ("payment link please", "हाँ लिंक भेज दो", "prepaid", "hi"),
        ("payment link please", "ஆம், லிங்க் அனுப்புங்கள்", "prepaid", "ta"),
        ("payment link please", "ஆம், கட்டண இணைப்பை அனுப்பவும்", "prepaid", "ta"),
        ("return it", "हाँ, वापस भेज दें", "rto", "hi"),
        ("return it", "हाँ रिटर्न कर दो", "rto", "hi"),
        ("return it", "ஆம், திருப்பி அனுப்புங்கள்", "rto", "ta"),
        ("return it", "ஆம், ரத்து செய்யுங்கள்", "rto", "ta"),
        ("Flat 7 near Mall 560001", "हाँ पता अपडेट कर दो", "address_update", "hi"),
        ("Flat 7 near Mall 560001", "ஆம், முகவரியை மாற்றுங்கள்", "address_update", "ta"),
    ]
    for request_text, approval, expected, language in cases:
        with subtests.test(request_text=request_text, approval=approval):
            first, _, before, _ = run(request_text)
            assert before is None and first["proposal"]["action"] == expected
            state, _, action, payload = run(request_text, approval)
            assert action == expected and state["lang"] == language
            if action == "reattempt":
                assert payload == {"date": "2026-12-22", "slot": "evening"}


@pytest.mark.parametrize(
    "message",
    [
        "I already paid by UPI",
        "my account was debited, send payment link again",
        "maine already online pay kar diya",
        "मैं पहले ही ऑनलाइन भुगतान कर चुका हूँ",
        "ஏற்கனவே ஆன்லைனில் பணம் செலுத்திவிட்டேன்",
    ],
)
def test_payment_dispute_needs_a_person(message):
    state, _, action, _ = run("pay online", message)
    assert action == "handoff" and "proposal" not in state


def test_contact_withdrawal_wins(subtests):
    cases = [
        "S T O P",
        "do not send me any more messages",
        "Please stop sending me these messages",
        "please stop pinging me",
        "mujhe msg mat bhejo",
        "अब मैसेज मत भेजो",
        "இனி செய்தி அனுப்பாதீர்கள்",
    ]
    for message in cases:
        with subtests.test(message=message):
            assert run("tomorrow morning", message)[2] == "opt_out"


def test_unknown_landmark_is_never_written(subtests):
    cases = [
        "I do not have a landmark",
        "no landmark",
        "pata nahi",
        "no idea",
        "landmark nahi hai",
        "தெரியாது",
    ]
    for text in cases:
        with subtests.test(text=text):
            state, _, action, _ = run("Flat 42 Lake Road 560001", text, reason="ADDRESS_ISSUE")
            assert "proposal" not in state
            assert action == "handoff" or state.get("wanted") == "landmark"


def test_house_only_revision_keeps_the_street_and_pin():
    state, _, action, _ = run("Flat 5, Pine Road, near Temple 560001", "my flat is 6 instead")
    assert action is None
    assert state["proposal"]["payload"] == dict(
        line1="Flat 6, Pine Road", landmark="Temple", pincode="560001"
    )


def test_incomplete_pin_never_reuses_previous_consent():
    turns = ["Flat 8 Main Road near Park PIN 560001", "actually pin is 600", "yes"]
    state, _, action, _ = run(*turns)
    assert not action and state["wanted"] == "pin"
    _, _, action, payload = run(*turns, "600001", "yes")
    assert action == "address_update" and payload["line1"] == "Flat 8 Main Road"


@pytest.mark.parametrize(
    "turn", ["not at 10am", "don't come at 10am", "I can't make 10am", "6 pm nahi", "10am வேண்டாம்"]
)
def test_rejected_time_is_not_proposed(turn):
    state, _, action, _ = run("tomorrow morning", turn)
    assert not action and "proposal" not in state


@pytest.mark.parametrize(
    "text",
    ["kal shaam 7 baje ke baad", "tomorrow before 11am", "tomorrow evening only if free delivery"],
)
def test_unavailable_constraints_require_clarification(text):
    assert "proposal" not in run(text)[0]


def test_confirmation_never_overrides_an_edit_or_another_action(subtests):
    for message in (
        "हाँ कल सुबह भेज दीजिए",
        "சரி நாளை காலை கொண்டு வாருங்கள்",
        "हाँ, डिलीवरी कर दो?",
        "ஆம், மீண்டும் டெலிவரி செய்ய வேண்டாம்",
        "हाँ, वापस भेज दीजिए",
        "ஆம், லிங்க் அனுப்புங்கள்",
        "हाँ, लेकिन डिस्काउंट दोगे तो",
        "हाँ कल शाम या सुबह भेज दो",
    ):
        with subtests.test(message=message):
            state, _, action, _ = run("tomorrow evening", message)
            assert action not in {"rto", "prepaid", "reattempt", "address_update"}
            if "सुबह भेज दीजिए" in message or "காலை" in message:
                assert state["proposal"]["payload"]["slot"] == "morning"


def test_matching_booking_echo_and_revisions(subtests):
    for request, reply, slot, lang in [
        ("Monday afternoon", "Yes, please book Monday afternoon.", "afternoon", "en"),
        ("मैंने मना नहीं किया था। सोमवार सुबह फिर भेजें।", "हाँ, सोमवार सुबह ही।", "morning", "hi"),
        ("திங்கட்கிழமை மாலை கொண்டு வாருங்கள்.", "ஆம், திங்கள் மாலை", "evening", "ta"),
        ("Thingal maalai kondu vaanga.", "seri", "evening", "ta"),
        ("Thingal kaalai parcel kondu vaanga", "aama", "morning", "ta"),
    ]:
        with subtests.test(request=request):
            state, _, action, payload = run(request, reply)
            assert action == "reattempt" and payload == {"date": "2026-12-21", "slot": slot}
            assert state["lang"] == lang
    for change in [
        "Yes, please book Tuesday afternoon.",
        "Yes, Monday morning?",
        "हाँ, मंगलवार शाम ही।",
        "Yes, please book Monday afternoon if free",
        "Yes but not Monday",
    ]:
        with subtests.test(change=change):
            assert not run("Monday afternoon", change)[2]
    state = run("Monday afternoon", "Yes, please book Tuesday afternoon.")[0]
    assert state["proposal"]["payload"]["date"] == "2026-12-22"


def test_distinguish_complaints_retractions_and_window_constraints(subtests):
    for text in [
        "You idiots, I want a human now!",
        "Your courier is useless and this service is bullshit. You never even called me!",
    ]:
        with subtests.test(text=text):
            assert run(text)[2] == "handoff"
    assert run("You idiots!")[2] == "close_politely"
    assert run("You idiots, I want a human now! STOP")[2] == "opt_out"
    assert run("return it", "Do not return it, I want delivery instead.")[0]["wanted"] == "day"
    state, _, action, _ = run(
        "UPI please",
        "Don't switch me to prepaid. I will have cash on Monday morning; please bring it then.",
    )
    assert not action and state["proposal"]["action"] == "reattempt"
    assert state["draft"]["slot"] == "morning"
    request = "I'll be home Monday only from 2 to 4 pm. Can you come then?"
    state, reply, action, _ = run(request)
    assert not action and "guarantee" in reply and "afternoon" in reply
    assert state["draft"] == {"date": "2026-12-21", "slot": "afternoon"}
    assert run(request, "yes")[2] == "reattempt"
    for ambiguous in [
        "Monday from 11 am to 2 pm",
        "Monday from 4 to 2 pm",
        "Monday from 1 to 2 pm or 6 pm",
        "Monday not from 2 to 4 pm",
    ]:
        with subtests.test(text=ambiguous):
            assert "proposal" not in run("Tuesday morning", ambiguous)[0]


def test_landmark_correction_and_city_are_separate():
    request = "Flat 4, 19 Paper Lane, near the blue clock, PIN 000000"
    edit = "No, the landmark is green tower, not blue clock."
    state, reply, action, _ = run(request, "560001", edit)
    assert not action and "blue clock" not in reply
    assert state["draft"]["landmark"] == "green tower"
    assert run(request, "560001", edit, "yes")[3] == {
        "line1": "Flat 4, 19 Paper Lane",
        "landmark": "green tower",
        "pincode": "560001",
    }
    state, _, _, _ = turn(
        {}, {}, "42 Cloud Road, near the yellow clock, Mumbai, PIN 400013", MONDAY, lambda _: True
    )
    assert state["draft"]["landmark"] == "the yellow clock"
    assert "proposal" not in run(request, "560001", "The landmark is not blue clock")[0]
