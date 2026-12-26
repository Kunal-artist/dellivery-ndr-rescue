"""Rebuild committed source without local packages, secrets or the private pilot ZIP."""

import argparse
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wheels", type=Path, help="Install Python packages offline from this directory"
    )
    parser.add_argument("--browser", action="store_true", help="Also run the Playwright suite")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        parser.error("Use CPython 3.11, matching the release image.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        parser.error("Install Node.js 24 with npm first.")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    print(f"Testing Git snapshot {revision}", flush=True)
    archive = subprocess.check_output(["git", "archive", "--format=zip", revision], cwd=ROOT)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            (
                "GEMINI_",
                "TMS_",
                "RESCUE_",
                "RAILWAY_",
                "RENDER",
                "VOICE_",
                "TWILIO_",
                "TELEGRAM_",
                "SMOKE_",
                "PYTHON",
                "PYTEST_",
            )
        )
    }
    for key in (
        "DATA_KEY",
        "OPS_TOKEN",
        "ENABLE_VOICE",
        "BRAND_POLICIES",
        "DESK_SCALE",
        "SHOTS",
        "VIRTUAL_ENV",
        "NODE_PATH",
    ):
        env.pop(key, None)
    env.update(
        ENABLE_EVAL="false", PYTHONUTF8="1", PYTHONNOUSERSITE="1", PIP_DISABLE_PIP_VERSION_CHECK="1"
    )
    with TemporaryDirectory(prefix="rescue-clean-") as folder:
        base = Path(folder)
        source = base / "source"
        with ZipFile(io.BytesIO(archive)) as files:
            files.extractall(source)
        for path in (".env", ".local", ".venv", "web/node_modules", "web/dist"):
            if (source / path).exists():
                raise SystemExit(f"Unexpected private or generated path in Git: {path}")

        def run(*cmd, cwd=source):
            subprocess.run(cmd, cwd=cwd, env=env, check=True)

        executable = base / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run(sys.executable, "-I", "-m", "venv", base / "env")
        env["PATH"] = str(executable.parent) + os.pathsep + env["PATH"]
        offline = ["--no-index", "--find-links", str(args.wheels.resolve())] if args.wheels else []
        pip = [executable, "-m", "pip"]
        # Run from the runtime-only install first so test dependencies cannot hide missing imports.
        for manifest in ("requirements.txt", "requirements-dev.txt"):
            run(*pip, "install", "--only-binary=:all:", "-q", *offline, "-r", manifest)
            run(*pip, "check")
            if manifest == "requirements.txt":
                run(executable, "-c", "from app.main import create_app; create_app()", cwd=source)
        run(
            npm,
            "ci",
            "--no-fund",
            "--no-audit",
            "--prefer-offline",
            "--fetch-retries=1",
            cwd=source / "web",
        )
        run(npm, "run", "build", cwd=source / "web")
        run(executable, "-m", "ruff", "check", "app", "scripts", "tests")
        run(executable, "-m", "pytest", "-q", "-rs")
        run(executable, "scripts/evaluate.py", "--suite", "challenge", "--min-pct", "100")
        if args.browser:
            run(npm, "run", "test:e2e", cwd=source / "web")
        print("Clean snapshot passed. Pilot ZIP and external services excluded.", flush=True)


if __name__ == "__main__":
    main()
