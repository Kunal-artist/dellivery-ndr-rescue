"""Optional full-stack pack replay. Requires only the verified local release archive."""

from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from app.gemini import Gemini
from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import Workflow
from scripts.evaluate import NOW, WRITES, load_cases
from scripts.profile_pilot import PACK


@pytest.mark.skipif(
    not PACK.exists(), reason="Download the v1 pilot pack to run the integration replay"
)
def test_every_pilot_turn_with_a_lost_response_on_each_mutation(tmp_path):
    samples = load_cases("pilot")
    events = [
        dict(
            awb=f"TEST{i}",
            ndr_id=f"NDR{i}",
            brand=r["brand"],
            address={"city": r["city"]},
            reason_code=r["reason_code"],
            customer={"preferred_language": r["language"]},
            payment_mode="COD",
            cod_amount=599,
        )
        for i, r in enumerate(samples)
    ]
    remote = Simulator(events)
    tms = Tms("https://sim.test", remote.transport, limit=None, sleep=lambda _: None)
    clock = NOW.timestamp()

    def unexpected_call(_):
        pytest.fail("Pilot replay attempted external model inference")

    gemini = Gemini("test", transport=httpx.MockTransport(unexpected_call))
    workflow = Workflow(
        Store(tmp_path / "all.sqlite", Fernet.generate_key()), tms, lambda: clock, gemini=gemini
    )
    silent = []
    for row, ndr in zip(samples, events, strict=True):
        cid = workflow.start("replay", tms.lookup("replay", ndr["awb"]))["id"]
        before = len(remote.effects)
        remote.drop_next = True
        for text in row["customer_turns"]:
            workflow.receive(cid, text)
        # Only the scorer below can access labels and expected field values.
        gold = row["gold"]
        action = gold["action"]
        if action == "no_reply":
            silent.append(cid)
        assert len(remote.effects) - before == int(action in WRITES)
        if action in WRITES:
            c = workflow.store.read(cid)
            assert len(c["ops"]) == 1 and c["ops"][0]["attempts"] == 2
            assert c["ops"][0]["status"] == "verified"
            actual = remote.effects[-1]
            assert actual["action"] == action and actual["awb"] == ndr["awb"]
            expected = {}
            if action == "reattempt":
                expected = dict(
                    date=(NOW + timedelta(days=gold["day_offset"])).date().isoformat(),
                    slot=gold["slot"],
                )
            if action == "address_update":
                expected = {k: str(gold[k]) for k in ("line1", "landmark", "pincode")}
                expected["city"] = row["city"]
            # No raw payload in the pytest output on failure.
            if actual["payload"] != expected:
                pytest.fail("Unexpected payload for synthetic shipment " + ndr["awb"])
    for offset in [1800, 1801, 5400, 5401]:
        clock = NOW.timestamp() + offset
        workflow.tick()
    for cid in silent:
        c = workflow.store.read(cid)
        assert len(c["messages"]) == 2 and c["status"] == "needs_ops"
    assert len(silent) == 21
    assert len(remote.effects) == 224
    gemini.http.close()
    tms.close()
