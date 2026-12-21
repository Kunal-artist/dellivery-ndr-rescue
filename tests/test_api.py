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
