"""Build a trusted browser tool bundle and provision its private Render execution target."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import tarfile
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / ".browser-kit"
GROUP = "monhegan-offline-inspections"


def package():
    dependency = ROOT / "node_modules/playwright-core"
    if not dependency.is_dir():
        raise RuntimeError("Run npm ci in inspection first.")
    OUTPUT.mkdir(exist_ok=True)
    with tarfile.open(OUTPUT / "inspector.tar.gz", "w:gz", compresslevel=3) as archive:
        for name in ("serve.py", "check.cjs"):
            archive.add(ROOT / name, arcname=name)
        archive.add(dependency, arcname="node_modules/playwright-core")


def prepare_target():
    from render import Render
    workspace = os.environ["RENDER_WORKSPACE_ID"]
    client = Render(token=os.environ["RENDER_API_KEY"], owner_id=workspace).sandboxes
    cursor = None
    while True:
        page = client.list_groups(cursor=cursor, limit=100)
        group = next((g for g in page.groups if g.name == GROUP), None)
        if group or not page.next_cursor:
            break
        cursor = page.next_cursor
    if not group:
        group = client.create_group(GROUP, region=os.environ.get("BROWSER_SANDBOX_REGION", "oregon"))
    if group.owner_id != workspace or group.environment_id:
        raise RuntimeError("The inspection group must belong to the configured workspace and have no shared environment.")
    source = (ROOT / "Dockerfile").read_text().splitlines()[0].split()[1]
    if "@sha256:" not in source:
        raise RuntimeError("Pin the upstream browser image by digest.")
    image = client.images.import_(sandbox_group_id=group.id, name="playwright-base", source=source)
    ready = client.images.wait_until_ready(sandbox_group_id=group.id, image_id=image.id, timeout_seconds=600)
    (OUTPUT / "target.json").write_text(json.dumps({"group": group.id, "image": ready.id}), encoding="utf-8")
    # Verify the actual cloud image, filesystem and Chromium launch before accepting jobs.
    sys.path.insert(0, str(ROOT.parent / "backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from serving.browser import remote
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "candidate.zip"
        with ZipFile(sample, "w") as archive:
            archive.writestr("index.html", "<!doctype html><title>Scanner readiness</title>")
        result = asyncio.run(remote(sample, {"group": group.id, "image": ready.id}))
        if result != 0:
            raise RuntimeError(f"Offline browser readiness check stopped with code {result}.")
    print("Offline Chromium passed readiness in a disposable inspection sandbox.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--render", action="store_true")
    package()
    if parser.parse_args().render:
        prepare_target()
