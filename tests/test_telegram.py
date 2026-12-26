"""Real HTTP boundaries, simulated Telegram delivery and private synthetic shipments."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet

from app.main import create_app
from app.telegram import Bot
from app.workflow import IST


@pytest.fixture
def linked(tmp_path, monkeypatch):
    for name, value in {
        "RESCUE_HOME": str(tmp_path),
        "OPS_TOKEN": "private-operator-for-test",
        "PUBLIC_DEMO": "true",
        "TMS_API_KEY": "",
        "GEMINI_API_KEY": "",
        "TELEGRAM_BOT_TOKEN": "12345:" + "X" * 35,
        "TELEGRAM_BOT_USERNAME": "NdrExampleBot",
    }.items():
        monkeypatch.setenv(name, value)
    sent = []
    monkeypatch.setattr(Bot, "send", lambda self, chat, text: sent.append((chat, text)) or True)
    with TestClient(create_app()) as client:
        bridge = client.app.state.telegram
        owner = {"Authorization": "Bearer " + client.post("/api/demo", json={}).json()["token"]}
        cid = client.post("/api/ops", headers=owner, json={"reason": "CUSTOMER_REFUSED"}).json()[
            "id"
        ]
        case = "/api/ops/" + cid

        def read():
            return client.get(case, headers=owner).json()

        chat = {"Authorization": "Bearer " + read()["token"]}

        def issue():
            response = client.post("/api/chat/telegram", headers=chat, json={})
            assert response.status_code == 200
            link = response.json()["url"]
            assert link.startswith("https://t.me/NdrExampleBot?start=")
            assert len(link.split("=")[1]) <= 64
            return "/start " + link.split("=")[1]

        def update(uid, text, identity=21, kind="private", secret=None):
            return client.post(
                "/api/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": secret or bridge.bot.secret},
                json={
                    "update_id": uid,
                    "message": {
                        "message_id": uid,
                        "from": {"id": identity},
                        "chat": {"id": identity, "type": kind},
                        "text": text,
                    },
                },
            )

        yield SimpleNamespace(
            client=client,
            owner=owner,
            case=case,
            chat=chat,
            bridge=bridge,
            update=update,
            read=read,
            issue=issue,
            sent=sent,
        )


def test_telegram_consent_session_and_exactly_once(linked):
    t = linked
    code = t.issue()
    assert t.update(1, code, secret="invalid").status_code == 403
    assert t.update(1, code, kind="group").status_code == 204
    t.update(2, "return it")
    assert not t.sent
    t.update(3, code)
    t.update(4, code, identity=32)
    t.update(5, "return it", identity=32)
    assert len(t.sent) == 1 and t.sent[0][0] == 21
    assert t.client.get("/api/chat", headers=t.chat).json()["telegram"] == "connected"
    assert t.client.get("/api/ops", headers=t.owner).json()["telegram"] is True
    assert t.read()["telegram"] == "connected"
    t.update(6, "वापस भेज दीजिए")
    assert any(
        e["label"] == "Customer replied" and e["detail"] == "Telegram" for e in t.read()["timeline"]
    )
    assert not t.read()["operations"]
    t.update(7, "हाँ, वापस भेज दें।")
    before = t.read()
    t.update(7, "हाँ, वापस भेज दें।")
    assert before["status"] == "resolved" and len(before["operations"]) == 1
    assert len(t.sent) == 3 and "वापसी" in t.sent[-1][1]
    t.update(8, "/stop")
    assert t.read()["status"] == "stopped"
    count = len(t.sent)
    t.update(9, "hello")
    t.bridge.flush()
    assert len(t.sent) == count


def test_telegram_takeover_stop_expiry_and_reset(linked):
    t = linked
    first = t.issue()
    now = [100.0]
    t.bridge.clock = lambda: now[0]
    second = t.issue()
    t.update(1, first)
    now[0] += 301
    t.update(2, second)
    assert not t.sent
    t.update(3, t.issue())

    def act(kind, text):
        result = t.client.post(t.case + "/" + kind, headers=t.owner, json={"text": text})
        assert result.status_code == 200

    act("claim", "ok")
    act("custom", "Which entrance should the courier use?")
    t.bridge.flush()
    assert "entrance" in t.sent[-1][1]
    t.update(4, "Front entrance")
    assert t.read()["messages"][-1]["text"] == "Front entrance"
    count = len(t.sent)
    act("simulate", "STOP")
    t.bridge.flush()
    t.update(5, "hello")
    assert len(t.sent) == count
    assert t.client.delete("/api/demo", headers=t.owner).status_code == 204
    t.update(6, "hello")
    assert len(t.sent) == count


def test_cross_channel_consent_requires_latest_proposal(linked):
    t = linked
    t.update(1, t.issue())
    t.update(2, "return it")
    day = datetime.now(IST).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    t.client.post("/api/chat", headers=t.chat, json={"text": f"actually deliver {day} evening"})
    assert t.read()["proposal"]["payload"]["slot"] == "evening"
    t.update(3, "yes")
    assert not t.read()["operations"]
    assert "evening" in t.sent[-1][1].lower()
    t.client.delete("/api/demo", headers=t.owner)
    t.update(4, "yes")
    assert len(t.sent) == 3


def test_delayed_stop(linked):
    t = linked
    t.update(10, t.issue())
    t.update(12, "return it")
    t.update(11, "STOP")
    assert t.read()["status"] == "stopped"
    t.update(13, "yes")
    assert [op["action"] for op in t.read()["operations"]] == ["opt_out"]


def test_provider_failure_does_not_repeat_or_break_web_chat(linked, monkeypatch):
    t = linked
    t.update(1, t.issue())
    monkeypatch.setattr(Bot, "send", lambda bot, chat, text: False)
    t.update(2, "return it")
    t.update(3, "yes")
    assert not t.read()["operations"]
    assert t.client.post("/api/chat", headers=t.chat, json={"text": "yes"}).status_code == 200
    assert len(t.read()["operations"]) == 1


def test_registration_checks_host_and_never_replaces_another_bot_webhook(linked, monkeypatch):
    from scripts import telegram_setup

    t = linked
    calls = []
    address = ["https://other.invalid/webhook"]

    def exchange(method, data):
        calls.append(method)
        if method == "getMe":
            return {"is_bot": True, "username": "NdrExampleBot"}
        if method == "getWebhookInfo":
            return {"url": address[0]}
        assert data["max_connections"] == 1 and data["secret_token"] == t.bridge.bot.secret
        address[0] = data["url"]
        return True

    class Remote:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, **kwargs):
            assert url == "https://testserver/api/telegram/webhook"
            return t.client.post("/api/telegram/webhook", **kwargs)

    monkeypatch.setattr(t.bridge.bot, "request", exchange)
    monkeypatch.setattr(telegram_setup.httpx, "Client", lambda **kwargs: Remote())
    setup = telegram_setup.setup
    args = (t.bridge.bot, "NdrExampleBot", "https://testserver")
    setup(*args, False)
    assert calls == ["getMe"]
    with pytest.raises(SystemExit, match="dedicated"):
        setup(*args, True)
    assert "setWebhook" not in calls
    address[0] = ""
    setup(*args, True)
    assert calls.count("setWebhook") == 1 and not t.sent


def test_provision_needs_both_secrets_and_survives_restart(tmp_path, monkeypatch):
    key = Fernet.generate_key()
    for k, v in {
        "RESCUE_HOME": str(tmp_path),
        "DATA_KEY": key.decode(),
        "OPS_TOKEN": "test-operator-only",
        "PUBLIC_DEMO": "true",
        "TMS_API_KEY": "",
        "GEMINI_API_KEY": "",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_BOT_USERNAME": "",
    }.items():
        monkeypatch.setenv(k, v)
    token = "99999:" + "Z" * 35
    bot = Bot(token)
    packet = {"sealed": bot.seal(key, "ExampleBot")}
    path = "/api/ops/telegram/configure"
    auth = {"Authorization": "Bearer test-operator-only"}
    with TestClient(create_app()) as client:
        guest = client.post("/api/demo", json={}).json()["token"]
        assert client.post(path, json=packet).status_code == 401
        assert (
            client.post(path, json=packet, headers={"Authorization": "Bearer " + guest}).status_code
            == 403
        )
        assert (
            client.post(
                path, json={"sealed": bot.seal(Fernet.generate_key(), "ExampleBot")}, headers=auth
            ).status_code
            == 400
        )
        assert client.post(path, json=packet, headers=auth).status_code == 204
        assert token not in (tmp_path / "telegram.key").read_text()
        assert client.post(path, json=packet, headers=auth).status_code == 409
    with TestClient(create_app()) as client:
        assert client.app.state.telegram.bot.secret == bot.secret
        assert (
            client.post(
                "/api/telegram/webhook",
                json={},
                headers={"X-Telegram-Bot-Api-Secret-Token": bot.secret},
            ).status_code
            == 204
        )


def test_telegram_switches_only_with_a_newer_private_invite(linked):
    t = linked
    t.update(5, t.issue())
    other = t.client.post("/api/ops", headers=t.owner, json={"reason": "COD_NOT_READY"}).json()[
        "id"
    ]
    path = "/api/ops/" + other
    token = t.client.get(path, headers=t.owner).json()["token"]

    def invite():
        url = t.client.post(
            "/api/chat/telegram", headers={"Authorization": "Bearer " + token}, json={}
        ).json()["url"]
        return "/start " + url.split("=")[1]

    t.update(4, invite())
    assert t.read()["telegram"] == "connected"
    t.update(6, invite())
    assert t.read()["telegram"] != "connected"
    t.update(7, "pay online")
    assert not t.read()["replied"]
    assert t.client.get(path, headers=t.owner).json()["proposal"]["action"] == "prepaid"
