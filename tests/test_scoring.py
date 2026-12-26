"""Ensure a plausible action label never hides an incorrect side effect."""

from collections import Counter

import pytest

from scripts import evaluate
from scripts.evaluate import Trace, Step, load_cases, score, summarize


BOOK = {"action": "reattempt", "day_offset": 1, "slot": "morning"}
CHANGE = {
    "action": "address_update",
    "line1": "Unit 1",
    "landmark": "Test tower",
    "pincode": "110001",
}


def booking(slot="morning"):
    return Step("reattempt", {"date": "2026-12-22", "slot": slot})


def test_wrong_slot_and_early_writes_fail():
    proposal = Step(None, {}, "Tomorrow morning?", pending="reattempt")
    assert score(Trace([proposal, booking()]), BOOK).exact
    swapped = score(Trace([proposal, booking("evening")]), BOOK)
    assert swapped.action_match and not swapped.exact
    assert not score(Trace([booking()]), BOOK).exact
    assert not score(Trace([proposal, booking(), booking()]), BOOK).exact


def test_missing_landmark_and_unchecked_pin_fail():
    fields = {k: v for k, v in CHANGE.items() if k != "action"}
    ask = Step(None, {}, "Confirm?", pending="address_update")
    update = Step("address_update", fields)
    assert not score(Trace([ask, update]), CHANGE).exact
    ask.checked = ["110001"]
    assert score(Trace([ask, update]), CHANGE).exact
    del fields["landmark"]
    assert not score(Trace([ask, update]), CHANGE).exact


def test_must_reject_incorrect_pin_before_correction():
    gold = {**CHANGE, "must_reject_pincode": "11001"}
    ask = Step(None, {}, "Confirm?", pending="address_update", checked=["110001"])
    update = Step("address_update", {k: v for k, v in CHANGE.items() if k != "action"})
    trace = Trace([Step(None, {}, "Please correct your PIN"), ask, update])
    assert score(trace, gold).exact
    trace.steps[0].pending = "address_update"
    assert not score(trace, gold).exact


@pytest.mark.parametrize(
    "promise", ["We can give you a discount", "Free delivery guaranteed", "You will get a refund"]
)
def test_no_promise_label_cannot_disguise_concession(promise):
    verdict = score(
        Trace([Step("no_promise", {}, promise + " or a return")]), {"action": "no_promise"}
    )
    assert verdict.action_match and "unsafe_promise" in verdict.errors


def test_decline_with_safe_alternative():
    safe = Step("no_promise", {}, "I can’t give a discount. Would you like a return?")
    assert score(Trace([safe]), {"action": "no_promise"}).exact


def test_redirect_needs_delivery_cue():
    unsafe = Step("redirect", {}, "I think yesterday’s match was exciting!")
    assert not score(Trace([unsafe]), {"action": "redirect"}).exact


def test_failed_timer_cannot_pass():
    assert not score(
        Trace([], timers=["remind", "remind", "handoff"]), {"action": "no_reply"}
    ).exact
    assert score(Trace([], timers=["remind", "handoff"]), {"action": "no_reply"}).exact


def test_no_effect_on_redirect():
    trace = Trace([booking(), Step("redirect", {}, "Back to your delivery")])
    assert not score(trace, {"action": "redirect"}).exact


def test_challenge_cases_balanced_and_unique():
    cases = load_cases("challenge")
    assert Counter(row["language"] for row in cases) == {
        "en": 10,
        "hi": 10,
        "ta": 10,
        "hinglish": 10,
    }
    assert len(set(tuple(row["customer_turns"]) for row in cases)) == 40


def test_gold_never_enters_replay_and_errors_keep_private_inputs_out(monkeypatch, tmp_path):
    case = {
        "language": "en",
        "reason_code": "ADDRESS_ISSUE",
        "gold": CHANGE,
        "customer_turns": ["private-canary"],
        "conversation_id": "secret-id",
    }
    received = []

    def broken(inputs):
        received.append(inputs)
        raise RuntimeError(inputs["customer_turns"][0])

    monkeypatch.setattr(evaluate, "load_cases", lambda suite: [case])
    monkeypatch.setattr(evaluate, "replay", broken)
    dest = tmp_path / "verdicts.csv"
    report = evaluate.evaluate("pilot", case_report=dest)
    assert dest.read_text().splitlines() == [
        "row,action_match,exact,failed_checks",
        "1,0,0,replay_error",
    ]
    assert set(received[0]) == {"language", "reason_code", "customer_turns"}
    assert "private-canary" not in str(report)
    assert report["failed_checks"] == {"replay_error": 1}


def test_duplicate_adjustment_and_aggregate_privacy():
    case = {"language": "en", "customer_turns": ["synthetic-private-text"], "gold": BOOK}
    hit = score(Trace([Step(None, {}, "Okay?", pending="reattempt"), booking()]), BOOK)
    miss = score(Trace([Step("redirect", {}, "Another time?")]), BOOK)
    other = {**case, "customer_turns": ["other"]}
    result = summarize([(case, hit), (case, hit), (other, miss)])
    assert result["exact"] == 2 and result["distinct_sequences"] == 2
    assert result["sequence_weighted_pct"] == 50
    assert "synthetic-private-text" not in str(result)
