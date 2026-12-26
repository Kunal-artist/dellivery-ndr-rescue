"""Regressions for duplicate events, replayed approvals and suppression boundaries."""

import httpx
import pytest
from cryptography.fernet import Fernet

from app import views
from app.simulator import Simulator
from app.store import Store
from app.tms import Tms, TmsError
from app.workflow import Workflow, Blocked

NDR = dict(
    awb="DL1",
    ndr_id="F1",
    attempt_no=1,
    customer={"phone": "+91 98765 43210"},
    reason_code="CUSTOMER_NOT_REACHABLE",
)
SECOND = dict(NDR, ndr_id="F2", attempt_no=2)
OTHER = dict(NDR, ndr_id="F3", awb="DL2", customer={"phone": "9876543210"})


@pytest.fixture
def run(tmp_path):
    remote = Simulator([NDR, OTHER])
    tms = Tms("https://test.invalid", remote.transport, limit=None, sleep=lambda _: None)
    w = Workflow(Store(tmp_path / "cases.sqlite", Fernet.generate_key()), tms, lambda: 1797823800)
    yield w, remote
    tms.close()


@pytest.mark.parametrize("phone", ["9876543210", "9222222222"])
def test_new_attempt_invalidates_prior_approval(run, phone):
    w, remote = run
    old = w.start("key", NDR)["id"]
    w.receive(old, "tomorrow morning")
    latest = w.start("key", dict(SECOND, customer={"phone": phone}))
    assert not w.receive(old, "yes")
    assert not w.store.read(old)["state"].get("proposal")
    assert w.store.read(old)["status"] == "closed"
    w.receive(latest["id"], "tomorrow evening")
    w.receive(latest["id"], "yes")
    assert [effect["payload"]["slot"] for effect in remote.effects] == ["evening"]


def test_out_of_order_delivery_does_not_restart_chat(run):
    w, _ = run
    current = w.start("key", SECOND)
    stale = w.start("key", NDR)
    assert not stale["messages"] and stale["status"] == "closed"
    assert w.store.read(current["id"])["status"] == "active"
    assert w.start("key", NDR)["id"] == stale["id"]


def test_stop_retires_other_chats_and_survives_restart(run):
    w, remote = run
    first = w.start("key", NDR)
    second = w.start("key", OTHER)
    w.ownership(second["id"], True)
    assert w.receive(first["id"], "STOP")
    with pytest.raises(Blocked):
        w.human(second["id"], "checking")
    assert w.store.read(second["id"])["status"] == "stopped"
    resumed = Workflow(Store(w.store.path, w.store.secret), w.tms)
    assert not resumed.start("key", dict(SECOND, customer={"phone": "09876543210"}))["messages"]
    assert resumed.start("other", SECOND)["messages"]
    assert len(remote.effects) == 1


def test_existing_transport_optout_is_honoured(run):
    w, remote = run
    first = w.start("key", NDR)
    assert not w.start("key", dict(OTHER, opted_out=True))["messages"]
    assert not w.receive(first["id"], "tomorrow morning")
    assert not remote.effects


def test_unverified_write_blocks_second_attempt_until_dispatch_review(run, monkeypatch):
    w, remote = run
    first = w.start("key", NDR)
    w.receive(first["id"], "tomorrow evening")

    def ambiguous(*args, **kwargs):
        raise TmsError("No receipt", ambiguous=True)

    monkeypatch.setattr(w.tms, "apply", ambiguous)
    with pytest.raises(TmsError):
        w.receive(first["id"], "yes")
    second = w.start("key", SECOND)
    assert not second["messages"] and second["status"] == "needs_ops"
    w.ownership(second["id"], True)
    with pytest.raises(Blocked):
        w.ownership(second["id"], False)
    assert not remote.effects


