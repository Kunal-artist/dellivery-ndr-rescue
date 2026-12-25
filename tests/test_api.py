import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.simulator import Simulator
from app.tms import Tms


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("OPS_TOKEN", "operator-only")
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    sim = Simulator(
        [
            dict(
                awb="DL42",
                ndr_id="test",
                brand="Brand",
                customer={"preferred_language": "en"},
                reason_code="COD_NOT_READY",
            )
        ]
    )
    app = create_app(live=Tms("https://sim.test", sim.transport, limit=None, sleep=lambda _: None))
    with TestClient(app) as client:
        yield client, sim


def test_exact_eval_hooks(api):
    client, sim = api
    ids = []
    for key in ("a", "b"):
        data = client.post(
            "/api/eval/conversations", json={"awb": "DL42", "tms_api_key": key}
        ).json()
        assert set(data) == {"conversation_id", "messages"}
        assert set(data["messages"][0]) == {"text"}
        ids.append(data["conversation_id"])
    assert ids[0] != ids[1]
    path = f"/api/eval/conversations/{ids[0]}/messages"
    assert client.post(path, json={"text": "pay online"}).json()["messages"]
    assert not sim.effects
    sim.drop_next = True
    assert client.post(path, json={"text": "yes"}).json()["messages"]
    assert len(sim.effects) == 1 and sim.effects[0]["action"] == "prepaid"
    assert client.post(path, json={"text": "yes"}).json() == {"messages": []}
    assert not client.post("/api/eval/conversations", json={"tms_api_key": "PIICANARY"}).text.count(
        "PIICANARY"
    )


def test_operator_and_chat_separation(api):
    client, _ = api
    headers = {"Authorization": "Bearer operator-only"}
    assert client.get("/api/ops").status_code == 401
    cases = client.get("/api/ops", headers=headers).json()["cases"]
    assert len(cases) >= 7 and "key" not in cases[0]
    cid = cases[0]["id"]
    detail = client.get("/api/ops/" + cid, headers=headers).json()
    assert "token" in detail
    assert client.get("/api/chat").status_code == 401
    chat = {"Authorization": "Bearer " + detail["token"]}
    assert client.get("/api/ops", headers=chat).status_code == 401
    assert "timeline" not in client.get("/api/chat", headers=chat).json()
    assert (
        client.post(
            "/api/eval/conversations/" + cid + "/messages", json={"text": "STOP"}
        ).status_code
        == 404
    )


def test_default_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("ENABLE_EVAL", raising=False)
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    with TestClient(create_app()) as client:
        assert client.post("/api/eval/conversations", json={}).status_code == 404
        assert client.get("/healthz").is_success


def test_issue_only_case_follows_customer_language(api):
    client, _ = api
    ops = {"Authorization": "Bearer operator-only"}
    new = client.post("/api/ops", headers=ops, json={"reason": "COD_NOT_READY"})
    assert new.status_code == 200
    path = "/api/ops/" + new.json()["id"]
    case = client.get(path, headers=ops).json()
    assert case["lang"] == "auto" and "Cash" in case["messages"][0]["text"]
    chat = {"Authorization": "Bearer " + case["token"]}
    for text, lang, phrase in [
        ("UPI link bhej do", "hinglish", "bhej dein"),
        ("हिंदी", "hi", "भुगतान"),
        ("தமிழ்", "ta", "இணைப்பை"),
        ("English", "en", "payment link"),
    ]:
        reply = client.post("/api/chat", headers=chat, json={"text": text}).json()
        assert reply["lang"] == lang and phrase in reply["messages"][-1]["text"]
        detail = client.get(path, headers=ops).json()
        assert detail["lang"] == lang and detail["operations"] == []


def test_auto_detect_during_operator_takeover(api):
    client, _ = api
    ops = {"Authorization": "Bearer operator-only"}
    cid = client.post("/api/ops", headers=ops, json={"reason": "ADDRESS_ISSUE"}).json()["id"]
    path = f"/api/ops/{cid}/"
    client.post(path + "claim", headers=ops, json={"text": "ok"})
    case = client.post(path + "simulate", headers=ops, json={"text": "வணக்கம்"}).json()
    assert case["messages"][-1]["actor"] == "customer" and case["lang"] == "ta"
    case = client.post(path + "reply", headers=ops, json={"text": "landmark"}).json()
    assert "அருகிலுள்ள" in case["messages"][-1]["text"]


def test_retries_and_stale_consent_on_customer_link(api):
    client, _ = api
    ops = {"Authorization": "Bearer operator-only"}
    cid = client.post("/api/ops", headers=ops, json={"reason": "COD_NOT_READY"}).json()["id"]
    path = "/api/ops/" + cid
    detail = client.get(path, headers=ops).json()
    auth = {"Authorization": "Bearer " + detail["token"]}

    def send(text, mid, version):
        return client.post(
            "/api/chat", headers=auth, json=dict(text=text, client_id=mid, expected_version=version)
        )

    proposal = send("pay online", "proposal1", detail["version"]).json()
    assert send("pay online", "proposal1", detail["version"]).json() == proposal
    assert send("return it", "proposal1", proposal["version"]).status_code == 409
    changed = send("return it", "proposal2", proposal["version"]).json()
    assert send("yes", "stale-yes", proposal["version"]).status_code == 409
    assert not client.get(path, headers=ops).json()["operations"]
    result = send("yes", "accepted", changed["version"]).json()
    assert send("yes", "accepted", changed["version"]).json() == result
    assert len(client.get(path, headers=ops).json()["operations"]) == 1
    assert send("STOP", "stop-now", 1).json()["status"] == "stopped"


