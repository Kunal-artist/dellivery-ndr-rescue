from fastapi.testclient import TestClient

from app.main import create_app


def test_inbox_refresh_validates_auth_and_changes_after_every_write(tmp_path, monkeypatch):
    for env in ["GEMINI_API_KEY", "TMS_API_KEY", "BRAND_POLICIES"]:
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("RESCUE_HOME", str(tmp_path))
    monkeypatch.setenv("OPS_TOKEN", "desk-test-token")
    auth = {"Authorization": "Bearer desk-test-token"}
    with TestClient(create_app()) as api:
        path = "/api/ops"
        first = api.get(path, headers=auth)
        tag = first.headers["etag"]
        check = {"If-None-Match": tag}
        assert api.get(path, headers=check).status_code == 401
        cached = api.get(path, headers=auth | check)
        assert cached.status_code == 304 and cached.content == b""
        cid = api.post(path, headers=auth, json={"reason": "ADDRESS_ISSUE"}).json()["id"]
        added = api.get(path, headers=auth | check)
        assert added.status_code == 200 and added.headers["etag"] != tag
        check["If-None-Match"] = added.headers["etag"]
        api.post(path + "/" + cid + "/simulate", headers=auth, json={"text": "STOP"})
        updated = api.get(path, headers=auth | check)
        assert updated.status_code == 200 and updated.headers["etag"] != added.headers["etag"]
        assert (
            next(row for row in updated.json()["cases"] if row["id"] == cid)["status"] == "stopped"
        )