def test_truncated_receipt_retries_same_request(run, monkeypatch):
    w, remote = run
    requests = []
    send = w.tms.client.send

    def truncated(request):
        requests.append((request.headers["Idempotency-Key"], request.content))
        result = send(request)
        if len(requests) == 1:
            return httpx.Response(201, content=b'{"awb":')
        return result

    monkeypatch.setattr(w.tms.client, "send", truncated)
    cid = w.start("key", NDR)["id"]
    w.receive(cid, "tomorrow morning")
    assert w.receive(cid, "yes")
    assert len(requests) == 2 and requests[0] == requests[1]
    assert len(remote.effects) == 1 and w.store.read(cid)["status"] == "resolved"


def test_stop_failure_is_visible_to_desk_without_reopening_chat(run, monkeypatch):
    w, _ = run
    cid = w.start("key", NDR)["id"]

    def reject(*args, **kwargs):
        raise TmsError("Denied", 403)

    monkeypatch.setattr(w.tms, "apply", reject)
    w.receive(cid, "STOP")
    row = views.summary(w.store.read(cid))
    assert row["status"] == "stopped" and row["sync_issue"]
    assert w.receive(cid, "hello") == []


def test_equal_attempt_with_new_event_id_cannot_reopen_verified_booking(run):
    w, remote = run
    first = w.start("key", NDR)
    w.receive(first["id"], "tomorrow morning")
    w.receive(first["id"], "yes")
    replay = w.start("key", dict(NDR, ndr_id="different"))
    assert replay["status"] == "closed" and not replay["messages"]
    assert len(remote.effects) == 1


def test_legacy_contact_migration_and_tenant_history(run):
    w, _ = run
    first = w.start("key", NDR)
    w.start("another", NDR)
    second = w.start("key", OTHER)
    store = w.store
    # Recreate an older database with a stop hashed from a formatted number.
    legacy = store.digest(first["tenant"], NDR["customer"]["phone"])
    first.update(contact=legacy, status="stopped")
    with store.connect() as db:
        db.execute("DELETE FROM shipments")
        db.execute(
            "UPDATE cases SET contact=?,status='stopped',data=? WHERE id=?",
            (legacy, store.seal(first), first["id"]),
        )
        db.execute("INSERT INTO stops VALUES(?,?)", (first["tenant"], legacy))
    upgraded = Store(store.path, store.secret)
    assert upgraded.suppressed(first["tenant"], second["contact"])
    assert upgraded.read(second["id"])["status"] == "stopped"
    assert [c["id"] for c in upgraded.shipment_cases(first["tenant"], "DL1")] == [first["id"]]


def test_related_history_omits_customer_chat_and_credentials(run):
    w, _ = run
    old = w.start("key", NDR)
    w.receive(old["id"], "private canary")
    w.start("other", NDR)
    w.start("key", OTHER)
    new = w.start("key", SECOND)
    history = w.store.shipment_cases(new["tenant"], "DL1")
    related = views.detail(new, "token", history)["related"]
    assert len(related) == 1 and related[0]["attempt"] == 1
    assert set(related[0]) == {"attempt", "status", "timeline"}
    assert related[0]["timeline"][-1]["label"].startswith("Superseded")
    assert "private canary" not in str(related)
    assert "related" not in views.chat(new)


def test_handback_cannot_authorize_operator_suggestion_or_stale_booking(run):
    w, remote = run
    cid = w.start("key", dict(NDR, reason_code="CUSTOMER_REFUSED"))["id"]
    w.receive(cid, "tomorrow morning")
    w.receive(cid, "I want a human")
    w.ownership(cid, True)
    w.human(cid, "I can help. Would you like this parcel returned?", custom=True)
    w.ownership(cid, False)
    replies = w.receive(cid, "Yes, please.")
    assert "return" in replies[0].lower() and "which day" not in replies[0].lower()
    assert not remote.effects
    w.receive(cid, "Return it to sender.")
    w.receive(cid, "Yes")
    assert len(remote.effects) == 1 and w.store.read(cid)["outcome"] == "rto"
