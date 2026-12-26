"""Opt-in Telegram transport for fresh, isolated simulator chats only."""

from dataclasses import dataclass, field
from http.client import HTTPSConnection, HTTPException as ProtocolError
import hmac
import json
import os
import re
import secrets
import threading
import time

from cryptography.fernet import Fernet
from fastapi import HTTPException

from .dialogue import is_stop
from .workflow import Blocked


class Bot:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]{5,16}:[\w-]{26,64}", token, re.ASCII):
            raise ValueError("Invalid Telegram bot token format.")
        self._token = token
        self.secret = hmac.digest(token.encode(), b"ndr-telegram-webhook-v1", "sha256").hex()

    def seal(self, key, name):
        data = json.dumps(["telegram-v1", name, self._token]).encode()
        return Fernet(key).encrypt(data).decode()

    def request(self, method, data):
        # Telegram puts the bot token in the URL. Keep it out of HTTP client logs.
        conn = HTTPSConnection("api.telegram.org", timeout=10)
        try:
            conn.request(
                "POST",
                f"/bot{self._token}/{method}",
                json.dumps(data).encode(),
                {"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            if response.status == 200:
                result = json.loads(response.read(65536))
                if isinstance(result, dict) and result.get("ok") is True:
                    return result.get("result")
        except (ValueError, OSError, ProtocolError):
            pass
        finally:
            conn.close()
        return None

    def send(self, chat, text):
        return bool(
            self.request(
                "sendMessage",
                {
                    "chat_id": chat,
                    "text": text,
                    "protect_content": True,
                    "link_preview_options": {"is_disabled": True},
                },
            )
        )


@dataclass
class Connection:
    case: tuple[str, str]
    last_update: int
    started: int
    cursor: int = 0
    version: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


class Telegram:
    """Keep one active binding per private chat. No provider identity enters the case."""

    @classmethod
    def configured(cls, guests, path, key):
        name = os.getenv("TELEGRAM_BOT_USERNAME", "").lstrip("@")
        token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        if not guests:
            return None
        if name and token:
            return cls(guests, Bot(token), name)
        if path.is_file():
            return cls.open(guests, path.read_bytes(), key, ttl=None)
        return None

    @classmethod
    def open(cls, guests, sealed, key, ttl=120):
        purpose, name, token = json.loads(Fernet(key).decrypt(sealed, ttl=ttl))
        if purpose != "telegram-v1":
            raise ValueError("Invalid credential purpose")
        return cls(guests, Bot(token), name)

    def __init__(self, guests, bot, name):
        if not re.fullmatch(r"[A-Za-z0-9_]{2,29}bot", name, re.I):
            raise ValueError("Check TELEGRAM_BOT_USERNAME.")
        self.guests, self.bot, self.name = guests, bot, name
        self.clock = time.monotonic
        self.lock = threading.Lock()
        self.invites = {}
        self.chats = {}

    def status(self, space, c):
        if not space.sid or c["status"] in ("closed", "stopping", "stopped"):
            return None
        with self.lock:
            if any(b.case == (space.sid, c["id"]) for b in self.chats.values()):
                return "connected"
        if c["status"] == "active" and not c["replied"] and len(c["messages"]) == 1:
            return "available"
        return None

    def invite(self, space, c):
        if self.status(space, c) != "available":
            raise HTTPException(409, "Choose a fresh demo conversation.")
        code = secrets.token_urlsafe(24)
        case = (space.sid, c["id"])
        with self.lock:
            self.invites = {
                k: v for k, v in self.invites.items() if v[0] != case and v[1] > self.clock()
            }
            self.invites[code] = (case, self.clock() + 300)
        return {"url": f"https://t.me/{self.name}?start={code}"}

    def _remove(self, chat, binding):
        with self.lock:
            if self.chats.get(chat) is binding:
                del self.chats[chat]

    def _connect(self, chat, code, uid):
        with self.lock:
            invitation = self.invites.pop(code, None)
        if not invitation or invitation[1] <= self.clock():
            return None
        case = invitation[0]
        space = self.guests.acquire(case[0])
        if self.status(space, space.scoped(case[1])) != "available":
            return None
        with self.lock:
            # A fresh, explicit Start switches cases. Delayed updates from the old
            # binding must never authorize a change on the new shipment.
            current = self.chats.get(chat)
            if (current and uid <= current.last_update) or any(
                b.case == case for b in self.chats.values()
            ):
                return None
            binding = Connection(case, uid, uid)
            self.chats[chat] = binding
            return binding

    def _deliver(self, chat, binding, space, *, own_stop=False):
        with self.lock:
            if self.chats.get(chat) is not binding:
                return
        case = space.scoped(binding.case[1])
        stopped = case["status"] in ("stopping", "stopped")
        if not binding.cursor and (
            case["replied"] or case["status"] != "active" or len(case["messages"]) != 1
        ):
            self._remove(chat, binding)
            return
        if stopped and not own_stop:
            self._remove(chat, binding)
            return
        messages = case["messages"][binding.cursor :]
        texts = [m["text"] for m in messages if m["actor"] in ("agent", "ops")]
        if own_stop:
            texts = texts[-1:]
        if texts:
            # Never forward customer transcripts, historical chat or provider identifiers.
            text = "\n\n".join(texts)
            if not binding.cursor:
                text = "Dellivery demo · Use fictional details only. /stop to opt out.\n\n" + text
            if len(text) > 4096 or not self.bot.send(chat, text):
                # An ambiguous send must not result in repeated follow-ups.
                self._remove(chat, binding)
                return
        binding.cursor = len(case["messages"])
        binding.version = case["version"]
        if stopped or case["status"] == "closed":
            self._remove(chat, binding)

    def update(self, payload):
        uid = payload.get("update_id")
        msg = payload.get("message")
        if type(uid) is not int or uid < 0 or not isinstance(msg, dict):
            return
        room, sender, text = msg.get("chat"), msg.get("from"), msg.get("text")
        if not (
            isinstance(room, dict)
            and isinstance(sender, dict)
            and room.get("type") == "private"
            and type(room.get("id")) is int
            and room["id"] > 0
            and room["id"] == sender.get("id")
            and not sender.get("is_bot")
            and isinstance(text, str)
            and 0 < len(text.strip()) <= 1500
        ):
            return
        chat = room["id"]
        text = text.strip()
        try:
            if text.startswith("/start "):
                binding = self._connect(chat, text[7:], uid)
                if binding:
                    with binding.lock:
                        self._deliver(chat, binding, self.guests.acquire(binding.case[0]))
                return
            with self.lock:
                binding = self.chats.get(chat)
            if not binding:
                return
            with binding.lock:
                with self.lock:
                    if self.chats.get(chat) is not binding:
                        return
                if text.lower() == "/stop":
                    text = "STOP"
                stop = is_stop(text)
                if uid <= binding.started or (uid <= binding.last_update and not stop):
                    return
                space = self.guests.acquire(binding.case[0])
                if text == "/unlink":
                    self._remove(chat, binding)
                    return
                if not stop:
                    self.guests.charge(space, True)
                binding.last_update = uid
                try:
                    space.workflow.receive(
                        binding.case[1],
                        text,
                        client_id=f"telegram_{uid}",
                        expected_version=binding.version,
                        channel="Telegram",
                    )
                except Blocked:
                    # A newer web proposal must reach Telegram before it can be confirmed.
                    pass
                self._deliver(chat, binding, space, own_stop=stop)
        except HTTPException as error:
            if error.status_code == 429:
                raise

    def flush(self):
        with self.lock:
            current = list(self.chats.items())
            self.invites = {k: v for k, v in self.invites.items() if v[1] > self.clock()}
        for chat, binding in current:
            with binding.lock:
                try:
                    space = self.guests.acquire(binding.case[0])
                    self._deliver(chat, binding, space)
                except HTTPException:
                    self._remove(chat, binding)
