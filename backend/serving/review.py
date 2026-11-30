"""Bind approvals to immutable Git revisions and exact copies of uploaded assets."""
import hashlib
import json
import stat
import subprocess
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from django.core.cache import cache
from django.db import transaction
from dulwich.object_store import iter_tree_contents
from dulwich.objects import Blob

from projects import assets as storage

from .checks import RULES, ScanIssue, inspect_bytes, scanner_version
from .models import BuildReview, Inspection
from . import versions

# A different acceptance policy invalidates prior receipts. Byte-scan results remain reusable.
CHECK_POLICY = hashlib.sha256(RULES.encode() + Path(__file__).read_bytes() +
                              (Path(__file__).with_name("browser.py")).read_bytes() +
                              b"".join((Path(__file__).resolve().parents[2] / "inspection" / name).read_bytes()
                                       for name in ("check.cjs", "serve.py", "Dockerfile"))).hexdigest()


@lru_cache
def match_policy(version):
    runtime = versions.by_version(version)
    return hashlib.sha256(RULES.encode() + (runtime.directory / "rules.mjs").read_bytes()).hexdigest()


def build_rules(store, tree, version):
    from .views import _blob
    key = "has-match-rules-" + tree.decode()
    has_rules = cache.get(key)
    if has_rules is None:
        has_rules = _blob(store, tree, "server/rules.json") is not None
        cache.set(key, has_rules, 86400)
    return match_policy(version) if has_rules else RULES


