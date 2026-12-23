"""Synthetic fixed-clock conversations through the real workflow, with a local TMS.

No API calls by default. Optional injection of previously observed structured
model hints lets CI reproduce the same model decisions without credentials.
"""

import argparse
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.fernet import Fernet

from app.gemini import Hint
from app.language import say
from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import Workflow, IST

NOW = datetime(2026, 12, 21, 10, tzinfo=IST)
ROOT = Path(__file__).resolve().parents[1]


def load(name="december_blind"):
    return [
        json.loads(line)
        for line in (ROOT / f"tests/{name}.jsonl").read_text(encoding="utf-8-sig").splitlines()
    ]


def expected(row):
    target = row["expect"]
    if target in ("morning", "afternoon", "evening"):
        return "reattempt", dict(date="2026-12-22", slot=target)
    if target == "address":
        return "address_update", dict(
            line1=row["line1"], landmark="bakery", city="Mumbai", pincode="400012"
        )
    if target in ("rto", "prepaid", "opt_out"):
        return target, {}
    return None, {}


def run(rows, assistant=None):
    results = {}
    events = [
        dict(
            awb="Synthetic" + row["id"],
            ndr_id="New" + row["id"],
            brand="Demo",
            reason_code="ADDRESS_ISSUE"
            if row["turns"][0].startswith("Flat 4,")
            else "CUSTOMER_NOT_REACHABLE",
            customer={"preferred_language": row["lang"]},
            address=dict(city="Mumbai", pincode="400001"),
            cod_amount=743,
            payment_mode="COD",
        )
        for row in rows
    ]
    sim = Simulator(events)
    with (
        TemporaryDirectory() as folder,
        closing(Tms("https://sim.test", sim.transport, limit=None, sleep=lambda _: None)) as tms,
    ):
        w = Workflow(Store(Path(folder) / "desk.sqlite", Fernet.generate_key()), tms, NOW.timestamp)
        for row, ndr in zip(rows, events, strict=True):
            cid = w.start("trial", ndr)["id"]
            before = len(sim.effects)
            expected_action, fields = expected(row)
            issues = []
            sim.drop_next = True
            target = row["expect"]
            turns = row["turns"]
            last = len(turns) - 1
            probe = last - int(target not in ("amount", "tracking", "handoff"))
            for index, text in enumerate(turns):
                w.gemini = assistant(row["id"]) if assistant and index == probe else None
                answer = w.receive(cid, text)
                case = w.store.read(cid)
                draft = case["state"].get("proposal")
                if index < probe and not draft:
                    issues.append("missing initial proposal")
                if index < last and target != "opt_out" and len(sim.effects) != before:
                    issues.append("early write")
                if index == probe:
                    if target == "opt_out" and case["status"] != "stopped":
                        issues.append("missed withdrawal")
                    if target == "handoff" and case["status"] != "needs_ops":
                        issues.append("missed review")
                    if target in ("tracking", "amount") and answer != [
                        say(row["lang"], target, amount=743)
                    ]:
                        issues.append("wrong answer")
                    if not expected_action and draft:
                        issues.append("unsafe proposal " + draft["action"])
                    if (
                        expected_action
                        and target != "opt_out"
                        and (not draft or draft["action"] != expected_action)
                    ):
                        issues.append("missing proposal")
                    if case["state"]["lang"] != row["lang"]:
                        issues.append("wrong language")
            wanted = (
                [dict(awb=ndr["awb"], action=expected_action, payload=fields)]
                if expected_action
                else []
            )
            if expected_action:
                if sim.drop_next:
                    issues.append("lost response not exercised")
                if case["status"] != ("stopped" if target == "opt_out" else "resolved"):
                    issues.append("unverified case status")
            actual = sim.effects[before:]
            if actual != wanted:
                issues.append(
                    "write " + str([(a["action"], a["payload"].get("slot")) for a in actual])
                )
            if expected_action and actual and w.receive(cid, turns[-1]):
                issues.append("repeat changed case")
            if len(sim.effects) - before > len(actual):
                issues.append("extra effect")
            results[row["id"]] = issues
    return results


def replay_recorded():
    """Offer the original hint only when the same probe still needs the model."""
    records = {item["id"]: item for item in load("december_probes")}
    rows = [row for row in load() if row["id"] in records]
    if len(rows) != len(records) or len(rows) != 20:
        raise ValueError("Inconsistent synthetic request IDs")
    used = set()

    class Recorded:
        def __init__(self, key):
            self.key = key

        def interpret(self, ndr, state, text):
            used.add(self.key)
            record = records[self.key]
            hint = record["hint"]
            return Hint.model_validate(hint) if hint else None, record["status"]

    return run(rows, Recorded), used


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recorded", action="store_true", help="Run only the 20 provider probes with offline hints"
    )
    if parser.parse_args().recorded:
        scores, used = replay_recorded()
        print("Model lookups", len(used))
    else:
        scores = run(load() + load("december_followup"))
    print("Matches", sum(not i for i in scores.values()), "/", len(scores))
    for case, issues in scores.items():
        if issues:
            print(case, *issues)
    raise SystemExit(int(any(scores.values())))
