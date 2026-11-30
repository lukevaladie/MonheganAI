"""Engagement from first-party receipts, grouped by the UTC date a session started."""
from datetime import UTC, datetime, time, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts.models import User
from workspace.service import WorkspaceError
from .models import PublicPlay


def engagement(request, project=None):
    period = request.GET.get("days", "30")
    if period not in ("7", "30", "90"):
        raise WorkspaceError("Choose a 7, 30 or 90 day period.")
    days = int(period)
    first = timezone.now().date() - timedelta(days=days - 1)
    start = datetime.combine(first, time.min, UTC)
    receipts = PublicPlay.objects.all()
    if project:
        receipts = receipts.filter(project=project)
    end = start + timedelta(days=days)
    period_plays = receipts.filter(started_at__gte=start, started_at__lt=end)
    measures = {"plays": Count("id"), "players": Count("browser", distinct=True),
                "seconds": Sum("active_seconds", default=0)}
    totals = period_plays.aggregate(**measures)
    daily = {first + timedelta(days=i): {"plays": 0, "players": 0, "seconds": 0, "signups": 0} for i in range(days)}
    for row in period_plays.annotate(day=TruncDate("started_at", tzinfo=UTC)).values("day").annotate(**measures):
        daily[row["day"]].update({key: row[key] for key in measures})
    if not project:
        signups = User.objects.filter(date_joined__gte=start, date_joined__lt=end).annotate(day=TruncDate("date_joined", tzinfo=UTC))
        for row in signups.values("day").annotate(count=Count("id")):
            daily[row["day"]]["signups"] = row["count"]
        totals["signups"] = sum(day["signups"] for day in daily.values())
    leaders = [] if project else list(period_plays.values("project__slug", "project__name").annotate(
        **measures).order_by("-seconds", "-plays", "project__slug")[:5])
    return {"days": days, "totals": totals, "all_plays": receipts.count(), "leaders": leaders,
            "daily": [{"date": day, **values} for day, values in daily.items()]}
