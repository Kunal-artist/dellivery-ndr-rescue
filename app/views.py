"""Explicit response projections. Transport credentials never cross this boundary."""

from .dialogue import suggest


def summary(case):
    ndr = case["ndr"]
    customer = ndr.get("customer") or {}
    waiting_for_language = not case["replied"] and not customer.get("preferred_language")
    return dict(
        id=case["id"],
        name=customer.get("name") or "Customer",
        awb=ndr["awb"],
        brand=ndr.get("brand", "Dellivery"),
        issue=ndr["reason_code"],
        lang="auto" if waiting_for_language else case["state"]["lang"],
        attempt=ndr.get("attempt_no", 1),
        amount=ndr.get("cod_amount", 0),
        status=case["status"],
        opened=case["opened"],
        updated=case["updated"],
        resolved=case["resolved"],
        outcome=case["outcome"],
        contacted=any(m["actor"] == "agent" for m in case["messages"]),
        replied=case["replied"],
        last=case["timeline"][-1]["label"],
    )


def chat(case):
    lang = case["state"]["lang"]
    choices = suggest(lang) if case["state"].get("proposal") else []
    return dict(
        messages=case["messages"],
        status=case["status"],
        choices=choices,
        lang=lang,
        brand=case["ndr"].get("brand", "Dellivery"),
    )


def detail(case, token):
    return dict(
        **summary(case),
        messages=case["messages"],
        timeline=case["timeline"],
        token=token,
        proposal=case["state"].get("proposal"),
        operations=[{k: op[k] for k in ("action", "status", "attempts")} for op in case["ops"]],
    )
