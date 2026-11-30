"""Exercise a fresh install, two-creator collaboration, portable play and a backup restore.

QA_POSTGRES_URL must point at a local PostgreSQL role with CREATEDB. The script only
drops databases it creates. Start ClamAV, build frontend/dist and install the locked
runtime dependencies before running this from a checkout.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid
from zipfile import ZipFile

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextlib.contextmanager
def host(command, cwd, environment, url, logfile):
    with logfile.open("wb") as output, subprocess.Popen(command, cwd=cwd, env=environment, stdout=output,
            stderr=output, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        try:
            deadline = time.monotonic() + 40
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    with urlopen(url, timeout=2) as result:
                        if result.status == 200:
                            break
                except OSError:
                    time.sleep(.15)
            else:
                raise RuntimeError("Service did not become ready: " + logfile.read_text(errors="replace")[-1500:])
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()


def fixture(root, assets_root):
    from accounts.models import User
    from gamedata.models import StoreEntry
    from projects import assets
    from projects.exports import archive
    from projects.models import Asset
    from projects.source_handoff import handoff
    from workspace import service
    owner = User.objects.create_user("releasecheck")
    service.create_project(owner, "Release hockey")
    game, _ = service.get_project(owner, "release-hockey")
    # Rebuild from a clean source checkout. This example needs no compilation.
    checkout = root / "editable"
    files = ["examples/air-hockey/index.html", "examples/air-hockey/server/rules.json"]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    subprocess.run(["git", "clone", "--local", "--quiet", str(ROOT), str(checkout)], check=True)
    subprocess.run(["git", "checkout", "--quiet", "--detach", commit], cwd=checkout, check=True)
    for path in files:
        service.write_file(owner, game.slug, path.removeprefix("examples/air-hockey/"), (checkout/path).read_text(encoding="utf-8"))
    body = b"release rehearsal asset"
    asset = Asset.objects.create(project=game, name="credits.txt", size=len(body), uploaded_by=owner)
    path = assets.local_path(asset)
    assert path.is_relative_to(assets_root)
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    sha = service.save_checkpoint(owner, game.slug, "Two player rink")["checkpoint"]["revision"]
    handoff(owner, game.slug, sha, dict(repository="https://github.com/lukevaladie/MonheganAI", commit=commit,
            instructions="Copy examples/air-hockey to the web root. No compilation required."))
    service.publish_version(owner, game.slug, sha)
    StoreEntry.objects.create(project=game, environment="live", key="legacy-score", value={"v": 1, "points": 7})
    pack = root / "exported"
    with archive(game, sha) as source, ZipFile(source) as zipped:
        assert zipped.read("public/index.html").decode() == (checkout/files[0]).read_text(encoding="utf-8")
        zipped.extractall(pack)
    return sha, service.preview_url(owner, game.slug, sha), pack


def recovery(database, recovered, root, sha):
    # CI runs the matching backup clients inside its PostgreSQL service container.
    container = os.environ.get("QA_POSTGRES_CONTAINER")
    client = ["docker", "exec", "-i", container] if container else []
    snapshot = root / "snapshot.dump"
    with snapshot.open("wb") as output:
        subprocess.run([*client, "pg_dump", "-Fc", "--no-owner", database], stdout=output, check=True)
    shutil.copytree(root/"assets", root/"restored-assets")
    with snapshot.open("rb") as source:
        subprocess.run([*client, "pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-d", recovered],
                       stdin=source, check=True)
    with psycopg.connect(recovered) as connection:
        game, restored_sha = connection.execute("SELECT id, published_sha FROM projects_project WHERE slug='release-hockey'").fetchone()
        assert restored_sha == sha
        assert connection.execute("SELECT value FROM gamedata_storeentry WHERE project_id=%s AND key='legacy-score'", (game,)).fetchone()[0] == {"v": 1, "points": 7}
        hashes, = connection.execute("SELECT assets FROM serving_buildreview WHERE project_id=%s AND revision=%s", (game, sha)).fetchone()
        assert hashes
        for public_id, digest in hashes.items():
            copy = root / "restored-assets" / str(game) / public_id / (".checked-" + digest)
            assert hashlib.sha256(copy.read_bytes()).hexdigest() == digest
    print("Verified database, sealed asset bytes, published revision and saved score after restore.", flush=True)


def run(root, database, recovered):
    platform_port, games_port, standalone_port = free_port(), free_port(), free_port()
    backend = ROOT / "backend"
    platform = f"http://localhost:{platform_port}"
    games = f"http://127.0.0.1:{games_port}"
    standalone = f"http://127.0.0.1:{standalone_port}"
    assets = root / "assets"
    for module, base in (("qa_platform", "settings"), ("qa_games", "settings_games")):
        (root/(module+".py")).write_text(f"from config.{base} import *\nASSET_ROOT=Path({str(assets)!r})\n", encoding="utf-8")
    os.environ.update(DEBUG="1", DATABASE_URL=database, DJANGO_SETTINGS_MODULE="qa_platform",
        PLATFORM_ORIGIN=platform, GAMES_BASE_DOMAIN="games.localhost", GAMES_PORT=str(games_port),
        JOURNEY_PORT=str(platform_port), SCAN_MODE="inline", VERIFY_PUBLISHERS="0", R2_BUCKET="",
        RESEND_API_KEY="", MODERATION_EMAIL="", PYTHONPATH=os.pathsep.join([str(root), str(backend)]), NO_PROXY="*", no_proxy="*")
    sys.path[:0] = [str(root), str(backend)]
    import django
    django.setup()
    from django.core.management import call_command
    call_command("migrate", interactive=False, verbosity=0)
    call_command("demo", verbosity=0)
    sha, pinned, pack = fixture(root, assets)
    def web(port, module, health):
        return host([PYTHON, "-m", "daphne", "-b", "127.0.0.1", "-p", str(port), "config.asgi:application"],
                    backend, dict(os.environ, DJANGO_SETTINGS_MODULE=module), health, root/(module+".log"))
    def journey(script, *args):
        subprocess.run([PYTHON, str(ROOT/"scripts"/(script+".py")), *args], cwd=ROOT, check=True, timeout=180)
    with web(platform_port, "qa_platform", platform+"/healthz"), web(games_port, "qa_games", games+"/healthz"):
        for script in ("verify_public_arcade", "verify_collaboration", "verify_collaboration", "verify_hosting"):
            journey(script)
        journey("verify_air_hockey", pinned)
    with psycopg.connect(database) as connection:
        deadlocks, = connection.execute(
            "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()").fetchone()
        if deadlocks:
            raise RuntimeError(f"PostgreSQL detected {deadlocks} deadlock(s) during the release journeys.")
    recovery(database, recovered, root, sha)
    # Verify a restart using the recovered database and an independent asset copy.
    (root/"qa_restored.py").write_text("from qa_games import *\nASSET_ROOT=Path("+repr(str(root/"restored-assets"))+")\n", encoding="utf-8")
    os.environ["DATABASE_URL"] = recovered
    with web(games_port, "qa_restored", games+"/healthz"):
        headers = {"Host": "release-hockey.games.localhost", "Content-Type": "application/json"}
        with urlopen(Request(games+"/_platform/session", data=b"{}", headers=headers), timeout=10) as response:
            headers["Authorization"] = "Bearer " + json.load(response)["token"]
        with urlopen(Request(games+"/_platform/store/game/legacy-score", headers=headers), timeout=10) as response:
            assert json.load(response) == {"found": True, "value": {"v": 1, "points": 7}}
        journey("verify_air_hockey", pinned)
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    subprocess.run([npm, "ci", "--ignore-scripts", "--prefer-offline", "--no-audit", "--no-fund"], cwd=pack, check=True)
    with host(["node", "runtime/standalone.mjs"], pack, dict(os.environ, PORT=str(standalone_port)),
              standalone+"/", root/"standalone.log"):
        journey("verify_air_hockey", standalone+"/", "--standalone")


def main():
    admin = os.environ["QA_POSTGRES_URL"]
    if urlsplit(admin).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Choose a local disposable PostgreSQL service.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, psycopg.connect(admin, autocommit=True) as conn, contextlib.ExitStack() as cleanup:
        names = ["arcade_rehearsal_" + uuid.uuid4().hex[:12] for _ in range(2)]
        for name in names:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            cleanup.callback(conn.execute, sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
        database, recovered = [urlsplit(admin)._replace(path="/"+name).geturl() for name in names]
        run(Path(folder), database, recovered)


if __name__ == "__main__":
    main()
