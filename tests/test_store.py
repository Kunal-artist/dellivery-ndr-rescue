import pytest
from cryptography.fernet import Fernet
from app.store import Store, Stale
from app.timers import due


def test_secret_storage_and_restart(tmp_path):
    path = tmp_path / "desk.sqlite"
    secret = Fernet.generate_key()
    db = Store(path, secret)
    case = dict(
        id="case",
        tenant="abc",
        ndr_id="001",
        contact="c",
        status="active",
        opened=1,
        updated=1,
        version=0,
        key="secret-canary",
        ops=[],
        reminded=False,
    )
    db.save(case)
    with pytest.raises(Stale):
        db.save(dict(case, version=0))
    assert db.find("abc", "001") == "case"
    assert db.find("xyz", "001") is None
    other = Store(path, secret)
    assert other.read("case")["key"] == case["key"]
    other.save(case, suppress=True)
    assert db.suppressed("abc", "c") and not db.suppressed("xyz", "c")
    assert all(b"secret-canary" not in p.read_bytes() for p in tmp_path.glob("desk.sqlite*"))


def test_reminder_cutoffs():
    assert due(1, 1800, False) is None
    assert due(1, 1801, False) == "remind"
    assert due(1, 1802, True) is None
    assert due(1, 5401, True) == "handoff"
