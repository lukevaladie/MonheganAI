"""The game host can wake the dispatcher without holding a Render credential."""
from urllib.error import URLError
from urllib.request import Request, urlopen
from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .checks import ScanIssue
from .models import BuildReview

SALT = "game-host-inspection"


def notify_platform(review_id):
    if not cache.add(f"wake-inspection-{review_id}", True, 10):
        return
    try:
        request = Request(settings.PLATFORM_ORIGIN + "/api/inspection-wake",
                          data=signing.dumps(review_id, salt=SALT).encode("ascii"), method="POST")
        with urlopen(request, timeout=8):
            pass
    except (OSError, URLError) as exc:
        raise ScanIssue("Could not start the inspection. Refresh the game info page or ask the creator to retry.") from exc


@csrf_exempt
@require_POST
def wake(request):
    from .jobs import dispatch
    try:
        review_id = signing.loads(request.read(1024).decode("ascii"), salt=SALT, max_age=60)
    except (UnicodeError, signing.BadSignature):
        return HttpResponse(status=403)
    if BuildReview.objects.filter(pk=review_id, status="pending", disabled=False).exists():
        try:
            dispatch()
        except ScanIssue as exc:
            return HttpResponse(str(exc), status=503, content_type="text/plain")
    return HttpResponse(status=204)
