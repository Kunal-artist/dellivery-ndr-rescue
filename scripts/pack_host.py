"""Build a secret-free shared-host artifact from a committed revision."""

import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]


def pack(stage, revision, output):
    dist = stage / "web" / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("Build the web client first.")
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("REVISION", revision + "\n")
        archive.write(stage / "requirements.txt", "requirements.txt")
        archive.write(stage / "scripts" / "shared_host.py", "start.py")
        for source in sorted((stage / "app").glob("*.py")):
            archive.write(source, source.relative_to(stage))
        archive.write(dist / "index.html", "web/dist/index.html")
        for asset in sorted((dist / "assets").iterdir()):
            if asset.suffix not in {".css", ".js", ".mp3", ".woff2", ".txt"} or not asset.is_file():
                raise SystemExit("Unexpected asset in frontend output.")
            archive.write(asset, asset.relative_to(stage))


def main():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js and npm first.")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()
    snapshot = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            revision,
            "app",
            "web",
            "requirements.txt",
            "scripts/shared_host.py",
        ],
        cwd=ROOT,
    )
    out = ROOT / ".local" / "deploy"
    out.mkdir(parents=True, exist_ok=True)
    bundle = out / f"rescue-{revision[:12]}.zip"
    with tempfile.TemporaryDirectory(dir=out) as folder:
        stage = Path(folder)
        with ZipFile(io.BytesIO(snapshot)) as archive:
            archive.extractall(stage)
        for command in (["ci", "--no-audit", "--no-fund", "--prefer-offline"], ["run", "build"]):
            subprocess.run([npm, *command], cwd=stage / "web", check=True)
        pack(stage, revision, bundle)
    print(bundle)


if __name__ == "__main__":
    main()
