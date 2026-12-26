"""One owner per contact. Never hold a SQLite transaction across a transport call."""

import secrets
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import dialogue
from .language import detect, say
from .operator_reply import checked_reply
from .policy import DEFAULT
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


def message(case, at, actor, text, client_id=None, channel=""):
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
            channel,
        )


def already_received(case, client_id, actor, *allowed):
    """Read the encrypted message journal under the contact lock, before routing a retry."""
    if not client_id:
        return False
    for item in case["messages"]:
        if item.get("client_id") == client_id:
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


def end_call(case, now, status="ended"):
    call = case.get("call")
    if call and call["status"] in ("ringing", "answered"):
        call["status"] = status
        event(case, now, "Voice call " + status)


def remind(case, now):
    case.update(reminded=True, reminded_at=now)
    message(case, now, "agent", dialogue.reminder(case["state"]["lang"]))
    case["timeline"][-1]["label"] = "One reminder sent"


def retire(cases, now, status, reason):
    for old in cases:
        end_call(old, now)
        old["status"] = status
        old["state"] = {"lang": old["state"]["lang"]}
        event(old, now, reason)
    return cases


class Workflow:
    def __init__(
        self,
        store: Store,
        tms: Tms,
        clock=time.time,
        *,
        gemini=None,
        voice_key=None,
        trial_phone=None,
        policies=None,
    ):
        self.policies = policies or {}
        self.trial_phone = trial_phone
        self.gemini = gemini
        self.starts = threading.Lock()
        self.store, self.tms, self.clock = store, tms, clock
        self.voice_tenant = self.tenant(voice_key) if voice_key else None
        self.locks = [threading.RLock() for _ in range(257)]

    def policy(self, ndr):
        return self.policies.get((ndr.get("brand") or "").strip().casefold(), DEFAULT)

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
            policy = self.policy(ndr)
            preferred = customer.get("preferred_language")
            lang = dialogue.normalize_lang(preferred) if preferred else policy.languages[0]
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
            elif lang not in policy.languages:
                c["status"] = "needs_ops"
                c["state"]["lang"] = policy.languages[0]
                event(c, now, "Brand language needs review")
            else:
                message(c, now, "agent", dialogue.opening(ndr, lang, policy))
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

    def receive(self, cid, text, *, client_id=None, expected_version=None, channel=""):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            now = self.clock()
            if self._blocked(c) or already_received(c, client_id, "customer", text):
                return []
            contact_request = dialogue.contact_intent(text)
            stop = contact_request == "opt_out"
            # A delayed confirmation cannot approve a newer proposal, even from another tab.
            if (
                not contact_request
                and expected_version is not None
                and expected_version != c["version"]
                and (c["state"].get("proposal") or dialogue.acknowledgement(text, c["outcome"]))
            ):
                raise Blocked()
            if not stop and c["status"] in ("closed", "stopped"):
                return []
            if not stop and c["status"] == "resolved":
                # Judge retries have no message ID. A new browser send does, even
                # if it only says thanks. Keep its delivery receipt in the chat.
                previous = next(
                    (m["text"] for m in reversed(c["messages"]) if m["actor"] == "customer"), None
                )
                if not client_id and text == previous:
                    return []
                op = c["ops"][-1] if c["ops"] else {}
                index = op.get("confirmation_index")
                original = c["messages"][index]["text"] if index is not None else previous
                if (
                    client_id
                    and op.get("status") == "verified"
                    and dialogue.repeats_approval(
                        text,
                        original or "",
                        c["outcome"],
                        op["payload"],
                        datetime.fromtimestamp(now, IST),
                    )
                ):
                    lang = detect(dialogue.clean(text).lower(), c["state"]["lang"])
                    c["state"]["lang"] = lang
                    message(c, now, "customer", text, client_id, channel)
                    reply = say(lang, "already_recorded")
                    message(c, now, "agent", reply)
                    self.store.save(c)
                    return [reply]
                if dialogue.acknowledgement(text, c["outcome"], allow_instruction=not client_id):
                    message(c, now, "customer", text, client_id, channel)
                    self.store.save(c)
                    return []
            end_call(c, now)
            c["replied"] = True
            message(c, now, "customer", text, client_id, channel)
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

            policy = self.policy(c["ndr"])
            try:
                state, reply, action, payload = dialogue.turn(
                    {"address": {}, **c["ndr"]},
                    c["state"],
                    text,
                    datetime.fromtimestamp(now, IST),
                    check,
                    assist=assist if self.gemini else None,
                    policy=policy,
                )
            except TmsError:
                state, action, payload = c["state"], "handoff", None
                reply = dialogue.handoff(state["lang"])
                event(c, self.clock(), "PIN check unavailable")
            now = self.clock()
            # Check both the draft and the authorized operation. A restart can
            # change policy while a customer is considering a proposal.
            requested = (state.get("proposal") or {}).get("action") or state.get("flow") or action
            if not stop and (
                state["lang"] not in policy.languages
                or (requested in WRITES and requested not in policy.actions)
            ):
                lang = state["lang"] if state["lang"] in policy.languages else policy.languages[0]
                state = dict(lang=lang, review="Brand policy needs review")
                action, payload, reply = "handoff", None, dialogue.handoff(lang)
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
                    confirmation_index=len(c["messages"]) - 1,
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
                event(
                    c,
                    now,
                    "Review contact consent"
                    if contact_request
                    else state.get("review", "Handed to operations"),
                )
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
            end_call(c, self.clock())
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
            # A short answer to an operator is not consent to a bot proposal.
            if not take and c["status"] == "active" and c["messages"][-1]["actor"] == "ops":
                c["state"]["after_operator"] = True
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

    def human(self, cid, text, *, custom=False, client_id=None, expected_version=None):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            replies = (checked_reply(text),) if custom else HUMAN.get(text, ())
            if already_received(c, client_id, "ops", *replies):
                return
            if expected_version is not None and expected_version != c["version"]:
                raise Blocked()
            if c["status"] != "human" or self._blocked(c) or not replies:
                raise Blocked()
            index = 0 if custom else ("en", "hinglish", "hi", "ta").index(c["state"]["lang"])
            message(c, self.clock(), "ops", replies[index], client_id)
            self.store.save(c)

    def can_call(self, c):
        return (
            c["tenant"] == self.voice_tenant
            and "reattempt" in self.policy(c["ndr"]).actions
            and c["state"]["lang"] in self.policy(c["ndr"]).languages
            and c["status"] == "active"
            and not c["replied"]
            and not c.get("cancel_silence")
            and not c.get("call")
            and not self._blocked(c)
        )

    def _ring(self, c, now):
        c.setdefault("reminded_at", c["updated"])
        c["call"] = dict(status="ringing", lang=c["state"]["lang"], expires=now + 60)
        event(c, now, "Voice call started", "Customer chat")
        self.store.save(c)

    def _outbound(self, c, now):
        phone = self.trial_phone
        if phone is None or phone.awb != c["ndr"]["awb"]:
            self._ring(c, now)
            return
        # A lost response must never cause a second phone call, including after
        # a process restart or if the same shipment gets a new NDR.
        previous = self.store.shipment_cases(c["tenant"], phone.awb)
        if any(old.get("phone_attempted") for old in previous):
            self._ring(c, now)
            return
        c.setdefault("reminded_at", c["updated"])
        c["phone_attempted"] = True
        c["call"] = dict(status="unverified", trial=True)
        event(c, now, "Trial phone call reserved", "Do not redial")
        self.store.save(c)
        result = phone.submit()
        event(c, self.clock(), "Trial phone call " + result)
        if result in ("blocked", "rejected"):
            # No phone call was accepted. The in-app call is still available.
            self._ring(c, self.clock())
            return
        c["call"]["status"] = result
        self.store.save(c)

    def demo_call(self, cid, expected_version):
        # Simulator-only shortcut. The API never routes this to a phone provider.
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            if not self.can_call(c) or (
                expected_version is not None and expected_version != c["version"]
            ):
                raise Blocked()
            now = self.clock()
            if not c["reminded"]:
                remind(c, now)
            self._ring(c, now)

    def voice_action(self, cid, action, language=None):
        with self._lock(self.store.read(cid)["contact"]):
            c = self.store.read(cid)
            now = self.clock()
            call = c.get("call")
            if (
                c["status"] != "active"
                or self._blocked(c)
                or not call
                or call.get("trial")
                or now >= call["expires"]
                or c["tenant"] != self.voice_tenant
            ):
                raise Blocked()
            policy = self.policy(c["ndr"])
            if action not in ("end", "decline") and (
                (language or call["lang"]) not in policy.languages
                or "reattempt" not in policy.actions
            ):
                end_call(c, now)
                c["status"] = "needs_ops"
                event(c, now, "Brand policy needs review")
                self.store.save(c)
                return
            if language in ("en", "hinglish", "hi", "ta"):
                call["lang"] = c["state"]["lang"] = language
            if call["status"] == "ringing" and action == "answer":
                call.update(status="answered", expires=now + 180)
                event(c, now, "Voice call answered")
            elif call["status"] == "ringing" and action == "decline":
                end_call(c, now, "declined")
            elif call["status"] == "answered" and action in ("end", "reschedule", "operator"):
                end_call(c, now)
                if action != "end":
                    lang = call["lang"]
                    c["replied"] = True
                    if action == "operator":
                        c["status"] = "needs_ops"
                        event(c, now, "Voice requested operator")
                        message(c, now, "agent", dialogue.handoff(lang))
                    else:
                        # Voice can request a draft, never approve a booking.
                        c["state"] = dict(lang=lang, wanted="day", flow="reattempt", draft={})
                        event(c, now, "Voice requested another attempt")
                        message(c, now, "agent", say(lang, "day"))
            else:
                raise Blocked()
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
                if c["state"]["lang"] not in self.policy(c["ndr"]).languages:
                    end_call(c, now)
                    c["status"] = "needs_ops"
                    event(c, now, "Brand language needs review")
                    self.store.save(c)
                    continue
                call = c.get("call")
                if call and call["status"] in ("ringing", "answered") and now >= call["expires"]:
                    end_call(c, now, "missed" if call["status"] == "ringing" else "ended")
                    self.store.save(c)
                task = due(c["opened"], now, c["reminded"])
                since = now - c.get("reminded_at", c["updated"])
                if task == "remind":
                    remind(c, now)
                elif task == "handoff" and since >= 3600:
                    c["status"] = "needs_ops"
                    end_call(c, now)
                    event(c, now, "No reply · sent to desk")
                elif c["reminded"] and 1800 <= since < 3600 and self.can_call(c):
                    self._outbound(c, now)
                    continue
                else:
                    continue
                self.store.save(c)
