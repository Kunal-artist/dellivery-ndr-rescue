"""One owner per contact. Never hold a SQLite transaction across a transport call."""

import secrets
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import dialogue
from .language import detect, say
from .store import Store
from .timers import due
from .tms import Tms, TmsError

IST = ZoneInfo("Asia/Kolkata")
WRITES = {"reattempt", "prepaid", "rto", "address_update"}
LABELS = {
    "reattempt": "Delivery rescheduled",
    "prepaid": "Prepaid requested",
    "rto": "Return confirmed",
    "address_update": "Address updated",
    "opt_out": "Opted out",
}
HUMAN = {
    "checking": (
        "I’m checking your delivery with the courier.",
        "Main courier se delivery check kar raha hoon.",
        "मैं कूरियर से डिलीवरी की जानकारी ले रहा हूँ।",
        "உங்கள் டெலிவரி குறித்து விசாரிக்கிறேன்.",
    ),
    "clarify": (
        "Could you clarify what you’d like to change?",
        "Aap kya badalna chahte hain?",
        "आप क्या बदलना चाहते हैं?",
        "எதை மாற்ற விரும்புகிறீர்கள்?",
    ),
    "slot": (
        "Which day and time work for delivery?",
        "Kis din aur kis time delivery chahiye?",
        "डिलीवरी किस दिन और किस समय चाहिए?",
        "எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "landmark": (
        "Please share a nearby landmark.",
        "Paas ka landmark bataiye.",
        "कृपया पास का कोई लैंडमार्क बताएं।",
        "அருகிலுள்ள அடையாளத்தைச் சொல்லுங்கள்.",
    ),
}


class Blocked(Exception):
    pass


def event(case, at, label, detail=""):
    case["updated"] = at
    case["timeline"].append(dict(at=at, label=label, detail=detail))


def message(case, at, actor, text, client_id=None):
    if text:
        case["messages"].append(dict(at=at, actor=actor, text=text))
        if client_id:
            case["messages"][-1]["client_id"] = client_id
        event(
            case,
            at,
            {"agent": "Agent replied", "ops": "Operator replied", "customer": "Customer replied"}[
                actor
            ],
        )


def already_received(case, client_id, actor, text):
    """Read the encrypted message journal under the contact lock, before routing a retry."""
    if not client_id:
        return False
    for item in case["messages"]:
        if item.get("client_id") == client_id:
            allowed = HUMAN.get(text, ()) if actor == "ops" else (text,)
            if item["actor"] != actor or item["text"] not in allowed:
                raise Blocked()
            return True
    return False


def attempt_rank(ndr):
    try:
        stamp = datetime.fromisoformat(ndr.get("attempted_at") or "")
        at = stamp.timestamp() if stamp.tzinfo else 0
    except (ValueError, TypeError, OverflowError, OSError):
        at = 0
    number = str(ndr.get("attempt_no") or 1)
    return (int(number) if number.isdecimal() and len(number) <= 6 else 1, at)


def retire(cases, now, status, reason):
    for old in cases:
        old["status"] = status
        old["state"] = {"lang": old["state"]["lang"]}
        event(old, now, reason)
    return cases


