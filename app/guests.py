"""Bounded disposable desks. Guest requests never share a live workflow or provider."""

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
import secrets
import sqlite3
import threading
import time
import weakref

from cryptography.fernet import Fernet
from fastapi import HTTPException

from . import demo
from .simulator import Simulator
from .store import Store
from .tms import Tms
from .workflow import Workflow


class MemoryStore(Store):
    """One private SQLite connection per demo, serialized across worker threads."""

    def __init__(self):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        weakref.finalize(self, self.db.close)
        super().__init__(":memory:", Fernet.generate_key())

    @contextmanager
    def connect(self):
        with self.lock, self.db:
            yield self.db


@dataclass
class Desk:
    workflow: Workflow
    simulator: Simulator | None
    key: str
    voice: bool
    sid: str = ""

    @property
    def tenant(self):
        return self.workflow.tenant(self.key)

    def scoped(self, cid):
        case = self.workflow.store.read(cid)
        if case["tenant"] != self.tenant:
            raise HTTPException(404, "Unknown case.")
        return case

    def chat_link(self, cid):
        encrypted = self.workflow.store.box.encrypt(cid.encode()).decode()
        # A public session ID can route a chat, but cannot authorize desk access.
        return f"chat.{self.sid}.{encrypted}" if self.sid else encrypted


@dataclass
class Session:
    desk: Desk
    owner: bytes
    created: float
    touched: float
    reads: deque = field(default_factory=deque)
    writes: deque = field(default_factory=deque)
    changes: int = 0


def limit(window, count, now):
    while window and window[0] <= now - 60:
        window.popleft()
    if len(window) >= count:
        raise HTTPException(
            429, "Demo limit reached. Try again in a minute.", headers={"Retry-After": "60"}
        )
    window.append(now)


class GuestPool:
    IDLE = 30 * 60
    LIFETIME = 2 * 3600
    CAPACITY = 48
    STARTS = 12
    READS = 180
    WRITES = 40
    MAX_CHANGES = 200

    def __init__(self, voice):
        self.clock = time.monotonic
        self.voice = voice
        self.lock = threading.Lock()
        self.starts = deque()
        self.sessions: dict[str, Session] = {}
        self.building = 0

    def _expire(self, now):
        for sid, session in list(self.sessions.items()):
            if now - session.touched >= self.IDLE or now - session.created >= self.LIFETIME:
                del self.sessions[sid]

    def open(self):
        # Reserve capacity before seeding. Never wait for SQLite under the pool lock.
        with self.lock:
            now = self.clock()
            self._expire(now)
            if len(self.sessions) + self.building >= self.CAPACITY:
                raise HTTPException(
                    429, "All demos are in use. Please try later.", headers={"Retry-After": "60"}
                )
            limit(self.starts, self.STARTS, now)
            self.building += 1
        try:
            sid = secrets.token_hex(16)
            owner = secrets.token_urlsafe(32)
            key = "synthetic"
            sim = Simulator([])
            tms = Tms("https://simulator.test", sim.transport, limit=None)
            workflow = Workflow(MemoryStore(), tms, voice_key=key if self.voice else None)
            # Last active request or timer keeps the resources alive through eviction.
            weakref.finalize(workflow, tms.close)
            demo.seed(workflow, sim, key)
            desk = Desk(workflow, sim, key, self.voice, sid)
            with self.lock:
                now = self.clock()
                self.sessions[sid] = Session(desk, owner.encode(), now, now)
            return f"demo.{sid}.{owner}"
        finally:
            with self.lock:
                self.building -= 1

    def acquire(self, sid, owner=None, *, close=False):
        with self.lock:
            self._expire(self.clock())
            session = self.sessions.get(sid)
            if not session or (
                owner is not None and not secrets.compare_digest(session.owner, owner.encode())
            ):
                raise HTTPException(401, "Demo session expired.")
            if close:
                del self.sessions[sid]
            return session.desk

    def charge(self, desk, write):
        with self.lock:
            now = self.clock()
            session = self.sessions.get(desk.sid)
            if not session:
                raise HTTPException(401, "Demo session expired.")
            if write:
                if session.changes >= self.MAX_CHANGES:
                    raise HTTPException(429, "Demo complete. Restart the demo for fresh cases.")
                limit(session.writes, self.WRITES, now)
                session.changes += 1
            else:
                limit(session.reads, self.READS, now)
            session.touched = now

    def tick(self):
        with self.lock:
            self._expire(self.clock())
            desks = [entry.desk for entry in self.sessions.values()]
        for desk in desks:
            desk.workflow.tick()
