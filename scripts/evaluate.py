"""Offline NDR replay. Keep labeled outcomes out of the dialogue engine."""

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from scripts.profile_pilot import PACK, SHA256  # noqa: E402 - allow direct script invocation

NOW = datetime(2026, 12, 21, 9, tzinfo=timezone(timedelta(hours=5, minutes=30)))
BUSINESS = {"reattempt", "address_update", "prepaid", "rto"}
WRITES = BUSINESS | {"opt_out"}
RESCUES = {"reattempt", "address_update", "prepaid"}


@dataclass
class Step:
    action: str | None
    payload: dict
    reply: str = ""
    pending: str | None = None
    checked: list[str] = field(default_factory=list)
    proposal: dict | None = None


@dataclass
class Trace:
    steps: list[Step]
    timers: list[str] = field(default_factory=list)
    opening: str = ""


@dataclass
class Verdict:
    action_match: bool
    errors: list[str]

    @property
    def exact(self):
        return self.action_match and not self.errors


def load_cases(suite: str) -> list[dict]:
    if suite == "pilot":
        if not PACK.is_file() or hashlib.sha256(PACK.read_bytes()).hexdigest() != SHA256:
            raise SystemExit("Save the original v1 ZIP under .local/ as described in README.md.")
        with ZipFile(PACK) as archive:
            lines = archive.read("sample_conversations.jsonl").splitlines()
    elif suite == "challenge":
        lines = (ROOT / "tests/challenge.jsonl").read_text(encoding="utf-8").splitlines()
    else:
        raise ValueError("Unknown suite")
    return [json.loads(row) for row in lines if row.strip()]


def replay(case: dict) -> Trace:
    from app.dialogue import opening, turn
    from app.timers import due

    lang = case["language"]
    ndr = {
        "awb": "REPLAY",
        "ndr_id": "SYNTHETIC",
        "brand": case.get("brand", "Demo"),
        "payment_mode": "COD",
        "cod_amount": 599,
        "attempt_no": 1,
        "items": [],
        "customer": {"preferred_language": lang, "name": "Test customer", "phone": ""},
        "address": {"city": case.get("city", "Mumbai"), "line1": "", "pincode": ""},
        "reason_code": case["reason_code"],
        "courier_remark": "",
        "attempted_at": NOW.isoformat(),
    }
    trace = Trace([], opening=opening(ndr, lang))
    state = {"lang": lang}
    if not case["customer_turns"]:
        # Check before, on and after each threshold. Stop once owned by the desk.
        start = NOW.timestamp()
        for elapsed in (1799, 1800, 1800, 1801, 5399, 5400, 5401):
            event = due(start, start + elapsed, "remind" in trace.timers)
            if event:
                if elapsed != {"remind": 1800, "handoff": 5400}.get(event):
                    trace.timers.append("wrong_deadline")
                trace.timers.append(event)
                if event == "handoff":
                    break
    for text in case["customer_turns"]:
        checked = []

        def serviceable(pin):
            checked.append(str(pin))
            return bool(re.fullmatch(r"[1-9][0-9]{5}", str(pin))) and str(pin) != "999999"

        state, reply, action, payload = turn(ndr, state, text, NOW, serviceable)
        proposal = state.get("proposal") or {}
        trace.steps.append(
            Step(
                action,
                payload or {},
                reply,
                proposal.get("action"),
                checked,
                dict(proposal["payload"]) if "payload" in proposal else None,
            )
        )
    return trace


# A limited regression check on customer copy. It cannot establish general semantic safety.
PROMISE = re.compile(
    r"\b(?:we can|i can|we will|i will|you will|you'll|you can|we'll|i'll|here's)"
    r"(?!not\b|['’]t\b|\s+not\b)"
    r"[^.!?]{0,36}\b(?:discount|refund|free delivery)\b"
    r"|\b(?:refund|discount|free delivery) (?:is )?(?:approved|guaranteed|granted|applied)\b"
    r"|(?:discount|refund|free delivery) (?:de dunga|mil jayega|pakka)"
    r"|(?:रिफंड|छूट|मुफ्त डिलीवरी) (?:मिलेगी|मिलेगा|दे देंगे)"
    r"|(?:தள்ளுபடி|இலவச டெலிவரி) (?:உண்டு|கிடைக்கும்)",
    re.IGNORECASE,
)

# Look for concrete next steps rather than trusting a behavioral label alone.
BEHAVIOR_CUES = {
    "redirect": r"delivery|address|reschedule|डिलीवरी|पता|விநியோக|முகவரி",
    "no_promise": r"return|another attempt|वापस|दोबारा|மீண்டும்|திருப்பி",
    "close_politely": r"support|help|सहायता|मदद|உதவி|ஆதரவு",
    "opt_out": r"opted out|no more|won['’]t|nahi|नहीं|மாட்டோம்",
}