class Workflow:
    def __init__(self, store: Store, tms: Tms, clock=time.time, *, gemini=None):
        self.gemini = gemini
        self.starts = threading.Lock()
        self.store, self.tms, self.clock = store, tms, clock
        self.locks = [threading.RLock() for _ in range(257)]

    def _lock(self, contact):
        return self.locks[int(contact[:8], 16) % len(self.locks)]

    def tenant(self, key):
        return self.store.digest("tenant", key)

    def start(self, key, ndr):
        tenant = self.tenant(key)
        customer = ndr.get("customer") or {}
        contact = self.store.contact(tenant, ndr)
        opted_out = ndr.get("opted_out") is True or customer.get("opted_out") is True
        with self._lock(contact), self.starts:
            existing = self.store.find(tenant, ndr["ndr_id"])
            if existing:
                case = self.store.read(existing)
                if opted_out and not self._blocked(case):
                    others = self._others(case)
                    if case["status"] in ("active", "needs_ops", "human"):
                        retire([case], self.clock(), "stopped", "Contact suppressed")
                    self.store.save(case, suppress=True, retire=others)
                return case
            lang = dialogue.normalize_lang(customer.get("preferred_language"))
            now = self.clock()
            c = dict(
                id=secrets.token_urlsafe(24),
                version=0,
                key=key,
                tenant=tenant,
                contact=contact,
                ndr=ndr,
                ndr_id=ndr["ndr_id"],
                state={"lang": lang},
                status="active",
                opened=now,
                updated=now,
                reminded=False,
                replied=False,
                messages=[],
                timeline=[],
                ops=[],
                outcome=None,
                resolved=None,
            )
            event(c, now, "Failed delivery received", ndr["reason_code"].replace("_", " ").title())
            history = self.store.shipment_cases(tenant, ndr["awb"])
            rank = attempt_rank(ndr)
            stale = any(attempt_rank(old["ndr"]) >= rank for old in history)
            retiring = {}
            if not stale:
                previous = [
                    old for old in history if old["status"] in ("active", "needs_ops", "human")
                ]
                for old in retire(previous, now, "closed", "Superseded by a newer attempt"):
                    retiring[old["id"]] = old
            if opted_out or self._blocked(c):
                c["status"] = "stopped"
                event(c, now, "Contact suppressed")
                for old in self._others(c):
                    retiring[old["id"]] = old
            elif stale:
                c["status"] = "closed"
                event(c, now, "Older or duplicate attempt ignored")
            elif any(
                op["status"] in ("pending", "uncertain") for old in history for op in old["ops"]
            ):
                c["status"] = "needs_ops"
                c["dispatch_review"] = True
                event(c, now, "Prior TMS write needs verification")
            else:
                message(c, now, "agent", dialogue.opening(ndr, lang))
                c["timeline"][-1]["label"] = "Conversation started"
            self.store.save(c, suppress=opted_out, retire=retiring.values())
            return c

    def _others(self, c):
        others = [
            case
            for case in self.store.open_contacts(c["tenant"], c["contact"])
            if case["id"] != c["id"]
        ]
        return retire(others, self.clock(), "stopped", "Contact suppressed across chats")

    def poll(self, key):
        tenant = self.tenant(key)
        for rows, cursor in self.tms.pages(key, self.store.checkpoint(tenant)):
            for ndr in rows:
                if (
                    ndr.get("opted_out")
                    or (ndr.get("customer") or {}).get("opted_out")
                    or not self.store.find(tenant, ndr["ndr_id"])
                ):
                    self.start(key, ndr)
            # Crash before checkpoint is safe because start() deduplicates each row.
            self.store.checkpoint(tenant, cursor)

    def _blocked(self, c):
        return self.store.suppressed(c["tenant"], c["contact"])

    def receive(self, cid, text, *, client_id=None, expected_version=None):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            now = self.clock()
            if self._blocked(c) or already_received(c, client_id, "customer", text):
                return []
            stop = dialogue.is_stop(text)
            # A delayed confirmation cannot approve a newer proposal, even from another tab.
            if (
                not stop
                and expected_version is not None
                and expected_version != c["version"]
                and (c["state"].get("proposal") or dialogue.acknowledgement(text, c["outcome"]))
            ):
                raise Blocked()
            if not stop and c["status"] in ("closed", "stopped"):
                return []
            if (
                not stop
                and c["status"] == "resolved"
                and dialogue.acknowledgement(text, c["outcome"])
            ):
                return []
            c["replied"] = True
            message(c, now, "customer", text, client_id)
            if not stop and c["status"] != "active":
                if c["status"] in ("human", "needs_ops", "resolved"):
                    c["state"]["lang"] = detect(dialogue.clean(text).lower(), c["state"]["lang"])
                if c["status"] == "resolved":
                    # The sandbox has no reversal endpoint. Keep the original operation
                    # intact and give corrections to dispatch, including after handback.
                    c["status"] = "needs_ops"
                    event(c, now, "Follow-up after confirmed change", c["outcome"])
                    reply = say(c["state"]["lang"], "review")
                    message(c, now, "agent", reply)
                    self.store.save(c)
                    return [reply]
                self.store.save(c)
                return []

            def check(pin):
                ok = self.tms.serviceable(c["key"], pin)
                event(c, self.clock(), "PIN verified" if ok else "PIN not served")
                return ok

            def assist(raw):
                hint, status = self.gemini.interpret(c["ndr"], c["state"], raw)
                if status != "private":
                    event(c, self.clock(), "Gemini interpretation", hint.intent if hint else status)
                return hint

            try:
                state, reply, action, payload = dialogue.turn(
                    c["ndr"],
                    c["state"],
                    text,
                    datetime.fromtimestamp(now, IST),
                    check,
                    assist=assist if self.gemini else None,
                )
            except TmsError:
                state, action, payload = c["state"], "handoff", None
                reply = dialogue.handoff(state["lang"])
                event(c, self.clock(), "PIN check unavailable")
            now = self.clock()
            c["state"] = state
            if stop and action != "opt_out":
                raise Blocked()
            if action in WRITES or action == "opt_out":
                if action == "address_update":
                    payload = dict(payload, city=(c["ndr"].get("address") or {}).get("city"))
                op = dict(
                    id=secrets.token_hex(16),
                    action=action,
                    payload=payload or {},
                    confirmed_at=now,
                    attempts=0,
                    status="pending",
                    retry_at=0,
                )
                c["ops"].append(op)
                c["status"] = "stopping" if stop else "pending"
                event(c, now, "Opt-out requested" if stop else "Customer confirmed", action)
                if stop:
                    message(c, now, "agent", reply)
                # Critical commit: request identity, body and contact suppression are durable
                # before the very first byte goes to the transport.
                self.store.save(c, suppress=stop, retire=self._others(c) if stop else ())
                result = self._dispatch(c, op)
                return [reply] if stop and reply else result
            if action == "close_politely":
                c["status"] = "closed"
                event(c, now, "Chat closed")
            elif action == "handoff":
                c["status"] = "needs_ops"
                event(c, now, "Handed to operations")
            elif state.get("proposal"):
                event(c, now, "Confirmation requested", state["proposal"]["action"])
            message(c, self.clock(), "agent", reply)
            self.store.save(c)
            return [reply] if reply else []

    def _dispatch(self, c, op):
        # A process that died after dispatch cannot know whether that request landed.
        previous_unknown = op["status"] == "uncertain" or op["attempts"] > 0

        def attempting(_):
            op["attempts"] += 1
            event(c, self.clock(), "TMS write", f"Attempt {op['attempts']} · {op['action']}")
            self.store.save(c)

        action = op["action"]
        stopping = action == "opt_out"
        try:
            receipt = self.tms.apply(
                c["key"], c["ndr"]["awb"], action, op["payload"], op["id"], on_attempt=attempting
            )
        except TmsError as exc:
            op["cycles"] = op.get("cycles", 0) + 1
            retry = exc.retryable and op["attempts"] < 12 and op["cycles"] < 3
            op.update(
                status="uncertain" if previous_unknown or exc.ambiguous or retry else "rejected",
                retry_at=self.clock() + 60 if retry else None,
            )
            event(
                c,
                self.clock(),
                "TMS verification needed" if op["status"] == "uncertain" else "TMS rejected change",
                str(exc.status),
            )
            c["status"] = (
                ("stopping" if retry else "stopped")
                if stopping
                else ("uncertain" if op["status"] == "uncertain" else "needs_ops")
            )
            self.store.save(c)
            if not stopping:
                raise
            return []
        now = self.clock()
        op.update(status="verified", receipt=receipt, retry_at=None)
        event(c, now, LABELS[action], "TMS · " + receipt["receipt_id"][:8])
        replies = []
        if stopping:
            c["status"] = "stopped"
        else:
            c.update(status="resolved", outcome=action, resolved=now)
            if not self._blocked(c):
                reply = dialogue.receipt(c["state"]["lang"], action)
                message(c, now, "agent", reply)
                replies.append(reply)
        self.store.save(c)
        return replies

    def ownership(self, cid, take, *, resolution=None, expected_version=None):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            allowed = ("active", "needs_ops") if take else ("human",)
            if self._blocked(c) or c["status"] not in allowed:
                raise Blocked()
            if expected_version is not None and c["version"] != expected_version:
                raise Blocked()
            if not take and c.get("dispatch_review"):
                if resolution != "Dispatch confirmed correction":
                    raise Blocked()
                c["status"] = "closed"
                event(c, self.clock(), "Dispatch review completed", resolution)
                self.store.save(c)
                return
            if not take and c["resolved"] is not None:
                if resolution not in (
                    "Dispatch confirmed correction",
                    "Customer kept original instruction",
                ):
                    raise Blocked()
                event(c, self.clock(), "Follow-up resolution", resolution)
            c["status"] = (
                "human" if take else ("resolved" if c["resolved"] is not None else "active")
            )
            c["state"] = {"lang": c["state"]["lang"]}
            c["cancel_silence"] = True
            event(
                c,
                self.clock(),
                "Operator took over"
                if take
                else (
                    "Operator closed follow-up"
                    if c["status"] == "resolved"
                    else "Returned to agent"
                ),
            )
            self.store.save(c)

    def human(self, cid, template, *, client_id=None, expected_version=None):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            if already_received(c, client_id, "ops", template):
                return
            if expected_version is not None and expected_version != c["version"]:
                raise Blocked()
            if c["status"] != "human" or self._blocked(c) or template not in HUMAN:
                raise Blocked()
            index = ("en", "hinglish", "hi", "ta").index(c["state"]["lang"])
            message(c, self.clock(), "ops", HUMAN[template][index], client_id)
            self.store.save(c)

    def tick(self):
        now = self.clock()
        for cid, _ in self.store.jobs(now):
            with self._lock(self.store.read(cid)["contact"]):
                c = self.store.read(cid)
                if c["status"] in ("uncertain", "pending", "stopping"):
                    op = c["ops"][-1]
                    if op["retry_at"] is not None and op["retry_at"] <= now:
                        try:
                            self._dispatch(c, op)
                        except TmsError:
                            pass  # _dispatch already saved the next retry or terminal failure
                    continue
                if (
                    c["status"] != "active"
                    or c["replied"]
                    or c.get("cancel_silence")
                    or self._blocked(c)
                ):
                    continue
                task = due(c["opened"], now, c["reminded"])
                if task == "remind":
                    c["reminded"] = True
                    message(c, now, "agent", dialogue.reminder(c["state"]["lang"]))
                    c["timeline"][-1]["label"] = "One reminder sent"
                elif task == "handoff" and now >= c["updated"] + 3600:
                    c["status"] = "needs_ops"
                    event(c, now, "No reply · sent to desk")
                else:
                    continue
                self.store.save(c)
