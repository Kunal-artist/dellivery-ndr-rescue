"""HTTP boundary for the desk, customer links and competition evaluator."""

import hmac
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread

from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict

from . import demo, policy, views
from .gemini import Gemini
from .guests import Desk, GuestPool
from .operator_reply import UnsafeReply
from .phone import TrialPhone
from .simulator import Simulator
from .store import Store, Stale
from .telegram import Telegram
from .tms import Tms, TmsError, BASE_URL
from .workflow import Workflow, Blocked, HUMAN

DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


class Body(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class SealedBot(Body):
    sealed: str = Field(min_length=80, max_length=1024, pattern=r"^[a-zA-Z0-9_=-]+$")


class Start(Body):
    awb: str = Field(min_length=1, max_length=128)
    tms_api_key: str = Field(min_length=1, max_length=1024)


class Text(Body):
    text: str = Field(min_length=1, max_length=1500)


class ChatText(Text):
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,80}$")
    expected_version: int | None = Field(default=None, ge=1)


class Pin(Body):
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")


class CallAction(Text):
    lang: str | None = Field(default=None, pattern="^(en|hinglish|hi|ta)$")


class New(Body):
    reason: str
    lang: str | None = None


def hosted():
    return bool(
        os.getenv("RAILWAY_ENVIRONMENT")
        or os.getenv("RENDER")
        or os.getenv("RESCUE_HOSTED", "").lower() == "true"
    )


def data_key(home):
    if secret := os.getenv("DATA_KEY"):
        return secret.encode()
    if hosted():
        raise RuntimeError("Configure DATA_KEY before deploying.")
    path = home / "desk.key"
    if not path.exists():
        path.write_bytes(Fernet.generate_key())
    return path.read_bytes()


