"""Prepare Railway's root-owned volume before starting the unprivileged process."""

import os
import sys


def main():
    if os.geteuid() == 0:
        if os.getenv("RAILWAY_VOLUME_MOUNT_PATH") != "/data" or os.getenv("RESCUE_HOME") != "/data":
            raise SystemExit("Attach a persistent Railway volume at /data before starting.")
        # Only the mount point changes ownership. Never walk the volume as root.
        fd = os.open("/data", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchown(fd, 10001, 10001)
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
        os.setgroups([])
        os.setgid(10001)
        os.setuid(10001)

    os.umask(0o077)
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:create_app",
            "--factory",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ["PORT"],
            "--no-access-log",
            "--workers",
            "1",
        ],
    )


if __name__ == "__main__":
    main()
