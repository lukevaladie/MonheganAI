"""Run the sealed web build in an offline disposable machine, never in Django."""
import asyncio
import json
import logging
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from django.conf import settings
from dulwich.object_store import iter_tree_contents
from .checks import ScanIssue

log = logging.getLogger(__name__)


VM_SECONDS = 120
# The least one browser check is charged, covering machine start-up and shutdown.
MIN_VM_SECONDS = 30


def reserve_browser():
    """Set aside a whole machine lifetime before launching it. Returns the month charged."""
    from django.db import transaction
    from django.utils import timezone
    from .models import ScanMonth
    with transaction.atomic():
        month, _ = ScanMonth.objects.select_for_update().get_or_create(month=timezone.localdate().replace(day=1))
        if month.browser_seconds + VM_SECONDS > settings.BROWSER_MONTHLY_SECONDS:
            raise ScanIssue("The monthly browser inspection allowance is used.", "pending")
        month.browser_seconds += VM_SECONDS
        month.save(update_fields=["browser_seconds"])
        return month.pk


def settle_browser(month, elapsed):
    """Return the unused part of a machine's reservation once it has been shut down."""
    from django.db.models import F
    from .models import ScanMonth
    refund = VM_SECONDS - min(VM_SECONDS, max(MIN_VM_SECONDS, int(elapsed) + 1))
    if refund:
        ScanMonth.objects.filter(pk=month, browser_seconds__gte=refund).update(browser_seconds=F("browser_seconds") - refund)


KIT = settings.BASE_DIR.parent / "inspection" / ".browser-kit"


async def remote(candidate, target):
    from render import RenderAsync
    from render.sandbox import SandboxExecExit, SandboxExecOutput
    sandboxes = RenderAsync().sandboxes
    box = await sandboxes.create(image=target["image"], timeout_seconds=VM_SECONDS,
                                 sandbox_group_id=target["group"], network_policy="deny-all",
                                 env={"PLAYWRIGHT_BROWSERS_PATH": "/ms-playwright"})
    log.info("Starting isolated browser %s", box.id)
    try:
        async with asyncio.timeout(VM_SECONDS - 5):
            await sandboxes.wait_until_running(box.id, timeout_seconds=45)
            await sandboxes.copy_to(box.id, KIT / "inspector.tar.gz", "/tmp/inspector.tar.gz")
            await sandboxes.copy_to(box.id, candidate, "/tmp/candidate.zip")
            command = ("mkdir -p /tmp/monhegan-inspection && tar -xzf /tmp/inspector.tar.gz -C /tmp/monhegan-inspection "
                       "&& chmod 644 /tmp/candidate.zip && timeout -k 2 70 runuser -u pwuser -- "
                       "env HOME=/home/pwuser PLAYWRIGHT_BROWSERS_PATH=/ms-playwright "
                       "node /tmp/monhegan-inspection/check.cjs /tmp/candidate.zip")
            stage = "starting inspector"
            milestones = {"inspection: server ready", "inspection: browser ready", "inspection: page checked"}
            async for event in sandboxes.exec(box.id, command):
                if isinstance(event, SandboxExecOutput):
                    for line in event.data.splitlines():
                        if line in milestones:
                            stage = line
                if isinstance(event, SandboxExecExit):
                    if event.exit_code not in (0, 2):
                        log.warning("Sandbox inspection stopped at %s (exit %s)", stage, event.exit_code)
                    return event.exit_code if event.exit_code or stage == "inspection: page checked" else 1
    finally:
        await asyncio.wait_for(sandboxes.terminate(box.id), timeout=15)


def inspect_browser(review, store, tree, assets, hashes):
    from .review import asset_bytes
    mode = settings.BROWSER_CHECK_MODE
    if mode == "development":
        return False
    try:
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "candidate.zip"
            with ZipFile(candidate, "w", ZIP_DEFLATED, compresslevel=1) as archive:
                for entry in iter_tree_contents(store, tree):
                    name = entry.path.decode("utf-8")
                    if name != "server/rules.json":
                        archive.writestr(name, store[entry.sha].data)
                for asset in assets:
                    archive.writestr(f"_assets/{asset.public_id}/{asset.name}", asset_bytes(asset, hashes[asset.public_id]))
                from .versions import release
                version = release(review)
                archive.write(version.sdk, "_platform/sdk.js")
                archive.write(version.client, "_platform/colyseus.js")
            if mode == "render":
                target = json.loads((KIT / "target.json").read_text(encoding="utf-8"))
                month = reserve_browser()
                started = time.monotonic()
                code = asyncio.run(remote(candidate, target))
                # Only a machine that was shut down cleanly is trued up. A failure keeps the full reservation.
                settle_browser(month, time.monotonic() - started)
            elif mode == "docker":
                from uuid import uuid4
                name = "monhegan-inspect-" + uuid4().hex
                try:
                    result = subprocess.run([
                        "docker", "run", "--name", name, "--rm", "--network=none", "--read-only",
                        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--cpus=1", "--memory=1g",
                        "--pids-limit=160", "--tmpfs", "/tmp:rw,nosuid,size=256m",
                        "--mount", f"type=bind,src={candidate},dst=/candidate.zip,readonly",
                        settings.BROWSER_DOCKER_IMAGE, "/candidate.zip",
                    ], timeout=35, capture_output=True)
                    code = result.returncode
                except subprocess.TimeoutExpired:
                    subprocess.run(["docker", "rm", "-f", name], timeout=10, capture_output=True)
                    raise
            else:
                raise ScanIssue("Configure an isolated browser inspector.")
    except ScanIssue:
        raise
    except Exception as exc:
        log.error("Browser check failed (%s)", type(exc).__name__)
        raise ScanIssue("The isolated browser is unavailable. Retry the inspection.") from exc
    if code == 2:
        raise ScanIssue("The entry page failed its browser check or triggered a navigation, popup or download.", "flagged")
    if code != 0:
        raise ScanIssue("The isolated browser did not finish. Retry the inspection.")
    return True