def create_app(live=None):
    home = Path(os.getenv("RESCUE_HOME", ".local"))
    home.mkdir(parents=True, exist_ok=True)
    secret = data_key(home)
    token = os.getenv("OPS_TOKEN", "")
    key = os.getenv("TMS_API_KEY", "")
    enabled = os.getenv("ENABLE_EVAL", "").lower() == "true"
    if (key or hosted()) and (
        not re.fullmatch(r"[!-~]{16,}", token) or token.encode() == secret or token == key
    ):
        raise RuntimeError("Set OPS_TOKEN to a separate random value for live or hosted use.")
    revision = (
        os.getenv("RENDER_GIT_COMMIT")
        or os.getenv("RAILWAY_GIT_COMMIT_SHA")
        or os.getenv("RESCUE_REVISION", "")
    )
    policies = policy.configured()
    owns_live = live is None
    live = live or Tms(
        os.getenv("TMS_BASE_URL", BASE_URL),
        quota_path=home / "quota.sqlite",
    )
    gemini = Gemini.configured(home / "gemini-quota.sqlite")
    voice = os.getenv("ENABLE_VOICE", "true" if not key else "false").lower() == "true"
    evaluator = Workflow(
        Store(home / "live.sqlite", secret),
        live,
        gemini=gemini,
        policies=policies,
        voice_key=key if voice else None,
        trial_phone=TrialPhone.configured() if key and voice else None,
    )
    simulator = None
    if key:
        desk = evaluator
    else:
        key = "local-demo"
        simulator = Simulator([])
        desk = Workflow(
            Store(home / "demo.sqlite", secret),
            Tms("https://simulator.test", simulator.transport, limit=None),
            gemini=gemini,
            policies=policies,
            voice_key=key if voice else None,
        )
    private = Desk(desk, simulator, key, voice)
    public = os.getenv("PUBLIC_DEMO", str(enabled)).lower() == "true"
    guests = GuestPool(voice) if simulator and token and public else None
    bot_file = home / "telegram.key"
    telegram = Telegram.configured(guests, bot_file, secret)
    stop = Event()
    failures = set()
    inbox_epoch = secrets.token_hex(12)

    def worker(name, fn, interval):
        while not stop.is_set():
            try:
                fn()
                failures.discard(name)
            except Exception:
                # Expose degradation to ops without forwarding exception text or request data.
                failures.add(name)
            stop.wait(interval)

    @asynccontextmanager
    async def lifespan(app):
        jobs = [("timers", desk.tick, 15)]
        if guests:
            jobs.append(("demo", guests.tick, 15))
            jobs.append(("telegram", lambda: telegram.flush() if telegram else None, 4))
        if simulator:
            demo.seed(desk, simulator, key)
            for c in desk.store.inbox(private.tenant):
                simulator.events[c["ndr"]["awb"]] = c["ndr"]
            if enabled:
                jobs.append(("eval", evaluator.tick, 15))
        else:
            jobs.append(("feed", lambda: desk.poll(key), 120))
        threads = [Thread(target=worker, args=job, daemon=True) for job in jobs]
        for thread in threads:
            thread.start()
        try:
            yield
        finally:
            stop.set()
            for thread in threads:
                thread.join(timeout=1)
            # Do not close injected transports, or race a worker finishing a request.
            if not any(thread.is_alive() for thread in threads):
                if simulator:
                    desk.tms.close()
                if owns_live:
                    live.close()
                if gemini:
                    gemini.http.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    app.state.guests = guests
    app.state.telegram = telegram

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        # The standalone settings page can talk directly to Twilio, never our API.
        connections = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            if request.url.path == "/settings"
            else "'self'"
        )
        response.headers.update(
            {
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Content-Security-Policy": f"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; connect-src {connections}",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return JSONResponse({"detail": "Check the request fields."}, 422)

    @app.exception_handler(TmsError)
    async def upstream(_, exc):
        status = 404 if exc.status == 404 and not exc.ambiguous else 503
        return JSONResponse(
            {
                "detail": "Shipment not found."
                if status == 404
                else "TMS could not verify the request. Check the timeline."
            },
            status,
        )

    @app.exception_handler(UnsafeReply)
    async def unsafe_reply(_, exc):
        return JSONResponse(
            {
                "detail": "Keep the reply about delivery. Remove financial terms, promises, links and sensitive details."
            },
            422,
        )

    @app.exception_handler(Blocked)
    @app.exception_handler(Stale)
    async def conflict(_, exc):
        return JSONResponse({"detail": "Case status changed. Refresh before acting."}, 409)

    @app.exception_handler(KeyError)
    async def missing(_, exc):
        return JSONResponse({"detail": "Conversation not found."}, 404)

    @app.get("/healthz")
    def health():
        return {
            "ok": True,
            "workers": "degraded" if failures else "ok",
            "gemini_configured": gemini is not None,
            **(
                {"revision": revision}
                if re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", revision)
                else {}
            ),
        }

    if enabled:

        @app.post("/api/eval/conversations")
        def start(body: Start):
            try:
                ndr = live.lookup(body.tms_api_key, body.awb)
            except TmsError as exc:
                if exc.status in (401, 403):
                    raise HTTPException(
                        exc.status, "Sandbox authentication or access denied."
                    ) from None
                raise
            if ndr.get("status") == "closed" and not evaluator.store.find(
                evaluator.tenant(body.tms_api_key), ndr["ndr_id"]
            ):
                raise HTTPException(409, "NDR is already closed.")
            c = evaluator.start(body.tms_api_key, ndr)
            msgs = (
                []
                if c["status"] != "active"
                or c["replied"]
                or evaluator.store.suppressed(c["tenant"], c["contact"])
                else c["messages"][:1]
            )
            return {"conversation_id": c["id"], "messages": [{"text": m["text"]} for m in msgs]}

        @app.post("/api/eval/conversations/{cid}/messages")
        def receive(cid: str, body: Text):
            replies = evaluator.receive(cid, body.text)
            return {"messages": [{"text": text} for text in replies]}

    @app.post("/api/demo")
    def start_demo(body: Body):
        return {"token": guests.open() if guests else None}

    def guest_access(request, *, close=False):
        raw = request.headers.get("authorization", "")
        prefix, _, rest = raw.partition(".")
        sid, _, owner = rest.partition(".")
        if not guests or prefix != "Bearer demo" or not owner:
            raise HTTPException(401, "Sign in to the desk.")
        return guests.acquire(sid, owner, close=close)

    @app.delete("/api/demo", status_code=204)
    def end_demo(request: Request):
        guest_access(request, close=True)
        return Response(status_code=204)

    def authorize(request: Request):
        raw = request.headers.get("authorization", "")
        if token:
            if hmac.compare_digest(raw.encode(), ("Bearer " + token).encode()):
                return private
            space = guest_access(request)
            guests.charge(space, request.method != "GET")
            return space
        if request.client is None or request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(401, "Local access only.")
        return private

    def public_case(request: Request):
        raw = request.headers.get("authorization", "").removeprefix("Bearer ")
        space = private
        if guests and raw.startswith("chat."):
            sid, _, raw = raw[5:].partition(".")
            space = guests.acquire(sid)
        try:
            cid = space.workflow.store.box.decrypt(raw.encode(), ttl=86400).decode()
        except (InvalidToken, UnicodeError):
            raise HTTPException(401, "This link has expired. Ask the desk for a new link.")
        if space.sid:
            guests.charge(space, request.method != "GET")
        return space, space.scoped(cid)

    if guests and os.getenv("DATA_KEY"):

        @app.post("/api/ops/telegram/configure", status_code=204)
        def configure_telegram(body: SealedBot, space: Desk = Depends(authorize)):
            nonlocal telegram
            if space is not private:
                raise HTTPException(403, "Operator access required.")
            if telegram:
                raise HTTPException(409, "Telegram already configured.")
            try:
                bot = Telegram.open(guests, body.sealed.encode(), secret)
            except (InvalidToken, ValueError, TypeError):
                raise HTTPException(400, "Invalid or expired bot configuration.") from None
            try:
                with open(
                    bot_file, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)
                ) as out:
                    out.write(body.sealed.encode())
            except FileExistsError:
                raise HTTPException(409, "Telegram already configured.") from None
            telegram = bot
            app.state.telegram = bot
            return Response(status_code=204)

    if guests:

        @app.post("/api/chat/telegram")
        def telegram_link(body: Body, context=Depends(public_case)):
            if not telegram:
                raise HTTPException(404, "Telegram disabled.")
            return telegram.invite(*context)

        @app.post("/api/telegram/webhook", status_code=204)
        def telegram_update(request: Request, body: dict):
            if not telegram:
                raise HTTPException(404, "Telegram disabled.")
            supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if not hmac.compare_digest(supplied.encode(), telegram.bot.secret.encode()):
                raise HTTPException(403, "Invalid webhook.")
            telegram.update(body)
            return Response(status_code=204)

    def chat_view(space, c):
        view = dict(**views.chat(c), languages=space.workflow.policy(c["ndr"]).languages)
        if telegram and space.sid:
            view["telegram"] = telegram.status(space, c)
        return view

    @app.get("/api/chat")
    def customer(context=Depends(public_case)):
        return chat_view(*context)

    @app.post("/api/chat")
    def customer_message(body: ChatText, context=Depends(public_case)):
        space, c = context
        space.workflow.receive(
            c["id"], body.text, client_id=body.client_id, expected_version=body.expected_version
        )
        return chat_view(space, space.scoped(c["id"]))

    @app.post("/api/chat/call")
    def voice_action(body: CallAction, context=Depends(public_case)):
        space, c = context
        space.workflow.voice_action(c["id"], body.text, body.lang)
        return chat_view(space, space.scoped(c["id"]))

    @app.get("/api/ops")
    def inbox(request: Request, response: Response, space: Desk = Depends(authorize)):
        warnings = sorted(failures & {"demo"} if space.sid else failures - {"demo"})
        store = space.workflow.store
        count, version = store.inbox_revision(space.tenant)
        tag = (
            f'W/"{inbox_epoch}-{space.sid}-{count}-{version}-{bool(telegram)}-{"-".join(warnings)}"'
        )
        response.headers["ETag"] = tag
        if request.headers.get("If-None-Match") == tag:
            return Response(status_code=304, headers={"ETag": tag})
        return dict(
            cases=[views.summary(c) for c in store.inbox(space.tenant)],
            demo=bool(space.simulator),
            voice=space.voice,
            telegram=bool(space.sid and telegram),
            templates={k: v[0] for k, v in HUMAN.items()},
            warnings=warnings,
        )

    @app.post("/api/ops")
    def new_case(body: New, space: Desk = Depends(authorize)):
        if (
            not space.simulator
            or body.reason not in demo.REASONS
            or body.lang not in [None, "en", "hi", "ta", "hinglish"]
        ):
            raise HTTPException(400, "Unsupported demo case.")
        ndr = demo.shipment(reason=body.reason, lang=body.lang)
        space.simulator.events[ndr["awb"]] = ndr
        return {"id": space.workflow.start(space.key, ndr)["id"]}

    @app.post("/api/ops/serviceability")
    def check_pin(body: Pin, space: Desk = Depends(authorize)):
        return {
            "serviceable": space.workflow.tms.serviceable(space.key, body.pincode),
            "demo": bool(space.simulator),
        }

    @app.get("/api/ops/{cid}")
    def get_case(cid: str, space: Desk = Depends(authorize)):
        c = space.scoped(cid)
        history = space.workflow.store.shipment_cases(space.tenant, c["ndr"]["awb"])
        detail = views.detail(c, space.chat_link(cid), history)
        if telegram and space.sid:
            detail["telegram"] = telegram.status(space, c)
        detail["can_ring"] = bool(space.simulator and space.voice and space.workflow.can_call(c))
        return detail

    @app.post("/api/ops/{cid}/{action}")
    def act(cid: str, action: str, body: ChatText, space: Desk = Depends(authorize)):
        space.scoped(cid)
        desk = space.workflow
        simulator = space.simulator
        if action in ("claim", "release"):
            desk.ownership(
                cid, action == "claim", resolution=body.text, expected_version=body.expected_version
            )
        elif action in ("reply", "custom"):
            desk.human(
                cid,
                body.text,
                custom=action == "custom",
                client_id=body.client_id,
                expected_version=body.expected_version,
            )
        elif action == "voice" and simulator and space.voice:
            desk.demo_call(cid, body.expected_version)
        elif action == "simulate" and simulator:
            desk.receive(
                cid, body.text, client_id=body.client_id, expected_version=body.expected_version
            )
        else:
            raise HTTPException(400, "Action unavailable.")
        return get_case(cid, space)

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"))

    @app.get("/")
    @app.get("/settings")
    @app.get("/operator")
    @app.get("/chat")
    def web():
        if not (DIST / "index.html").exists():
            raise HTTPException(503, "Run npm --prefix web run build first.")
        return FileResponse(DIST / "index.html")

    return app
