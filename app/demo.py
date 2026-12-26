"""Synthetic desk data. Uses the same orchestration and transport as interactive chat."""

import secrets
from datetime import datetime, timedelta

from .workflow import IST, Workflow

REASONS = [
    "CUSTOMER_NOT_REACHABLE",
    "COD_NOT_READY",
    "ADDRESS_ISSUE",
    "FUTURE_DELIVERY_REQUESTED",
    "CUSTOMER_REFUSED",
]
NAMES = [
    "Aarav Sharma",
    "Priya Kapoor",
    "Rohit Verma",
    "Sneha Nair",
    "Aditya Khanna",
    "Meera Desai",
    "Vikram Kulkarni",
    "Isha Rao",
    "Kiran Kumar",
    "Tara Singh",
    "Ananya Bose",
    "Dev Patel",
    "Riya Sethi",
    "Kabir Joshi",
    "Aditi Shah",
    "Manav Gupta",
]
BRANDS = ["Snitch", "Mamaearth", "Plum", "boAt", "Bewakoof"]


def shipment(index=None, reason=None, lang="en"):
    n = index if index is not None else secrets.randbelow(8000000) + 200
    ref = str(9876543210 - n)
    return dict(
        awb="DL" + ref,
        ndr_id="NDR-" + ref,
        attempted_at=datetime.now(IST).isoformat(),
        customer=dict(name=NAMES[n % len(NAMES)], preferred_language=lang),
        brand=BRANDS[n % 5],
        address={"city": "Bengaluru"},
        reason_code=reason or REASONS[n % 5],
        cod_amount=[1499, 899, 599, 1799, 749][n % 5],
        payment_mode="COD",
        attempt_no=1 + n % 2,
    )


def seed(workflow, sim, key):
    now = workflow.clock()
    for i, name in enumerate(NAMES):
        ndr = shipment(i, lang=["en", "hinglish", "en", "ta", "hi", "en"][i % 6])
        sim.events[ndr["awb"]] = ndr
        if workflow.store.find(workflow.tenant(key), ndr["ndr_id"]):
            continue
        t = now - (5 + 5 * i if i < 5 else 5 + 9 * i) * 60
        ndr["attempted_at"] = datetime.fromtimestamp(t - (4 + 7 * (i % 6)) * 60, IST).isoformat()
        replay = Workflow(workflow.store, workflow.tms, lambda: t, policies=workflow.policies)
        c = replay.start(key, ndr)
        delay = min(120 + 30 * i, 480)
        # Interpret relative days at the simulated request time, including midnight IST.
        request_at = t + delay * (2 if i == 0 else 1)
        tomorrow = datetime.fromtimestamp(request_at, IST) + timedelta(days=1)
        day = "day after tomorrow" if tomorrow.weekday() == 6 else "tomorrow"
        if i == 0:
            turns = ["I missed the courier. Can you come another day?", day + " evening please"]
        elif i in (2, 6):
            turns = ["Please connect me to a human"]
        elif i in (1, 8):
            turns = ["UPI link bhej do"]
        elif i >= 5:
            turns = [
                [day.capitalize() + " evening", "Yes"],
                ["I'd like to pay online", "Yes"],
                ["Flat 42, Palm Road, near City Hall, pincode 560001", "Yes"],
                [day.capitalize() + " morning", "Yes"],
                ["Please return the order", "Yes"],
            ][i % 5]
        else:
            turns = []
        for text in turns:
            t += delay
            replay.receive(c["id"], text)
