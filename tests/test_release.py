"""Host the judge configuration against a private simulator and restart it."""

import os

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.main import DIST, create_app
from scripts.smoke import probe, exercise
from app.simulator import Simulator
from app.tms import Tms


@pytest.fixture(params=["RENDER", "RAILWAY_ENVIRONMENT", "RESCUE_HOSTED"])
def hosted(tmp_path, monkeypatch, request):
    monkeypatch.setenv(request.param, "true")
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("ENABLE_EVAL", "true")
    for key in ("DATA_KEY", "OPS_TOKEN", "GEMINI_API_KEY", "TMS_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_host_must_set_encryption_and_operator_credentials(hosted):
    with pytest.raises(RuntimeError, match="DATA_KEY"):
        create_app()
    hosted.setenv("DATA_KEY", Fernet.generate_key().decode())
    with pytest.raises(RuntimeError, match="OPS_TOKEN"):
        create_app()
    hosted.setenv("OPS_TOKEN", " " * 24)
    with pytest.raises(RuntimeError, match="OPS_TOKEN"):
        create_app()
    hosted.setenv("OPS_TOKEN", os.environ["DATA_KEY"])
    with pytest.raises(RuntimeError, match="OPS_TOKEN"):
        create_app()


def test_judge_restarts_are_isolated_and_do_not_repeat_payment(hosted):
    hosted.setenv("DATA_KEY", Fernet.generate_key().decode())
    hosted.setenv("OPS_TOKEN", "synthetic-operator-auth")
    sim = Simulator([dict(awb="DLTEST", ndr_id="ev-test", reason_code="COD_NOT_READY")])
    tms = Tms("https://test.invalid", sim.transport, limit=None, sleep=lambda _: None)
    route = "/api/eval/conversations"
    body = {"awb": "DLTEST", "tms_api_key": "tenant-secret"}
    auth = {"Authorization": "Bearer synthetic-operator-auth"}
    try:
        with TestClient(create_app(live=tms)) as client:
            assert client.get("/api/ops").status_code == 401
            assert client.get("/healthz").json()["workers"] == "ok"
            started = client.post(route, json=body).json()
            assert started["messages"]
            cid = started["conversation_id"]
            path = route + "/" + cid + "/messages"
            assert client.post(path, json={"text": "payment link"}).json()["messages"]
            assert not sim.effects
        with TestClient(create_app(live=tms)) as client:
            sim.drop_next = True
            assert client.post(path, json={"text": "yes"}).json()["messages"]
            assert client.get("/api/ops/" + cid, headers=auth).status_code == 404
            assert "DLTEST" not in client.get("/api/ops", headers=auth).text
        with TestClient(create_app(live=tms)) as client:
            assert client.post(route, json=body).json() == {"conversation_id": cid, "messages": []}
            assert client.post(path, json={"text": "yes"}).json() == {"messages": []}
            assert [e["action"] for e in sim.effects] == ["prepaid"]
        hosted.setenv("ENABLE_EVAL", "false")
        with TestClient(create_app(live=tms)) as client:
            assert client.post(route, json=body).status_code == 404
            assert client.post(path, json={"text": "yes"}).status_code == 404
    finally:
        tms.close()


@pytest.mark.skipif(not (DIST / "index.html").exists(), reason="Build frontend for smoke checks")
def test_release_probe_uses_exact_hooks_and_no_business_mutation(hosted):
    hosted.setenv("DATA_KEY", Fernet.generate_key().decode())
    hosted.setenv("OPS_TOKEN", "synthetic-operator-auth")
    hosted.setenv("RENDER_GIT_COMMIT", "a" * 64)
    sim = Simulator([dict(awb="DLTEST", ndr_id="N1", reason_code="CUSTOMER_NOT_REACHABLE")])
    tms = Tms("https://test.invalid", sim.transport, limit=None)
    try:
        with TestClient(create_app(live=tms)) as http:
            probe(http, judge=True)
            assert tms.budget.db.execute("SELECT count(*) FROM tms_budget").fetchone()[0] == 0
            exercise(http, "DLTEST", "tenant")
            assert not sim.effects
        hosted.setenv("ENABLE_EVAL", "false")
        with TestClient(create_app(live=tms)) as http:
            probe(http, protected=True, revision="a" * 64)
            with pytest.raises(SystemExit, match="Unexpected deployment"):
                probe(http, protected=True, revision="b" * 40)
            with pytest.raises(SystemExit, match="Missing evaluator"):
                probe(http, judge=True)
    finally:
        tms.close()


def test_judge_over_loopback_http(tmp_path, monkeypatch):
    from scripts.verify_sandbox import loopback

    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("OPS_TOKEN", "synthetic-operator-token")
    monkeypatch.setenv("ENABLE_EVAL", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("TMS_API_KEY", "")
    sim = Simulator([dict(awb="DLTEST", ndr_id="N1", reason_code="CUSTOMER_NOT_REACHABLE")])
    tms = Tms("https://test.invalid", sim.transport, limit=None, sleep=lambda _: None)
    try:
        with loopback(create_app(live=tms)) as http:
            root = "/api/eval/conversations"
            start = http.post(root, json={"awb": "DLTEST", "tms_api_key": "tenant"}).json()
            assert set(start) == {"conversation_id", "messages"} and start["messages"]
            path = root + "/" + start["conversation_id"] + "/messages"
            assert http.post(path, json={"text": "UPI link bhej do"}).json()["messages"]
            assert not sim.effects
        with loopback(create_app(live=tms)) as http:
            sim.drop_next = True
            result = http.post(path, json={"text": "haan ji"}).json()
            assert set(result) == {"messages"} and set(result["messages"][0]) == {"text"}
            assert http.post(path, json={"text": "haan ji"}).json() == {"messages": []}
            assert [x["action"] for x in sim.effects] == ["prepaid"]
    finally:
        tms.close()


def test_hosted_verifier_checks_origin_and_revision_before_using_a_tenant(monkeypatch, subtests):
    from scripts import verify_sandbox

    for bad in (
        "",
        "http://desk.test",
        "https://user@desk.test",
        "https://desk.test/path",
        "https://desk.test/?key=value",
        "https://desk.test/#fragment",
    ):
        with subtests.test(url=bad):
            monkeypatch.setenv("RESCUE_URL", bad)
            with pytest.raises(SystemExit, match="trusted HTTPS"):
                with verify_sandbox.judge_api(None, True):
                    pytest.fail("Unexpected access")

    def check(api, judge, revision):
        assert judge and revision == "expected"
        assert str(api.base_url) == "https://desk.test"
        assert not api.follow_redirects and not api.trust_env
        raise SystemExit("Unexpected deployment revision")

    monkeypatch.setenv("RESCUE_URL", "https://desk.test")
    monkeypatch.delenv("EXPECTED_REVISION", raising=False)
    with pytest.raises(SystemExit, match="EXPECTED_REVISION"):
        with verify_sandbox.judge_api(None, True):
            pytest.fail("Missing deployment revision")
    monkeypatch.setenv("EXPECTED_REVISION", "expected")
    monkeypatch.setattr(verify_sandbox, "probe", check)
    with pytest.raises(SystemExit, match="Unexpected deployment revision"):
        with verify_sandbox.judge_api(None, True):
            pytest.fail("Credentials must not be sent when preflight fails")


def test_disposable_verification_keeps_tenant_credentials_private(capsys, subtests):
    import httpx
    from scripts.verify_sandbox import fresh_key, verify

    for status in (201, 500):
        with subtests.test(status=status):

            def reply(request):
                assert request.url.path == "/v1/sandbox/tenants" and request.method == "POST"
                assert "Authorization" not in request.headers
                return httpx.Response(status, json={"api_key": "disposable-canary"})

            with httpx.Client(
                base_url="https://test.invalid", transport=httpx.MockTransport(reply)
            ) as client:
                if status == 201:
                    assert fresh_key(client) == "disposable-canary"
                else:
                    with pytest.raises(SystemExit, match="Tenant creation failed") as error:
                        fresh_key(client)
                    assert "disposable-canary" not in str(error.value)
    with pytest.raises(SystemExit, match="SMOKE_KEY"):
        verify(None)
    out, err = capsys.readouterr()
    assert "disposable-canary" not in out + err


def test_shared_host_keeps_private_state_out_of_releases(tmp_path, monkeypatch):
    from zipfile import ZipFile
    from scripts.shared_host import configure
    from scripts.pack_host import pack

    root = tmp_path / "current"
    assets = root / "web" / "dist" / "assets"
    assets.mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "app").mkdir()
    for path in (
        "app/main.py",
        "requirements.txt",
        "scripts/shared_host.py",
        "web/dist/index.html",
        "web/dist/assets/ui.js",
        ".env",
        "app/desk.key",
        "web/.env",
    ):
        (root / path).write_text("fixture")
    revision = "b" * 64
    bundle = tmp_path / "build.zip"
    pack(root, revision, bundle)
    with ZipFile(bundle) as archive:
        assert set(archive.namelist()) == {
            "app/main.py",
            "requirements.txt",
            "start.py",
            "REVISION",
            "web/dist/index.html",
            "web/dist/assets/ui.js",
        }
        archive.extract("REVISION", root)
    for k in (
        "RESCUE_HOME",
        "RESCUE_HOSTED",
        "RESCUE_REVISION",
        "OPS_TOKEN",
        "DATA_KEY",
        "TMS_API_KEY",
        "VOICE_TRIAL_CONSENT",
        "PUBLIC_DEMO",
        "ENABLE_VOICE",
        "ENABLE_EVAL",
    ):
        monkeypatch.setenv(k, "")
    configure(root)
    prior = os.environ["DATA_KEY"]
    configure(root)
    assert os.environ["RESCUE_REVISION"] == revision and os.environ["DATA_KEY"] == prior
    state = tmp_path / "state"
    assert os.environ["RESCUE_HOME"] == str(state)
    (state / "live.sqlite").touch()
    (state / "service.env").unlink()
    with pytest.raises(SystemExit, match="Restore"):
        configure(root)


def test_twilio_permission_is_scoped_to_isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("TMS_API_KEY", "")
    if not (DIST / "index.html").is_file():
        pytest.skip("Build frontend first.")
    with TestClient(create_app()) as client:
        for path in ("/", "/chat", "/operator", "/settings"):
            response = client.get(path)
            assert response.status_code == 200
            policy = response.headers["content-security-policy"]
            assert ("https://api.twilio.com/2010-04-01/Accounts/" in policy) == (
                path == "/settings"
            )
            assert "form-action 'none'" in policy and "base-uri 'none'" in policy
