"""A read-only check with the same TMS policy as address correction."""

from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.main import create_app


def test_serviceability_scope_and_shutdown(monkeypatch):
    with TemporaryDirectory() as home:
        monkeypatch.setenv("RESCUE_HOME", home)
        monkeypatch.setenv("OPS_TOKEN", "operator-test-token")
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setenv("TMS_API_KEY", "")
        path = "/api/ops/serviceability"
        with TestClient(create_app()) as api:
            assert api.post(path, json={"pincode": "560001"}).status_code == 401
            api.headers.update({"Authorization": "Bearer operator-test-token"})
            for invalid in ["012345", "12345", "1234567", "12345b", "१२३४५६"]:
                assert api.post(path, json={"pincode": invalid}).status_code == 422
            for pin in ["999999", "560001"]:
                response = api.post(path, json={"pincode": pin})
                assert response.json() == {"demo": True, "serviceable": pin == "560001"}
