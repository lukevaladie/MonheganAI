"""Deliver persisted report IDs to the operator; keep player text in admin."""
from django.conf import settings
from django.utils import timezone
from accounts.mail import send_message
from django.db import transaction
from django.db.models import Q
from projects.models import Project
from .models import PlayerNote, BuildReview, ReleaseRecord


def disable_review(review):
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=review.project_id)
        BuildReview.objects.filter(pk=review.pk).update(disabled=True)
        if project.published_sha == review.revision:
            approved = BuildReview.objects.filter(Q(origins=[]) | Q(origins_approved=True),
                project=project, status="approved", disabled=False).values("revision")
            prior = ReleaseRecord.objects.filter(project=project, revision__in=approved).order_by("-id").first()
            project.published_sha = prior.revision if prior else ""
            project.published_at = prior.published_at if prior else None
            if not prior:
                project.listed = False
            project.save(update_fields=["published_sha", "published_at", "listed"])


def notify_report(note_id):
    note = PlayerNote.objects.filter(pk=note_id, kind="report", notified_at__isnull=True).first()
    if not note or not settings.MODERATION_EMAIL:
        return False
    url = f"{settings.PLATFORM_ORIGIN}/operator/reports/{note.pk}"
    staff_url = f"{settings.PLATFORM_ORIGIN}/admin/serving/playernote/{note.pk}/change/"
    if send_message(settings.MODERATION_EMAIL, "Player safety report",
                    f"A player submitted a safety report. Review it at {url}\nStaff moderation link: {staff_url}",
                    idempotency_key=f"player-report-{note.pk}"):
        PlayerNote.objects.filter(pk=note.pk).update(notified_at=timezone.now())
        return True
    return False
