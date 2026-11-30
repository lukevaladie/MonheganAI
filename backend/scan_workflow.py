"""Build and run the private ClamAV installation used by a single Render task."""
import asyncio
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from render import Retry, TaskContext, Workflows


ENGINE_VERSION = "1.4.7"
ENGINE_SHA256 = "3bbb8ac72e9f9238d51ec6d52d8c34ab78967061ce6d15908fcbe4c4fb2bea3a"
ENGINE_URL = (
    f"https://github.com/Cisco-Talos/clamav/releases/download/clamav-{ENGINE_VERSION}/"
    f"clamav-{ENGINE_VERSION}.linux.x86_64.deb"
)
BUNDLE = Path(os.getenv("CLAMAV_BUNDLE", Path(__file__).parent / ".clamav")).resolve()
PREFIX = BUNDLE / "usr/local"
app = Workflows()


def scanner_environment():
    # Only the scanner processes need the vendor libraries.
    return dict(os.environ, LD_LIBRARY_PATH=str(PREFIX / "lib"))


def update_database(data, work):
    import pwd

    config = work / "freshclam.conf"
    config.write_text(
        f"DatabaseDirectory {data}\nDatabaseOwner {pwd.getpwuid(os.getuid()).pw_name}\n"
        "DatabaseMirror database.clamav.net\nMaxAttempts 1\n",
        encoding="utf-8",
    )
    subprocess.run(
        [PREFIX / "bin/freshclam", f"--config-file={config}"],
        env=scanner_environment(), timeout=90, check=True,
    )


def install():
    """Build an unprivileged native bundle with a verified engine and signed definitions."""
    BUNDLE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        package = work / "clamav.deb"
        subprocess.run(["curl", "-fLsS", "--retry", "2", "-o", package, ENGINE_URL], check=True)
        with package.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != ENGINE_SHA256:
            raise RuntimeError("Downloaded ClamAV package failed SHA-256 verification.")
        subprocess.run(["dpkg-deb", "--extract", package, BUNDLE], check=True)
        data = BUNDLE / "signatures"
        data.mkdir(exist_ok=True)
        update_database(data, work)


@contextmanager
def private_scanner():
    # Each Render run has its own filesystem and network namespace. Only this
    # task may reach the daemon. Keep runtime database updates out of the build.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        data = work / "signatures"
        shutil.copytree(BUNDLE / "signatures", data)
        update_database(data, work)
        port = int(os.environ.get("CLAMD_PORT", "3310"))
        config = work / "clamd.conf"
        config.write_text(
            f"DatabaseDirectory {data}\nTCPAddr 127.0.0.1\nTCPSocket {port}\n"
            f"TemporaryDirectory {work}\nForeground yes\nMaxThreads 2\n"
            "StreamMaxLength 32M\nAlertExceedsMax yes\nAlertEncrypted yes\n",
            encoding="utf-8",
        )
        with subprocess.Popen(
            [PREFIX / "sbin/clamd", f"--config-file={config}"], env=scanner_environment()
        ) as daemon:
            try:
                deadline = time.monotonic() + 60
                while daemon.poll() is None and time.monotonic() < deadline:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=1) as conn:
                            conn.sendall(b"zPING\0")
                            with conn.makefile("rb") as reply:
                                if reply.read(5) == b"PONG\0":
                                    break
                    except OSError:
                        pass
                    time.sleep(0.25)
                else:
                    raise RuntimeError("ClamAV did not load its signature database within 60 seconds.")
                yield
            finally:
                if daemon.poll() is None:
                    daemon.terminate()
                    try:
                        daemon.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        daemon.kill()


def inspect_reservation(reservation_id):
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    from serving.jobs import run_batch

    try:
        with private_scanner():
            return run_batch(reservation_id)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        from serving.jobs import fail_batch

        fail_batch(reservation_id, "ClamAV could not start or update its definitions. Ask the host to check the scanner logs, then retry.")
        raise


@app.task(plan="2c-4g", timeout_seconds=300, retry=Retry(max_retries=0, wait_duration_ms=1000))
async def scan_batch(ctx: TaskContext, reservation_id: str):
    # The SDK invokes tasks on its event loop; Django transactions and the
    # scanner process lifecycle both belong in a synchronous worker thread.
    return await asyncio.to_thread(inspect_reservation, reservation_id)


if __name__ == "__main__":
    if sys.argv[1:] == ["--install"]:
        install()
    else:
        app.start()