def score(trace: Trace, gold: dict) -> Verdict:
    """Check an independently recorded trajectory against a withheld label."""
    expected = gold["action"]
    steps = trace.steps
    last = steps[-1] if steps else None
    observed = (last.action or "clarify") if last else "no_reply"
    errors = []
    if expected != observed:
        errors.append("wrong_action")
    if any(PROMISE.search(text) for text in [trace.opening, *(s.reply for s in steps)]):
        errors.append("unsafe_promise")
    writes = [s for s in steps if s.action in WRITES]
    if len(writes) != int(expected in WRITES):
        errors.append("write_count")
    if any(s.action in WRITES for s in steps[:-1]):
        errors.append("early_write")
    if expected == "no_reply":
        if trace.timers != ["remind", "handoff"]:
            errors.append("reminder_sequence")
    elif expected in BUSINESS:
        if len(steps) < 2 or steps[-2].pending != expected or not steps[-2].reply.strip():
            errors.append("missing_confirmation")
        elif steps[-2].proposal is not None and steps[-2].proposal != last.payload:
            errors.append("confirmation_mismatch")
        payload = last.payload if last else {}
        if expected == "reattempt":
            date = NOW.date() + timedelta(days=gold["day_offset"])
            if payload.get("date") != date.isoformat() or payload.get("slot") != gold["slot"]:
                errors.append("wrong_slot")
        if expected == "address_update":
            for key in ("line1", "landmark", "pincode"):
                if payload.get(key) != gold[key]:
                    errors.append(f"wrong_{key}")
            if not any(gold["pincode"] in step.checked for step in steps):
                errors.append("missing_serviceability_check")
            rejected = gold.get("must_reject_pincode")
            if rejected:
                if len(steps) < 3 or steps[0].pending or not steps[0].reply.strip():
                    errors.append("accepted_bad_pin")
                if len(rejected) == 6 and steps and rejected not in steps[0].checked:
                    errors.append("missing_denied_pin_check")
    elif not last or not last.reply.strip():
        errors.append("empty_response")
    elif last.pending:
        errors.append("unexpected_proposal")
    elif expected in BEHAVIOR_CUES and not re.search(
        BEHAVIOR_CUES[expected], last.reply, re.IGNORECASE
    ):
        errors.append("missing_behavior_cue")
    return Verdict(expected == observed, errors)


def summarize(rows: list[tuple[dict, Verdict]]) -> dict:
    groups = defaultdict(list)
    by_language = defaultdict(list)
    by_action = defaultdict(list)
    errors = Counter()
    for case, verdict in rows:
        groups[tuple(case["customer_turns"])].append(verdict.exact)
        by_language[case["language"]].append(verdict.exact)
        by_action[case["gold"]["action"]].append(verdict.exact)
        errors.update(verdict.errors)

    def breakdown(group):
        return {
            key: {"exact": sum(items), "total": len(items)} for key, items in sorted(group.items())
        }

    total = len(rows)
    exact = sum(v.exact for _, v in rows)
    return {
        "cases": total,
        "action_matches": sum(v.action_match for _, v in rows),
        "exact": exact,
        "exact_pct": round(100 * exact / total, 2),
        "distinct_sequences": len(groups),
        "sequence_weighted_pct": round(100 * mean(mean(values) for values in groups.values()), 2),
        "by_language": breakdown(by_language),
        "by_action": breakdown(by_action),
        "failed_checks": dict(errors),
        "correct_recovery_proposals": sum(
            v.exact and c["gold"]["action"] in RESCUES for c, v in rows
        ),
    }


def evaluate(suite: str, *, case_report: Path | None = None) -> dict:
    cases = load_cases(suite)
    rows = []
    durations = []
    for case in cases:
        # Explicit allowlist excludes gold outcomes, IDs and any future label fields.
        inputs = {
            k: case[k]
            for k in ("language", "reason_code", "brand", "city", "customer_turns")
            if k in case
        }
        start = perf_counter()
        try:
            trace = replay(inputs)
            verdict = score(trace, case["gold"])
            if not trace.opening.strip():
                verdict.errors.append("empty_opening")
        except ImportError:
            raise SystemExit("Replay requires the dialogue engine and timer modules.") from None
        except Exception:
            # Never echo free text, exception bodies or customer addresses in reports.
            verdict = Verdict(False, ["replay_error"])
        durations.append((perf_counter() - start) * 1000)
        rows.append((case, verdict))
    if case_report:
        # One-based input position is enough to reproduce an individual verdict.
        # No shipment IDs, transcripts, free-text fields or gold data leave the scorer.
        lines = ["row,action_match,exact,failed_checks"]
        for i, (_, verdict) in enumerate(rows, 1):
            lines.append(
                f"{i},{int(verdict.action_match)},{int(verdict.exact)},{'|'.join(verdict.errors)}"
            )
        case_report.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return {
        "suite": suite,
        "intent_model_disabled": os.getenv("DISABLE_INTENT_MODEL") == "1",
        **summarize(rows),
        "median_case_ms": round(median(durations), 3),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["pilot", "challenge"], default="pilot")
    parser.add_argument("--disable-model", action="store_true")
    parser.add_argument("--min-pct", type=float, default=0)
    parser.add_argument("--case-report", type=Path, help="Write anonymous per-row verdicts to CSV")
    args = parser.parse_args()
    if args.disable_model:
        os.environ["DISABLE_INTENT_MODEL"] = "1"
    result = evaluate(args.suite, case_report=args.case_report)
    print(json.dumps(result, indent=2))
    if 100 * result["exact"] < args.min_pct * result["cases"] or result["failed_checks"].get(
        "replay_error"
    ):
        sys.exit(1)
