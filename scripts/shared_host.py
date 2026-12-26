"""Launch the single-process competition build from a private release directory."""

import argparse
import os
from pathlib import Path
import secrets

from cryptography.fernet import Fernet
from dotenv import load_dotenv
import uvicorn


def configure(release):
    # Layout: ~/ndr/current for the code, ~/ndr/state for persistent secrets and SQLite.
    state = release.parent / "state"
    state.mkdir(mode=0o700, exist_ok=True)
    secrets_file = state / "service.env"
    if not secrets_file.exists():
        if any(state.glob("*.sqlite*")) or (state / "telegram.key").exists():
            raise SystemExit("Restore service.env before reopening existing state.")
        with secrets_file.open("x", encoding="utf8") as out:
            out.write("DATA_KEY=" + Fernet.generate_key().decode() + "\n")
            out.write("OPS_TOKEN=" + secrets.token_urlsafe(36) + "\n")
    load_dotenv(secrets_file, override=True, interpolate=False)
    os.environ.update(
        RESCUE_HOME=str(state),
        RESCUE_HOSTED="true",
        RESCUE_REVISION=(release / "REVISION").read_text().strip(),
        PUBLIC_DEMO="true",
        ENABLE_EVAL="true",
        ENABLE_VOICE="true",
        TMS_API_KEY="",
        VOICE_TRIAL_CONSENT="false",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    configure(Path(__file__).resolve().parent)
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        workers=1,
        host=args.host,
        port=args.port,
        access_log=False,
    )
