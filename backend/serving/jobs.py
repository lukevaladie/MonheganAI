"""Reserve bounded workflow compute and gate play on a recorded inspection."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from gitstore.store import PostgresObjectStore
from .checks import ScanIssue
from .models import BuildReview, ScanBatch, ScanMonth
from .review import CHECK_POLICY, build_rules, inspect_build, review_for

JOB_SECONDS = 300
# The least one batch is charged, covering task start-up that this process cannot time.
MIN_JOB_SECONDS = 45
RESCAN_AFTER = timedelta(days=7)
PENDING ="Checking this revision. Refresh in a moment. The current release stays available."


@transaction.atomic
def reserve(*, retry=False):
    month = timezone.now().date().replace(day=1)
    budget, _ = ScanMonth.objects.select_for_update().get_or_create(month=month)
    recent = timezone.now() - timedelta(seconds=JOB_SECONDS + 120)
    active = ScanBatch.objects.filter(created_at__gt=recent, finished_at__isnull=True).first()
    if active:
        # Render deduplicates an uncertain submission by its reservation UUID.
        return active if retry and active.error and not active.started_at else None
    if budget.reserved_seconds + JOB_SECONDS > settings.SCAN_MONTHLY_SECONDS:
        raise ScanIssue("The monthly scan allowance is used. Retry next month or ask the host to raise the limit.", "pending")
    budget.reserved_seconds += JOB_SECONDS
    budget.save(update_fields=["reserved_seconds"])
    return ScanBatch.objects.create()


def dispatch(*, retry=False):
    from .dispatch import DispatchRejected, start_batch
    batch = reserve(retry=retry)
    if batch:
        try:
            start_batch(str(batch.pk))
        except DispatchRejected as exc:
            fail_batch(batch.pk, str(exc))
            settle(batch.pk, never_ran=True)
            raise ScanIssue(str(exc)) from None
        except Exception as exc:
            # A timeout may follow a successful remote enqueue. Keep its reservation.
            detail = f"Could not confirm the scan job ({type(exc).__name__}). Retry the inspection using the same reservation."
            ScanBatch.objects.filter(pk=batch.pk, finished_at__isnull=True).update(error=detail)
            raise ScanIssue(detail) from exc


def run_batch(reservation_id):
    from .checks import scanner_version
    engine = scanner_version()
    if not ScanBatch.objects.filter(pk=reservation_id, started_at__isnull=True, finished_at__isnull=True).update(started_at=timezone.now(), engine=engine):
        return 0
    processed = 0
    try:
        for review in BuildReview.objects.filter(Q(origins=[]) | Q(origins_approved=True), status="pending", disabled=False, project__suspended=False).select_related("project").order_by("pk"):
            try:
                inspect_build(review, PostgresObjectStore(review.project_id))
            except ScanIssue as exc:
                BuildReview.objects.filter(pk=review.pk).update(status=exc.status, detail=str(exc)[:500])
            processed += 1
    finally:
        ScanBatch.objects.filter(pk=reservation_id).update(finished_at=timezone.now())
        settle(reservation_id)
    return processed


def settle(reservation_id, *, never_ran=False):
    """Return the part of a batch's five-minute reservation that it did not use.

    The allowance is a ceiling on paid compute, and compute is billed for the time a
    task runs. Charging every batch the full timeout meant a month's allowance bought
    150 batches however short they were. The charge is the time from reservation to
    finish, which includes queueing and so errs toward overcounting, with a floor.
    A submission the host confirmed it rejected used nothing.
    """
    with transaction.atomic():
        batch = ScanBatch.objects.select_for_update().filter(
            pk=reservation_id, finished_at__isnull=False, charged_seconds__isnull=True).first()
        if not batch:
            return
        used = int((batch.finished_at - batch.created_at).total_seconds()) + 1
        charged = 0 if never_ran else min(JOB_SECONDS, max(MIN_JOB_SECONDS, used))
        refund = JOB_SECONDS - charged
        if refund:
            ScanMonth.objects.filter(month=batch.created_at.date().replace(day=1), reserved_seconds__gte=refund).update(
                reserved_seconds=F("reserved_seconds") - refund)
        batch.charged_seconds = charged
        batch.save(update_fields=["charged_seconds"])


def fail_batch(reservation_id, detail):
    with transaction.atomic():
        batch = ScanBatch.objects.select_for_update().filter(pk=reservation_id, finished_at__isnull=True).first()
        if batch:
            batch.error, batch.finished_at = detail[:300], timezone.now()
            batch.save(update_fields=["error", "finished_at"])
            BuildReview.objects.filter(status="pending", checked_at__lte=batch.created_at).update(status="failed", detail=detail[:500])


def ensure_review(project, store, tree, revision, *, draft=False, retry=False, playing=False):
    if project.suspended:
        raise ScanIssue("This game is suspended.", "disabled")
    review = review_for(project, tree, revision, draft=draft)
    if review.disabled:
        raise ScanIssue("A moderator disabled this revision. Choose a different checkpoint.", "disabled")
    if review.origins and not review.origins_approved:
        raise ScanIssue("External services await moderator approval for this revision.", "pending")
    current_engine = ScanBatch.objects.exclude(engine="").order_by("-started_at").values_list("engine", flat=True).first()
    if settings.SCAN_MODE == "inline" and not playing and review.engine:
        from .checks import scanner_version
        current_engine = scanner_version()
    rules = build_rules(store, tree, review.runtime_version)
    has_browser = review.browser_checked or settings.BROWSER_CHECK_MODE == "development"
    current = review.browser_policy == CHECK_POLICY and review.rules == rules and has_browser and (not current_engine or review.engine == current_engine)
    # A previously approved release keeps its sealed bytes during a signature
    # refresh. A positive detection clears file_count before the build can retry.
    if has_browser and playing and review.status in {"pending", "failed"} and review.file_count and review.rules == rules:
        return review
    if review.status == "approved" and (current or has_browser and playing and review.rules == rules):
        return review
    # Pinned checkpoints follow the same rule. Their bytes are sealed and were approved
    # under today's inspection policy; only the scanner's signatures have moved on. They
    # keep serving, and are queued for a refresh once the approval is a week old, the
    # cadence published releases use. Without this, every signature update took pinned
    # links and embeds offline and spent inspection budget on the first visitor.
    if (settings.SCAN_MODE != "inline" and not draft and not retry and has_browser and review.file_count
            and review.rules == rules and review.browser_policy == CHECK_POLICY
            and review.status in {"approved", "pending", "failed"}):
        if review.status == "approved" and review.checked_at < timezone.now() - RESCAN_AFTER:
            # The hourly maintenance run dispatches pending reviews, so play never waits on it.
            BuildReview.objects.filter(pk=review.pk, status="approved").update(
                status="pending", detail="", checked_at=timezone.now())
        return review
    if review.status == "flagged" and review.browser_policy == CHECK_POLICY and review.rules == rules and (not current_engine or review.engine == current_engine):
        raise ScanIssue(review.detail, "flagged")
    if review.status == "failed" and not retry:
        raise ScanIssue(review.detail or "Inspection failed. Ask the owner to retry the check.")
    if settings.SCAN_MODE == "inline":
        try:
            return inspect_build(review, store)
        except ScanIssue as exc:
            BuildReview.objects.filter(pk=review.pk).update(status=exc.status, detail=str(exc)[:500])
            raise
    if review.status != "pending":
        BuildReview.objects.filter(pk=review.pk).update(status="pending", detail="")
    if settings.PLATFORM_SERVICE:
        if transaction.get_connection().in_atomic_block:
            transaction.on_commit(lambda: dispatch(retry=retry), robust=True)
        else:
            dispatch(retry=retry)
    elif not settings.DEBUG:
        from .notify import notify_platform
        notify_platform(review.pk)
    raise ScanIssue(PENDING, "pending")


def revision_status(project, sha, *, retry=False):
    store = PostgresObjectStore(project.pk)
    try:
        result = ensure_review(project, store, store[sha.encode()].tree, sha, retry=retry)
        return {"status": "approved", "detail": result.detail}
    except ScanIssue as exc:
        return {"status": exc.status, "detail": str(exc)}


def queue_revision(project, sha):
    """Freeze author-supplied inputs in the transaction that creates the checkpoint."""
    from workspace.service import WorkspaceError
    if BuildReview.objects.filter(project=project, revision=sha).exists():
        return
    from dulwich.objects import Commit
    store = PostgresObjectStore(project.pk)
    commit = store[sha.encode()]
    if not isinstance(commit, Commit):
        raise WorkspaceError("A game branch must point to a Git commit.")
    try:
        review_for(project, commit.tree, sha)
    except ScanIssue as issue:
        raise WorkspaceError(str(issue)) from issue
    if settings.SCAN_MODE == "workflow":
        transaction.on_commit(lambda: revision_status(project, sha), robust=True)
