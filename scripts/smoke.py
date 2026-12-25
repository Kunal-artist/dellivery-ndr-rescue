"""Probe a running service. Only --live starts a synthetic customer conversation."""

import argparse
import os
import re

import httpx


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def probe(http, judge=False, *, protected=False, revision=None):
    health = http.get("/healthz")
    require(health.status_code == 200, "Health check failed")
    state = health.json()
    require(state.get("ok") is True and state.get("workers") == "ok", "Worker health failed")
    if revision:
        require(state.get("revision") == revision, "Unexpected deployment revision")
    if not (judge or protected):
        return
    for path in ("/", "/chat"):
        page = http.get(path)
        require(page.status_code == 200 and 'id="root"' in page.text, "Missing web application")
        assets = re.findall(r'(?:href|src)="(/assets/[\w.-]+\.(?:css|js))"', page.text)
        require({p.rsplit(".", 1)[1] for p in assets} == {"css", "js"}, "Missing frontend build")
        for asset in assets:
            result = http.get(asset)
            require(
                result.status_code == 200
                and result.content
                and "text/html" not in result.headers.get("content-type", ""),
                "Asset unavailable",
            )
    require(http.get("/api/ops").status_code == 401, "Desk needs operator authentication")
    require(http.get("/api/chat").status_code == 401, "Chat needs a private link")
    # Empty payloads check the exact routes without triggering a TMS or Gemini request.
    for suffix in ("", "/probe/messages"):
        result = http.post("/api/eval/conversations" + suffix, json={})
        if judge:
            require(result.status_code == 422, "Missing evaluator route or request validation")
        else:
            require(result.status_code == 404, "Evaluator should be disabled")


def nonempty(response, name):
    require(response.status_code == 200, f"{name} failed with HTTP {response.status_code}")
    body = response.json()
    messages = body.get("messages")
    require(
        isinstance(messages, list)
        and messages
        and all(
            isinstance(m, dict)
            and set(m) == {"text"}
            and isinstance(m["text"], str)
            and m["text"].strip()
            for m in messages
        ),
        f"Missing {name} text. Use a fresh open test shipment.",
    )
    return body


def exercise(http, awb, key):
    require(awb and key, "Set SMOKE_AWB and SMOKE_KEY for a disposable sandbox tenant.")
    route = "/api/eval/conversations"
    body = nonempty(http.post(route, json={"awb": awb, "tms_api_key": key}), "opening")
    cid = body.get("conversation_id")
    require(isinstance(cid, str) and re.fullmatch(r"[\w-]+", cid), "Invalid conversation ID")
    nonempty(
        http.post(
            f"{route}/{cid}/messages", json={"text": "Which delivery options are available?"}
        ),
        "reply",
    )


def check_demo(http):
    """Exercise a disposable workspace and revoke it, leaving the operator desk untouched."""
    started = http.post("/api/demo", json={})
    require(started.status_code == 200, "Demo bootstrap failed or rate limited")
    token = started.json().get("token")
    require(isinstance(token, str) and token.startswith("demo."), "Public demo disabled")
    headers = {"Authorization": "Bearer " + token}
    try:
        inbox = http.get("/api/ops", headers=headers)
        require(inbox.status_code == 200, "Demo inbox unavailable")
        data = inbox.json()
        require(
            data.get("demo") is True and len(data.get("cases", [])) == 16, "Unexpected demo data"
        )
    finally:
        result = http.delete("/api/demo", headers=headers)
        require(result.status_code == 204, "Demo revocation failed")
    require(http.get("/api/ops", headers=headers).status_code == 401, "Expired desk accepted")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument(
        "--judge", action="store_true", help="Check protected UI, assets and evaluator validation"
    )
    args.add_argument(
        "--live", action="store_true", help="Send one neutral message with a disposable key"
    )
    args.add_argument("--protected", action="store_true", help="Check UI and disabled evaluator")
    args.add_argument("--demo", action="store_true", help="Open and revoke a disposable demo")
    options = args.parse_args()
    if options.protected and (options.live or options.judge):
        args.error("--protected requires disabled evaluator routes")
    url = os.environ.get("RESCUE_URL", "http://127.0.0.1:8062").rstrip("/")
    base = httpx.URL(url)
    require(
        base.host
        and not base.userinfo
        and base.path == "/"
        and not base.query
        and not base.fragment
        and (
            base.scheme == "https"
            or (base.scheme == "http" and base.host in {"localhost", "127.0.0.1"})
        ),
        "Use a trusted HTTPS origin or loopback HTTP.",
    )
    try:
        with httpx.Client(
            base_url=url, timeout=70, trust_env=False, follow_redirects=False
        ) as http:
            probe(http, options.judge, protected=options.protected)
            if options.demo:
                check_demo(http)
                print("Public demo loaded and revoked.")
            if options.live:
                exercise(http, os.getenv("SMOKE_AWB"), os.getenv("SMOKE_KEY"))
                print("Both hooks replied. Write verification is separate.")
            else:
                print("Service checks passed. No customer conversations started.")
    except (httpx.HTTPError, ValueError, AttributeError):
        raise SystemExit("Check the service URL, connectivity and response format.") from None


if __name__ == "__main__":
    main()
