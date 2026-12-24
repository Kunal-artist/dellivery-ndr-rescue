"""Deploy an exact Git revision via Render. Never print the hook or provider body."""

import os
import re
import time

import httpx

from scripts.smoke import probe, require


def release(http, hook, origin, revision, judge, *, sleep=time.sleep, attempts=60):
    require(
        re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", revision), "Missing or invalid Git commit"
    )
    try:
        url = httpx.URL(hook)
        site = httpx.URL(origin)
    except httpx.InvalidURL:
        raise SystemExit("Invalid deployment configuration") from None
    require(
        url.scheme == "https"
        and url.host == "api.render.com"
        and url.port is None
        and not url.userinfo
        and not url.fragment
        and re.fullmatch(r"/deploy/srv-[A-Za-z0-9-]+", url.path)
        and list(url.params.keys()) == ["key"]
        and len(url.params.get_list("key")) == 1
        and url.params["key"],
        "Set the original Render service deploy hook in the production environment",
    )
    require(
        site.scheme == "https"
        and site.host
        and not site.userinfo
        and not site.port
        and site.path == "/"
        and not site.query
        and not site.fragment,
        "Set RESCUE_URL to the public HTTPS origin",
    )
    require(judge in ("true", "false"), "Set EXPECT_EVAL to true or false")
    # A lost acknowledgement can still mean success. Never enqueue a second release.
    try:
        result = http.post(url.copy_merge_params({"ref": revision}))
    except httpx.TransportError:
        raise SystemExit("Deploy response lost. Inspect Render before retrying.") from None
    require(result.is_success, f"Render rejected deployment (HTTP {result.status_code})")
    for attempt in range(attempts):
        if attempt:
            sleep(10)
        try:
            status = http.get("/healthz")
            if status.status_code != 200:
                continue
            state = status.json()
            if (
                not isinstance(state, dict)
                or state.get("revision") != revision
                or state.get("workers") != "ok"
            ):
                continue
        except (httpx.TransportError, ValueError):
            continue
        probe(http, judge=judge == "true", protected=True, revision=revision)
        return
    raise SystemExit("Timed out waiting for the requested revision and healthy workers")


def main():
    origin = os.getenv("RESCUE_URL", "")
    try:
        with httpx.Client(
            base_url=origin, timeout=10, trust_env=False, follow_redirects=False
        ) as http:
            release(
                http,
                os.getenv("RENDER_DEPLOY_HOOK_URL", ""),
                origin,
                os.getenv("GITHUB_SHA", ""),
                os.getenv("EXPECT_EVAL") or "false",
            )
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError):
        raise SystemExit(
            "Deployment verification failed. Check configuration and service health."
        ) from None
    print("Deployed revision, protected routes, frontend and worker health verified.")


if __name__ == "__main__":
    main()
