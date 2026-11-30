"""Refresh released builds and retry durable report notifications on a schedule."""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import F, Q
from django.utils import timezone

from accounts.mail import send_message
from serving.checks import ScanIssue
from serving.jobs import dispatch
from serving.moderation import notify_report
from serving.models import BuildReview, PlayerNote


class Command(BaseCommand):
    help = "Queue weekly release rescans and deliver moderation alerts."

    def handle(self, **options):
        now = timezone.now()
        errors = []
        active = BuildReview.objects.filter(project__suspended=False, disabled=False, revision=F("project__published_sha"))
        active.filter(status="approved", checked_at__lt=now-timedelta(days=7)).update(status="pending", checked_at=now)
        candidates = BuildReview.objects.filter(status="pending", project__suspended=False, disabled=False)
        if candidates.filter(Q(origins=[]) | Q(origins_approved=True)).exists():
            try:
                dispatch(retry=True)
            except ScanIssue as exc:
                errors.append(str(exc))

        if not settings.MODERATION_EMAIL:
            errors.append("Set MODERATION_EMAIL to a monitored operator mailbox.")
        else:
            reports = PlayerNote.objects.filter(kind="report", notified_at__isnull=True).order_by("pk")
            for pk in reports.values_list("pk", flat=True)[:100]:
                if not notify_report(pk):
                    errors.append("Safety report notification delivery failed.")
                    break
            stalled = BuildReview.objects.filter(disabled=False).filter(
                Q(status="failed") | Q(status="pending", checked_at__lt=now-timedelta(hours=2)) |
                Q(status="flagged", revision=F("project__published_sha")))
            recalled = BuildReview.objects.filter(disabled=True, status="flagged", checked_at__gte=now-timedelta(days=2))
            outstanding = (stalled | recalled).order_by("pk")
            count = outstanding.count()
            if count:
                self.stdout.write(f"Inspections needing attention: {count}")
                for review in outstanding.select_related("project")[:10]:
                    is_live = review.revision == review.project.published_sha
                    self.stdout.write(
                        f"Review {review.pk}: {review.project.slug} {review.revision[:12]} "
                        f"status={review.status} published={is_live} disabled={review.disabled}"
                    )
                delivered = send_message(settings.MODERATION_EMAIL, "Game inspections need attention",
                    f"Review outstanding inspections at {settings.PLATFORM_ORIGIN}/operator/reviews\n"
                    f"Staff moderation link: {settings.PLATFORM_ORIGIN}/admin/serving/buildreview/",
                    idempotency_key=f"inspection-alert-{now.date()}")
                if not delivered:
                    errors.append("Inspection alert delivery failed.")
            from serving.models import ScanMonth
            month = ScanMonth.objects.filter(month=now.date().replace(day=1)).first()
            used = max(month.reserved_seconds / max(settings.SCAN_MONTHLY_SECONDS, 1),
                       month.browser_seconds / max(settings.BROWSER_MONTHLY_SECONDS, 1)) if month else 0
            if used >= 0.8:
                # New revisions stop being inspected when either allowance runs out, so say so while there is time to act.
                self.stdout.write(f"Inspection allowance used this month: {used:.0%}")
                delivered = send_message(settings.MODERATION_EMAIL, "Inspection allowance is running low",
                    f"{used:.0%} of this month's inspection compute allowance is used. New revisions cannot be "
                    "inspected once it runs out. Raise SCAN_MONTHLY_SECONDS or BROWSER_MONTHLY_SECONDS, or wait for next month.",
                    idempotency_key=f"inspection-allowance-{now.date()}")
                if not delivered:
                    errors.append("Inspection allowance notification delivery failed.")
        if errors:
            raise CommandError(" ".join(errors))
