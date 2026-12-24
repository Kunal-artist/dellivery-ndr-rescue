"""Exercise the production release gate without contacting a host or customer."""

import httpx
import pytest

from scripts.deploy import release

SITE = "https://desk.example.invalid"
HOOK = "https://api.render.com/deploy/srv-synthetic?key=fixture"
SHA = "b" * 40


def test_release_waits_for_exact_healthy_commit_and_checks_access(subtests):
    for enabled, revision in [(True, SHA), (False, "b" * 64)]:
        with subtests.test(enabled=enabled, length=len(revision)):
            revisions = iter(["a" * len(revision), revision, revision])
            requests = []

            def service(req):
                requests.append(req)
                if req.url.host == "api.render.com":
                    assert req.method == "POST" and req.url.params["ref"] == revision
                    return httpx.Response(202)
                assert req.url.host == "desk.example.invalid" and not req.url.query
                if req.url.path == "/healthz":
                    return httpx.Response(
                        200, json={"ok": True, "workers": "ok", "revision": next(revisions)}
                    )
                if req.url.path in ("/", "/chat"):
                    return httpx.Response(
                        200,
                        text='<div id="root"></div><script src="/assets/app.js"></script><link href="/assets/app.css">',
                    )
                if req.url.path.startswith("/assets/"):
                    return httpx.Response(200, text="fixture")
                if req.url.path.startswith("/api/eval/"):
                    assert req.content == b"{}"
                    return httpx.Response(422 if enabled else 404)
                assert req.url.path in ("/api/ops", "/api/chat")
                return httpx.Response(401)

            waits = []
            with httpx.Client(base_url=SITE, transport=httpx.MockTransport(service)) as http:
                release(http, HOOK, SITE, revision, str(enabled).lower(), sleep=waits.append)
            assert waits == [10]
            assert sum(r.url.host == "api.render.com" for r in requests) == 1
            assert len([r for r in requests if r.url.path.startswith("/api/eval/")]) == 2


def test_bad_configuration_never_contacts_provider(subtests):
    def unexpected(request):
        pytest.fail("Configuration should fail before dispatch")

    with httpx.Client(base_url=SITE, transport=httpx.MockTransport(unexpected)) as http:
        for hook, origin, revision in [
            ("", SITE, SHA),
            (HOOK + "&ref=main", SITE, SHA),
            (HOOK.replace("api.render.com", "example.invalid"), SITE, SHA),
            (HOOK, "http://desk.example.invalid", SHA),
            (HOOK, SITE, "main"),
            (HOOK, SITE, "b" * 48),
        ]:
            with subtests.test(revision=revision, origin=origin), pytest.raises(SystemExit):
                release(http, hook, origin, revision, "false")


def test_rejection_timeout_and_old_service_fail_without_retrying_hook(subtests):
    for failure in ("lost", "denied", "old service"):
        with subtests.test(failure=failure):
            sends = []

            def service(req):
                if req.method == "POST":
                    sends.append(req)
                    if failure == "lost":
                        raise httpx.ReadTimeout("sensitive detail")
                    return httpx.Response(
                        403 if failure == "denied" else 200, text="sensitive detail"
                    )
                return httpx.Response(200, json={"ok": True, "workers": "ok", "revision": "a" * 40})

            with (
                httpx.Client(base_url=SITE, transport=httpx.MockTransport(service)) as http,
                pytest.raises(SystemExit) as exc,
            ):
                release(http, HOOK, SITE, SHA, "true", attempts=2, sleep=lambda _: None)
            assert len(sends) == 1
            assert "sensitive detail" not in str(exc.value) and HOOK not in str(exc.value)
