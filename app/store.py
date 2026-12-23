"""Encrypted case snapshots. A confirmation and its operation commit together."""

import hashlib
import hmac
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet


class Stale(Exception):
    """A competing owner or worker has already advanced this case."""


class Store:
    def __init__(self, path, secret: bytes):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.box = Fernet(secret)
        self.secret = secret
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS cases(
                    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, ndr_id TEXT NOT NULL,
                    contact TEXT NOT NULL, status TEXT NOT NULL, updated REAL NOT NULL,
                    version INTEGER NOT NULL, data BLOB NOT NULL, UNIQUE(tenant,ndr_id));
                CREATE INDEX IF NOT EXISTS inbox ON cases(tenant,updated DESC);
                CREATE TABLE IF NOT EXISTS stops(
                    tenant TEXT,contact TEXT,PRIMARY KEY(tenant,contact));
                CREATE TABLE IF NOT EXISTS call_deadlines(id TEXT PRIMARY KEY, expires REAL);
                CREATE TABLE IF NOT EXISTS checkpoints(tenant TEXT PRIMARY KEY, data BLOB);
                CREATE INDEX IF NOT EXISTS audience ON cases(tenant,contact);
                CREATE TABLE IF NOT EXISTS shipments(id TEXT PRIMARY KEY, shipment TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS by_shipment ON shipments(shipment);
            """)
            # Backfill existing encrypted cases once, preserving legacy STOP records.
            rows = db.execute(
                "SELECT data FROM cases LEFT JOIN shipments USING(id) WHERE shipment IS NULL"
            ).fetchall()
            for (data,) in rows:
                case = json.loads(self.box.decrypt(data))
                ndr = case.get("ndr")
                if not ndr:
                    continue
                self._index(db, case)
                contact = self.contact(case["tenant"], ndr)
                if contact != case["contact"]:
                    db.execute(
                        """INSERT OR IGNORE INTO stops SELECT tenant,? FROM stops
                           WHERE tenant=? AND contact=?""",
                        (contact, case["tenant"], case["contact"]),
                    )
                    case["contact"] = contact
                    db.execute(
                        "UPDATE cases SET contact=?,data=? WHERE id=?",
                        (contact, self.seal(case), case["id"]),
                    )

            if rows:
                self._migrate_stops(db)

    def _migrate_stops(self, db):
        # Migrate after all aliases have been added, regardless of case insertion order.
        blocked = db.execute(
            """SELECT data FROM cases JOIN stops USING(tenant,contact)
               WHERE status IN ('active','needs_ops','human')"""
        ).fetchall()
        for (data,) in blocked:
            case = json.loads(self.box.decrypt(data))
            now = time.time()
            case.update(
                status="stopped",
                updated=now,
                version=case["version"] + 1,
                state={"lang": case["state"]["lang"]},
            )
            case["timeline"].append(
                dict(at=now, label="Contact suppressed across chats", detail="")
            )
            db.execute(
                """UPDATE cases SET status='stopped',updated=?,version=version+1,data=? WHERE id=?""",
                (now, self.seal(case), case["id"]),
            )

    def contact(self, tenant, ndr):
        phone = (ndr.get("customer") or {}).get("phone")
        if phone:
            local = re.fullmatch(r"(?:\+?91|0)?([6-9]\d{9})", re.sub(r"[\s()-]", "", str(phone)))
            if local:
                phone = local[1]
        return self.digest(tenant, phone or ndr["awb"])

    def _index(self, db, case):
        db.execute(
            "INSERT INTO shipments VALUES(?,?)",
            (case["id"], self.digest(case["tenant"], case["ndr"]["awb"])),
        )

    def shipment_cases(self, tenant, awb):
        with self.connect() as db:
            rows = db.execute(
                """SELECT data FROM shipments JOIN cases USING(id)
                   WHERE shipment=? AND tenant=? ORDER BY updated DESC""",
                (self.digest(tenant, awb), tenant),
            ).fetchall()
        return [json.loads(self.box.decrypt(row[0])) for row in rows]

    def open_contacts(self, tenant, contact):
        with self.connect() as db:
            rows = db.execute(
                """SELECT data FROM cases WHERE tenant=? AND contact=?
                   AND status IN ('active','needs_ops','human')""",
                (tenant, contact),
            ).fetchall()
        return [json.loads(self.box.decrypt(row[0])) for row in rows]

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def digest(self, *values):
        return hmac.new(self.secret, json.dumps(values).encode(), hashlib.sha256).hexdigest()

    def seal(self, value):
        return self.box.encrypt(json.dumps(value, ensure_ascii=False).encode())

    def save(self, case, *, suppress=False, retire=()):
        version = case["version"]
        data = self.seal(dict(case, version=version + 1))
        with self.connect() as db:
            if version == 0:
                result = db.execute(
                    "INSERT INTO cases VALUES(?,?,?,?,?,?,1,?) ON CONFLICT DO NOTHING",
                    (
                        case["id"],
                        case["tenant"],
                        self.digest(case["ndr_id"]),
                        case["contact"],
                        case["status"],
                        case["updated"],
                        data,
                    ),
                )
            else:
                result = db.execute(
                    """UPDATE cases SET status=?, updated=?, data=?, version=version+1
                                        WHERE id=? AND version=?""",
                    (case["status"], case["updated"], data, case["id"], version),
                )
            if not result.rowcount:
                raise Stale()
            if version == 0 and case.get("ndr"):
                self._index(db, case)
            # Retiring stale proposals and admitting the next conversation must be atomic.
            for old in retire:
                changed = db.execute(
                    """UPDATE cases SET status=?, updated=?, data=?, version=version+1
                       WHERE id=? AND version=? AND tenant=?""",
                    (
                        old["status"],
                        old["updated"],
                        self.seal(dict(old, version=old["version"] + 1)),
                        old["id"],
                        old["version"],
                        case["tenant"],
                    ),
                )
                if not changed.rowcount:
                    raise Stale()
                db.execute("DELETE FROM call_deadlines WHERE id=?", (old["id"],))
            if call := case.get("call"):
                # A missed call updates the timeline, but never postpones handoff.
                if (
                    case["status"] == "active"
                    and not case["replied"]
                    and not case.get("cancel_silence")
                ):
                    review = max(case["opened"] + 5400, case["reminded_at"] + 3600)
                    deadline = (
                        min(review, call["expires"])
                        if call["status"] in ("ringing", "answered")
                        else review
                    )
                    db.execute(
                        "INSERT OR REPLACE INTO call_deadlines VALUES(?,?)",
                        (case["id"], deadline),
                    )
                else:
                    db.execute("DELETE FROM call_deadlines WHERE id=?", (case["id"],))
            if suppress:
                db.execute(
                    "INSERT OR IGNORE INTO stops VALUES (?,?)", (case["tenant"], case["contact"])
                )
        case["version"] += 1

    def read(self, cid):
        with self.connect() as db:
            row = db.execute("SELECT data FROM cases WHERE id=?", (cid,)).fetchone()
        if row is None:
            raise KeyError("Unknown conversation")
        return json.loads(self.box.decrypt(row[0]))

    def find(self, tenant, ndr_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT id FROM cases WHERE tenant=? AND ndr_id=?", (tenant, self.digest(ndr_id))
            ).fetchone()
            return row[0] if row else None

    def suppressed(self, tenant, contact):
        with self.connect() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM stops WHERE tenant=? AND contact=?", (tenant, contact)
                ).fetchone()
            )

    def inbox_revision(self, tenant):
        # Cases are append-only and every save/retirement increments version.
        # No decryption or summary generation needed for an unchanged poll.
        with self.connect() as db:
            return db.execute(
                "SELECT count(*), coalesce(sum(version), 0) FROM cases WHERE tenant=?",
                (tenant,),
            ).fetchone()

    def inbox(self, tenant):
        with self.connect() as db:
            rows = db.execute(
                "SELECT data FROM cases WHERE tenant=? ORDER BY updated DESC", (tenant,)
            ).fetchall()
        return [json.loads(self.box.decrypt(row[0])) for row in rows]

    def jobs(self, now):
        with self.connect() as db:
            return db.execute(
                """SELECT id,tenant FROM cases WHERE
                status IN ('pending','uncertain','stopping') OR
                (status='active' AND (updated <= ? OR id IN (SELECT id FROM call_deadlines WHERE expires<=?))) ORDER BY updated""",
                (now - 1800, now),
            ).fetchall()

    def checkpoint(self, tenant, *cursor):
        with self.connect() as db:
            if cursor:
                db.execute(
                    "INSERT OR REPLACE INTO checkpoints VALUES (?,?)",
                    (tenant, self.seal(cursor[0])),
                )
            row = db.execute("SELECT data FROM checkpoints WHERE tenant=?", (tenant,)).fetchone()
            return json.loads(self.box.decrypt(row[0])) if row else None
