"""Independent regression cases. This suite never needs an API key."""

from itertools import permutations, product

import pytest

from app.dialogue import turn
from scripts.blind_replay import NOW, load, run

PERIODS = {
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "शाम", "மாலை"),
}
ABSENCES = (
    "I can’t be there",
    "I'm at a hospital",
    "I'm not free",
    "busy with classes",
    "I'm abroad",
    "away from home",
    "no one will be here",
    "not a good time",
    "I will be at work",
    "I'm occupied",
    "any time except",
    "cannot accept",
    "do not deliver",
    "on holiday",
    "I'll be on a flight",
    "please skip",
    "I won't be at home",
    "I'm leaving town",
)


@pytest.mark.parametrize("name,size", [("december_blind", 89), ("december_followup", 30)])
def test_lost_response_and_duplicate_confirmation(name, size):
    rows = load(name)
    scores = run(rows)
    assert len(scores) == len(rows) == size
    assert not {k: v for k, v in scores.items() if v}


def local_only(text):
    pytest.fail("Consent, disputed payments and rejected slots must be decided locally")


def step(state, text):
    return turn(
        {"reason_code": "CUSTOMER_NOT_REACHABLE"},
        state,
        text,
        NOW,
        lambda pin: True,
        assist=local_only,
    )


@pytest.mark.parametrize("old,new", permutations(PERIODS, 2))
def test_explicit_alternative_replaces_both_date_and_time(old, new):
    a, b = PERIODS[old], PERIODS[new]
    state = step({}, "Thursday " + old)[0]
    for text in (
        f"tomorrow {a[0]} is impossible, {b[0]} instead",
        f"tomorrow {b[0]} instead of {a[0]}",
        f"kal {a[1]} ki jagah {b[1]} bhej do",
        f"कल {a[2]} की जगह {b[2]} को भेजना",
        f"நாளை {a[3]} வேண்டாம் {b[3]} வரவும்",
    ):
        updated, _, action, _ = step(state, text)
        assert action is None, text
        assert step(updated, "yes")[2:] == ("reattempt", {"date": "2026-12-22", "slot": new}), text


def test_negative_time_revokes_previous_approval(subtests):
    for period, absence in product(PERIODS, ABSENCES):
        with subtests.test(period=period, absence=absence):
            state = step({}, "Thursday " + period)[0]
            assert state["proposal"]
            updated, _, action, _ = step(state, f"{absence} tomorrow {period}")
            assert not updated.get("proposal") and action is None
            assert step(updated, "yes")[2] is None


def test_sensitive_decisions_do_not_depend_on_model_or_quota():
    for row in load() + load("december_followup"):
        if row["expect"] not in {"hold", "handoff", "opt_out"}:
            continue
        state = {"lang": row["lang"]}
        for text in row["turns"]:
            state, _, action, _ = step(state, text)
            if action == "opt_out":
                break
        assert not state.get("proposal"), row["id"]
