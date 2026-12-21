"""Check a running evaluation deployment without changing a delivery."""

import os
import sys

import httpx


def main():
    url = os.environ.get("RESCUE_URL", "http://127.0.0.1:8062").rstrip("/")
    base = httpx.URL(url)
    if base.scheme != "https" and base.host not in {"localhost", "127.0.0.1"}:
        sys.exit("Use HTTPS for a remote deployment.")
    with httpx.Client(base_url=url, timeout=70, trust_env=False) as http:
        if http.get("/healthz").status_code != 200:
            sys.exit("Health check failed")
        if "--live" not in sys.argv:
            print("HTTP health check passed. No TMS requests made.")
            return
        if not os.getenv("SMOKE_AWB") or not os.getenv("SMOKE_KEY"):
            sys.exit("Set SMOKE_AWB and SMOKE_KEY for a disposable sandbox tenant.")
        response = http.post(
            "/api/eval/conversations",
            json={"awb": os.environ["SMOKE_AWB"], "tms_api_key": os.environ["SMOKE_KEY"]},
        )
        if response.status_code != 200:
            sys.exit(f"Start failed with HTTP {response.status_code}")
        body = response.json()
        if not body["messages"][0]["text"]:
            sys.exit("Missing opening")
        response = http.post(
            "/api/eval/conversations/" + body["conversation_id"] + "/messages",
            json={"text": "Which delivery options are available?"},
        )
        if response.status_code != 200 or not response.json()["messages"][0]["text"]:
            sys.exit("Reply check failed")
        print("Both hook responses contained text. Write verification is separate.")


if __name__ == "__main__":
    main()
