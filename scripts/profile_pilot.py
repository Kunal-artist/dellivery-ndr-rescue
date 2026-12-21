"""Verify the public v1 archive and report aggregate counts without extracting PII."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile


PACK = Path(__file__).resolve().parents[1] / ".local" / "dellivery_pack_v1.zip"
SHA256 = "99d973cbcc404796a2636d401522fd0c63b104ad7c20dac363042fd61349bcd2"


def profile():
    if not PACK.is_file():
        raise SystemExit(f"Download the v1 release asset to {PACK} first.")
    if hashlib.sha256(PACK.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Pilot archive does not match the v1 release digest.")
    with ZipFile(PACK) as archive:
        events = [json.loads(row) for row in archive.open("ndr_events.jsonl")]
        cases = [json.loads(row) for row in archive.open("sample_conversations.jsonl")]

    by_reason = defaultdict(Counter)
    for case in cases:
        by_reason[case["reason_code"]][case["gold"]["action"]] += 1
    # Descriptive ceiling for a fixed mapping on these labels, not a model score.
    majority_hits = sum(max(counts.values()) for counts in by_reason.values())
    return {
        "events": len(events),
        "unique_ndr_ids": len({row["ndr_id"] for row in events}),
        "unique_awbs": len({row["awb"] for row in events}),
        "brands": len({row["brand"] for row in events}),
        "payment_modes": Counter(row["payment_mode"] for row in events),
        "attempt_numbers": Counter(row["attempt_no"] for row in events),
        "event_reasons": Counter(row["reason_code"] for row in events),
        "preferred_languages": Counter(
            row["customer"]["preferred_language"] or "missing" for row in events
        ),
        "refusal_remarks": Counter(
            row["courier_remark"] for row in events if row["reason_code"] == "CUSTOMER_REFUSED"
        ),
        "cases": len(cases),
        "cases_with_awb": sum(bool(row.get("awb")) for row in cases),
        "case_brands": len({row["brand"] for row in cases}),
        "case_languages": Counter(row["language"] for row in cases),
        "distinct_turn_sequences": len({tuple(row["customer_turns"]) for row in cases}),
        "turn_counts": Counter(len(row["customer_turns"]) for row in cases),
        "actions": Counter(row["gold"]["action"] for row in cases),
        "actions_by_reason": by_reason,
        "fixed_reason_mapping_best_hits": majority_hits,
        "pin_corrections": sum(bool(row["gold"].get("must_reject_pincode")) for row in cases),
        "day_offsets": Counter(
            row["gold"]["day_offset"] for row in cases if row["gold"]["action"] == "reattempt"
        ),
    }


if __name__ == "__main__":
    print(json.dumps(profile(), indent=2, sort_keys=True))
