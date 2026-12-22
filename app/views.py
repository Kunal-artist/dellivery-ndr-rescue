"""Explicit response projections. Transport credentials never cross this boundary."""

from datetime import datetime

from .dialogue import suggest
from .language import LANGUAGES
from .workflow import HUMAN


def outreach_delay(ndr, first):
    try:
        stamp = datetime.fromisoformat(ndr.get("attempted_at") or "")
        if stamp.tzinfo and first is not None and first >= stamp.timestamp():
            return first - stamp.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def summary(case):
    ndr = case["ndr"]
    customer = ndr.get("customer") or {}
    waiting_for_language = not case["replied"] and not customer.get("preferred_language")
    first = next((m["at"] for m in case["messages"] if m["actor"] == "agent"), None)
    return dict(
        id=case["id"],
        version=case["version"],
        name=customer.get("name") or "Customer",
        awb=ndr["awb"],
        brand=ndr.get("brand", "Dellivery"),
        issue=ndr["reason_code"],
        lang="auto" if waiting_for_language else case["state"]["lang"],
        attempt=ndr.get("attempt_no", 1),
        amount=ndr.get("cod_amount", 0),
        sync_issue=any(
            op["status"] == "uncertain"
            or (op["action"] == "opt_out" and op["status"] == "rejected")
            for op in case["ops"]
        ),
        status=case["status"],
        opened=case["opened"],
        updated=case["updated"],
        resolved=case["resolved"],
        outcome=case["outcome"],
        contacted=first is not None,
        contact_delay=outreach_delay(ndr, first),
        outbound=sum(m["actor"] in ("agent", "ops") for m in case["messages"]),
        inferences=sum(
            t["label"] == "Gemini interpretation"
            and t["detail"] not in ("cooldown", "daily limit", "quota unavailable")
            for t in case["timeline"]
        ),
        takeovers=sum(t["label"] == "Operator took over" for t in case["timeline"]),
        replied=case["replied"],
        last=case["timeline"][-1]["label"],
    )


def call_state(case):
    call = case.get("call")
    if call and case["status"] == "active" and not call.get("trial"):
        return {key: call[key] for key in ("status", "lang", "expires")}
    return None


def chat(case):
    lang = case["state"]["lang"]
    choices = suggest(lang) if case["state"].get("proposal") else []
    return dict(
        call=call_state(case),
        messages=case["messages"],
        version=case["version"],
        status=case["status"],
        choices=choices,
        lang=lang,
        brand=case["ndr"].get("brand", "Dellivery"),
    )


def detail(case, token, history=()):
    lang = LANGUAGES.index(case["state"]["lang"])
    confirmations = [
        t["at"]
        for t in case["timeline"]
        if t["label"] in ("Customer confirmed", "Opt-out requested")
    ]
    operations = []
    for i, op in enumerate(case["ops"]):
        item = {k: op[k] for k in ("action", "status", "attempts")}
        item["confirmed_at"] = op.get(
            "confirmed_at", confirmations[i] if i < len(confirmations) else None
        )
        item["receipt"] = (op.get("receipt") or {}).get("receipt_id")
        if op["action"] == "reattempt":
            item["booking"] = {k: op["payload"][k] for k in ("date", "slot")}
        operations.append(item)
    return dict(
        **summary(case),
        templates={key: copy[lang] for key, copy in HUMAN.items()},
        call=call_state(case),
        messages=case["messages"],
        timeline=case["timeline"],
        can_ring=case["status"] == "active"
        and not case["replied"]
        and not case.get("call")
        and not case.get("cancel_silence"),
        dispatch_review=case.get("dispatch_review", False),
        related=[
            dict(attempt=c["ndr"].get("attempt_no", 1), status=c["status"], timeline=c["timeline"])
            for c in history
            if c["id"] != case["id"]
        ],
        token=token,
        proposal=case["state"].get("proposal"),
        operations=operations,
    )
