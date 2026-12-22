"""Additional synthetic, multilingual conversations through the two judge hooks."""

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app
from app.simulator import Simulator
from app.tms import Tms
from app.workflow import IST


def test_independent_customer_paths_with_lost_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("TMS_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    today = datetime.now(IST).date()
    date = (today + timedelta(days=2 if today.weekday() == 5 else 1)).isoformat()
    scenarios = [
        (
            "CUSTOMER_NOT_REACHABLE",
            "hinglish",
            [f"{date} subah please", "subah nahi, shaam", "haan ji"],
            "reattempt",
            dict(date=date, slot="evening"),
        ),
        (
            "FUTURE_DELIVERY_REQUESTED",
            "hi",
            [f"{date} दोपहर", "शाम को कर दो", "जी हाँ"],
            "reattempt",
            dict(date=date, slot="evening"),
        ),
        (
            "ADDRESS_ISSUE",
            "en",
            ["House 71, Park View near Metro Gate, PIN 999999", "560001", "correct"],
            "address_update",
            dict(
                line1="House 71, Park View",
                landmark="Metro Gate",
                city="Bengaluru",
                pincode="560001",
            ),
        ),
        ("COD_NOT_READY", "ta", ["யுபிஐ மூலம் செலுத்த வேண்டும்", "ஆம்"], "prepaid", {}),
        ("CUSTOMER_REFUSED", "hi", ["यह मेरा ऑर्डर नहीं है", "हाँ वापस भेजो"], "rto", {}),
        (
            "COD_NOT_READY",
            "en",
            ["Please send me a payment link", "wait, I already paid twice", "yes"],
            None,
            None,
        ),
        ("CUSTOMER_REFUSED", "en", ["Send it back", "No, do not return it", "yes"], None, None),
        ("ADDRESS_ISSUE", "ta", ["இனி செய்தி அனுப்பாதீர்கள்"], "opt_out", {}),
    ]
    fixtures = [
        dict(
            awb=f"AWB{i}",
            ndr_id=f"N{i}",
            reason_code=reason,
            customer={"preferred_language": lang},
            address={"city": "Bengaluru"},
        )
        for i, (reason, lang, *_) in enumerate(scenarios)
    ]
    sim = Simulator(fixtures)
    transport = Tms("https://test.invalid", sim.transport, limit=None, sleep=lambda _: None)
    root = "/api/eval/conversations"
    try:
        with TestClient(create_app(live=transport)) as api:
            for i, (_, lang, turns, action, payload) in enumerate(scenarios):
                awb = fixtures[i]["awb"]
                opening = api.post(root, json={"awb": awb, "tms_api_key": "judge"}).json()
                assert set(opening) == {"conversation_id", "messages"}
                text = opening["messages"][0]["text"]
                if lang in ("hi", "ta"):
                    low, high = (0x900, 0x97F) if lang == "hi" else (0xB80, 0xBFF)
                    assert any(low <= ord(c) <= high for c in text)
                before = len(sim.effects)
                sim.drop_next = True
                path = f"{root}/{opening['conversation_id']}/messages"
                for turn in turns:
                    assert len(sim.effects) == before, f"early write in scenario {i}"
                    response = api.post(path, json={"text": turn})
                    assert response.status_code == 200 and set(response.json()) == {"messages"}
                expected = [dict(awb=awb, action=action, payload=payload)] if action else []
                assert sim.effects[before:] == expected, f"scenario {i}"
                if action:
                    assert response.json()["messages"] and not sim.drop_next
                    assert api.post(path, json={"text": turns[-1]}).json() == {"messages": []}
                    assert sim.effects[before:] == expected
    finally:
        transport.close()
