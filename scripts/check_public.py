"""Reject local-only files anywhere in publishable Git history without logging paths."""

from fnmatch import fnmatchcase
from pathlib import PurePosixPath
import subprocess

PRIVATE_NAMES = (
    ".env",
    ".env.*",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.sqlite*",
    "*.db",
    "*.db-*",
    "*.log",
    "*.zip",
    "ndr_events.jsonl",
    "sample_conversations.jsonl",
    "client_brief.md",
    "kickoff_transcript.md",
)


def private(path):
    p = PurePosixPath(path.lower())
    return ".local" in p.parts or (
        p.name != ".env.example" and any(fnmatchcase(p.name, rule) for rule in PRIVATE_NAMES)
    )


def files(*args):
    return subprocess.check_output(["git", *args]).decode(errors="replace").split("\0")


def main():
    # Include removed and renamed files, plus index additions before the first push.
    paths = set(files("ls-files", "-z"))
    paths.update(
        files("log", "--all", "--full-history", "--no-renames", "--format=", "--name-only", "-z")
    )
    count = sum(private(p) for p in paths if p)
    if count:
        raise SystemExit(
            f"Blocked publication. Review {count} private file path(s) in the index or history."
        )
    print("No prohibited file paths in the Git index or history.")


if __name__ == "__main__":
    main()