@pytest.mark.parametrize("lang,word", [("hi", "कूरियर"), ("ta", "டெலிவரி")])
def test_approved_preview_matches_saved_reply_and_retries_once(api, lang, word):
    client, _ = api
    ops = {"Authorization": "Bearer operator-only"}
    cid = client.post(
        "/api/ops", headers=ops, json={"reason": "COD_NOT_READY", "lang": lang}
    ).json()["id"]
    path = "/api/ops/" + cid + "/"
    case = client.post(path + "claim", headers=ops, json={"text": "ok"}).json()
    assert word in case["templates"]["checking"]
    data = dict(text="checking", client_id="operator-1", expected_version=case["version"])
    for _ in range(2):
        result = client.post(path + "reply", headers=ops, json=data).json()
        assert [m["text"] for m in result["messages"] if m["actor"] == "ops"] == [
            case["templates"]["checking"]
        ]
    assert (
        client.post(
            path + "reply", headers=ops, json=dict(data, client_id="another-id")
        ).status_code
        == 409
    )


def test_verified_slot_has_consent_and_receipt(api):
    client, _ = api
    headers = {"Authorization": "Bearer operator-only"}
    cases = client.get("/api/ops", headers=headers).json()["cases"]
    case = next(c for c in cases if c["outcome"] == "reattempt")
    assert case["contact_delay"] is not None
    op = client.get("/api/ops/" + case["id"], headers=headers).json()["operations"][0]
    assert op["confirmed_at"] and op["booking"]["date"] and op["booking"]["slot"]
    assert isinstance(op["receipt"], str) and len(op["receipt"]) == 16


def test_repeat_start_after_resolution_does_not_send_greeting(api):
    client, _ = api
    route = "/api/eval/conversations"
    data = {"awb": "DL42", "tms_api_key": "a"}
    cid = client.post(route, json=data).json()["conversation_id"]
    for text in ["pay online", "yes"]:
        assert client.post(f"{route}/{cid}/messages", json={"text": text}).json()["messages"]
    assert client.post(route, json=data).json() == {"conversation_id": cid, "messages": []}


def test_new_simulated_failure_has_measurable_contact_time(api):
    client, _ = api
    auth = {"Authorization": "Bearer operator-only"}
    cid = client.post("/api/ops", json={"reason": "ADDRESS_ISSUE"}, headers=auth).json()["id"]
    item = client.get("/api/ops/" + cid, headers=auth).json()
    assert item["contact_delay"] is not None and item["contact_delay"] >= 0


def test_operator_custom_reply_requires_takeover_and_is_safe_and_idempotent(api, subtests):
    client, _ = api
    ops = {"Authorization": "Bearer operator-only"}
    cid = client.post("/api/ops", headers=ops, json={"reason": "ADDRESS_ISSUE"}).json()["id"]
    path = f"/api/ops/{cid}/"

    def send(text, **kw):
        return client.post(path + "custom", headers=ops, json=dict(text=text, **kw))

    text = "Is the side entrance next to the garden open?"
    assert send(text).status_code == 409
    case = client.post(path + "claim", headers=ops, json={"text": "ok"}).json()
    for bad in (
        "I guarantee a refund",
        "D i s c o u n t confirmed",
        "पैसे वापस मिलेंगे",
        "உங்களுக்கு தள்ளுபடி கிடைக்கும்",
        "Share your OTP",
        "Pay at example.org",
        "Call 9999999999",
        "Send UPI pin",
        "STOP",
        "Free shipping",
        "Get 10% off",
    ):
        with subtests.test(bad=bad):
            rejected = send(bad)
            assert rejected.status_code == 422 and bad not in rejected.text

    receipt = dict(client_id="custom-send-1", expected_version=case["version"])
    delivered = send(text, **receipt).json()
    replay = send(text, **receipt).json()
    assert replay["messages"] == delivered["messages"]
    assert replay["version"] == delivered["version"]
    assert send("Another entrance?", **receipt).status_code == 409
    assert send(text, expected_version=case["version"]).status_code == 409
    assert delivered["operations"] == []
    assert [m["text"] for m in delivered["messages"] if m["actor"] == "ops"] == [text]
    for safe in ("पास में कौन सा गेट है?", "அருகில் எந்த வாசல் உள்ளது?"):
        assert send(safe).json()["messages"][-1]["text"] == safe
    client.post(path + "simulate", headers=ops, json={"text": "STOP"})
    assert send(text).status_code == 409


def test_eval_distinguishes_invalid_credentials_from_an_outage(api, monkeypatch):
    from app.tms import TmsError

    client, _ = api
    for status in (401, 403, 503):

        def fail_lookup(*args):
            raise TmsError("private-upstream-detail", status)

        monkeypatch.setattr(Tms, "lookup", fail_lookup)
        response = client.post(
            "/api/eval/conversations", json={"awb": "DL42", "tms_api_key": "synthetic-canary"}
        )
        assert response.status_code == status
        assert (
            "private-upstream-detail" not in response.text
            and "synthetic-canary" not in response.text
        )