def validate_match_rules(body, version):
    compiler = versions.by_version(version).directory / "rules.mjs"
    key = hashlib.sha256(match_policy(version).encode() + body).hexdigest()
    cached = Inspection.objects.filter(pk=key).first()
    if cached is None:
        finding = "Keep server/rules.json within 32 KiB."
        if len(body) <= 32768:
            try:
                result = subprocess.run(["node", str(compiler), "--validate"], input=body,
                                        capture_output=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ScanIssue("The match rules validator is unavailable. Retry the inspection.") from exc
            finding = result.stderr.decode("utf-8", errors="replace")[:250].strip() if result.returncode else ""
            if result.returncode and not finding:
                raise ScanIssue("The match rules validator stopped. Retry the inspection.")
        cached, _ = Inspection.objects.get_or_create(pk=key, defaults={"finding": finding})
    if cached.finding:
        raise ScanIssue("Check server/rules.json. " + cached.finding, "flagged")


def asset_bytes(asset, digest=""):
    try:
        with closing(storage.open_snapshot(asset, digest)) as stream:
            body = stream.read(asset.size + 1)
    except (OSError, BotoCoreError, ClientError) as exc:
        raise ScanIssue(f"Upload {asset.name} completely, then retry the check.") from exc
    if len(body) != asset.size or (digest and hashlib.sha256(body).hexdigest() != digest):
        raise ScanIssue(f"The stored bytes for {asset.name} changed. Upload it again as a new asset.")
    return body


@transaction.atomic
def seal_asset(asset, digest, data, owner_id):
    from projects.publishing import check_storage, lock_owner
    from workspace.service import WorkspaceError
    from .models import SealedAsset
    lock_owner(owner_id)
    _, created = SealedAsset.objects.get_or_create(asset=asset, digest=digest)
    if created:
        try:
            check_storage(owner_id)
        except WorkspaceError as exc:
            raise ScanIssue(str(exc)) from exc
        storage.save_snapshot(asset, digest, data)


def review_for(project, tree, revision, *, draft=False):
    from django.conf import settings
    from projects.publishing import consume, lock_owner
    from workspace.service import WorkspaceError
    if not draft:
        existing = BuildReview.objects.filter(project=project, revision=revision).first()
        if existing:
            return existing
    with transaction.atomic():
        from projects.models import Project
        project = Project.objects.select_for_update().get(pk=project.pk)
        assets = list(project.assets.filter(withdrawn=False).order_by("pk").values_list("public_id", flat=True))
        if draft:
            inputs = json.dumps([project.runtime_version, assets, project.service_origins, project.service_purpose]).encode()
            revision = "draft-" + hashlib.sha256(tree + inputs).hexdigest()
        lock_owner(project.created_by_id)
        review, created = BuildReview.objects.get_or_create(project=project, revision=revision, defaults={
            "runtime_version": project.runtime_version,
            "tree": tree.decode(), "asset_ids": assets,
            "origins": project.service_origins, "origin_purpose": project.service_purpose,
        })
        if created:
            try:
                consume(project.created_by_id, "scans", settings.PUBLISHER_DAILY_SCANS)
            except WorkspaceError as exc:
                raise ScanIssue(str(exc), "pending") from exc
            from django.db.models import Sum
            from django.utils import timezone
            from projects.models import PublisherUsage
            started = PublisherUsage.objects.filter(
                owner_id=project.created_by_id, day__gte=timezone.localdate().replace(day=1)
            ).aggregate(total=Sum("scans"))["total"] or 0
            if started > settings.PUBLISHER_MONTHLY_SCANS:
                # Inspection compute is shared by every publisher on the installation.
                raise ScanIssue("This publisher has used its inspections for the month. Ask the operator for more.", "pending")
    return review


def inspect_build(review, store):
    tree = review.tree.encode()
    assets = review.project.assets.filter(public_id__in=review.asset_ids)
    if review.disabled:
        raise ScanIssue("A moderator disabled this revision. Ask the owner for another version.", "disabled")
    engine = scanner_version()
    rule_version = build_rules(store, tree, review.runtime_version)
    from django.conf import settings
    needs_browser = settings.BROWSER_CHECK_MODE != "development"
    if review.engine == engine and review.rules == rule_version and review.browser_policy == CHECK_POLICY and (review.browser_checked or not needs_browser):
        if review.status == "approved":
            return review
        if review.status == "flagged":
            raise ScanIssue(review.detail, "flagged")

    # The lock is only a duplicate-work optimization. Each approval uses immutable
    # bytes and a final version check, including when two service processes race.
    lock = f"build-inspection-{review.pk}"
    if not cache.add(lock, True, timeout=120):
        raise ScanIssue("Inspection is in progress. Reload in a few seconds.", "pending")
    try:
        from .views import _blob
        entry = _blob(store, tree, "index.html")
        if not isinstance(entry, Blob) or not entry.data.strip():
            raise ScanIssue("Put the contents of your browser build folder at the project root with a nonempty index.html.", "flagged")
        hashes = {}
        count = 0
        size = 0
        for item in iter_tree_contents(store, tree):
            name = item.path.decode("utf-8")
            if name.split("/", 1)[0].lower() in {"_platform", "_assets"}:
                raise ScanIssue("Move files out of the reserved _assets and _platform folders.", "flagged")
            if not stat.S_ISREG(item.mode):
                raise ScanIssue(f"{name}: replace links and submodules with browser files.", "flagged")
            blob = store[item.sha]
            if not isinstance(blob, Blob):
                raise ScanIssue("The Git tree contains a missing browser file. Resend the build.")
            count += 1
            size += blob.raw_length()
            if count > 2000 or size > 100 * 1024 * 1024:
                raise ScanIssue("Send a build under 100 MiB with at most 2,000 files.")
            inspect_bytes(name, blob.data, engine)
            if name == "server/rules.json":
                validate_match_rules(blob.data, review.runtime_version)
        if assets.count() != len(review.asset_ids):
            raise ScanIssue("An asset was removed. Send a new revision with the remaining files.")
        for asset in assets:
            previous = review.assets.get(asset.public_id, "")
            data = asset_bytes(asset, previous)
            digest = inspect_bytes(asset.name, data, engine)
            if not previous:
                seal_asset(asset, digest, data, review.project.created_by_id)
            hashes[asset.public_id] = digest
        from .browser import inspect_browser
        # A signature refresh re-reads the same sealed bytes. The page already passed the
        # browser under this policy, so only the byte scan needs repeating.
        if review.browser_checked and review.browser_policy == CHECK_POLICY and review.assets == hashes and review.file_count == count:
            browser_checked = True
        else:
            browser_checked = inspect_browser(review, store, tree, assets, hashes)
        if scanner_version() != engine:
            raise ScanIssue("Scanner signatures changed. Retry the check.")
        files = "file" if count == 1 else "files"
        uploads = "asset" if len(hashes) == 1 else "assets"
        detail = f"{engine} reported no detection in {count} Git {files} and {len(hashes)} uploaded {uploads}. Browser file rules passed."
        if browser_checked:
            detail += " The entry page passed an isolated offline Chromium check."
        if rule_version == match_policy(review.runtime_version):
            detail += " The match rules compiled within the supported limits."
        with transaction.atomic():
            review = BuildReview.objects.select_for_update().get(pk=review.pk)
            if review.disabled:
                raise ScanIssue("A moderator disabled this revision. Select another revision.", "disabled")
            review.engine, review.rules = engine, rule_version
            review.status, review.detail = "approved", detail
            review.browser_policy, review.browser_checked = CHECK_POLICY, browser_checked
            review.assets, review.file_count = hashes, count
            review.save()
        return review
    except ScanIssue as exc:
        if exc.status == "flagged":
            BuildReview.objects.filter(pk=review.pk).update(
                engine=engine, rules=rule_version, browser_policy=CHECK_POLICY, status="flagged", detail=str(exc)[:500], file_count=0,
            )
            if review.project.published_sha == review.revision:
                from .moderation import disable_review
                disable_review(review)
        elif review.status != "approved":
            BuildReview.objects.filter(pk=review.pk).update(status=exc.status, detail=str(exc)[:500])
        raise
    except (OSError, BotoCoreError, ClientError, KeyError, ValueError, RecursionError) as exc:
        raise ScanIssue("Inspection could not read the complete build. Check its files and storage, then retry.") from exc
    finally:
        cache.delete(lock)
