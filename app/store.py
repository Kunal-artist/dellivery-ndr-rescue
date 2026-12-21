"""Encrypted case snapshots. A confirmation and its operation commit together."""

import hashlib
import hmac
import json
import sqlite3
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
                CREATE TABLE IF NOT EXISTS checkpoints(tenant TEXT PRIMARY KEY, data BLOB);
            """)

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

    def save(self, case, *, suppress=False):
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
                (status='active' AND updated <= ?) ORDER BY updated""",
                (now - 1800,),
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
