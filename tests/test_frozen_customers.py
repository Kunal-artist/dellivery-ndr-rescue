"""Frozen customer sequences, checked only after the focused regression fixes."""

from datetime import datetime

import pytest
from cryptography.fernet import Fernet

from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import IST, Workflow

# A Friday evening before a Sunday exclusion, across a calendar year.
NOW = datetime(2027, 12, 31, 18, 45, tzinfo=IST)
MISSED = "CUSTOMER_NOT_REACHABLE"
COD = "COD_NOT_READY"
REFUSED = "CUSTOMER_REFUSED"
ADDRESS = "ADDRESS_ISSUE"


@pytest.mark.parametrize(
    "reason,turns,expected,payload,language",
    [
        (
            MISSED,
            [
                "I missed it today, could the driver come again?",
                "tmrw 10am",
                "wait, evening instead",
                "looks good",
            ],
            "reattempt",
            {"date": "2028-01-01", "slot": "evening"},
            "en",
        ),
        (
            MISSED,
            ["कल दोपहर आना", "नहीं, सुबह चाहिए", "जी ठीक है"],
            "reattempt",
            {"date": "2028-01-01", "slot": "morning"},
            "hi",
        ),
        (
            MISSED,
            ["சனிக்கிழமை மதியம்", "சரி நன்றி"],
            "reattempt",
            {"date": "2028-01-01", "slot": "afternoon"},
            "ta",
        ),
        (
            MISSED,
            ["kal subha", "nhi shaam ko bhej dena", "haan pakka"],
            "reattempt",
            {"date": "2028-01-01", "slot": "evening"},
            "hinglish",
        ),
        (MISSED, ["try Sunday morning", "yes please"], None, None, "en"),
        (
            MISSED,
            ["tomorrow afternoon", "only if someone can guarantee exactly 2pm", "yes"],
            None,
            None,
            "en",
        ),
        (COD, ["cash nahi hai", "नहीं, मैं नकद दूँगा", "yes"], None, None, None),
        (
            COD,
            ["Can you send the payment link?", "money has been deducted already", "yes"],
            None,
            None,
            "en",
        ),
        (
            REFUSED,
            [
                "I never asked for this",
                "actually don't return it, tomorrow evening please",
                "yes please",
            ],
            "reattempt",
            {"date": "2028-01-01", "slot": "evening"},
            "en",
        ),
        (REFUSED, ["मैंने यह ऑर्डर नहीं किया", "हाँ वापस भेज दो"], "rto", {}, "hi"),
        (COD, ["ஆன்லைனில் பணம் செலுத்த வேண்டும்", "ஆம் சரி"], "prepaid", {}, "ta"),
        (
            ADDRESS,
            ["Flat 28, Hill View, PIN 999999", "560001", "Opposite Water Tower", "yes correct"],
            "address_update",
            {
                "city": "Bengaluru",
                "line1": "Flat 28, Hill View",
                "landmark": "Water Tower",
                "pincode": "560001",
            },
            "en",
        ),
        (ADDRESS, ["house 21 near Bus Stop 560001", "STOP!"], "opt_out", {}, None),
        (MISSED, ["connect me to a person", "tomorrow morning", "confirmed"], None, None, "en"),
        (COD, ["give me a cashback or cancel this", "yes"], None, None, "en"),
        (MISSED, ["tomorrow morning", "ok?", "no, please wait", "yes"], None, None, "en"),
    ],
)
def test_frozen_customer_paths(tmp_path, reason, turns, expected, payload, language):
    item = dict(awb="DL500", ndr_id="NDR900", reason_code=reason, address={"city": "Bengaluru"})
    remote = Simulator([item])
    tms = Tms("https://sim.test", remote.transport, limit=None, sleep=lambda _: None)

    def restart():
        return Workflow(Store(path, secret), tms, clock=NOW.timestamp)

    path, secret = tmp_path / "store.db", Fernet.generate_key()
    desk = restart()
    try:
        cid = desk.start("tenant", item)["id"]
        for turn in turns:
            assert not remote.effects
            desk = restart()
            remote.drop_next = True
            desk.receive(cid, turn)
        case = desk.store.read(cid)
        if language:
            assert case["state"]["lang"] == language
        if expected:
            assert remote.effects == [dict(awb="DL500", action=expected, payload=payload)]
            assert case["ops"][-1]["status"] == "verified"
            desk = restart()
            desk.receive(cid, turns[-1])
            assert len(remote.effects) == 1
        else:
            assert not remote.effects
    finally:
        tms.close()
