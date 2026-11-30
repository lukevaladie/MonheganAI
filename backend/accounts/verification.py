from urllib.parse import urlencode
from django.conf import settings
from django.core import signing
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from config.api_auth import ResetThrottle
from .mail import send_message
from .models import User

TERMS_VERSION = "1"
# The site terms at /terms, which everyone with an account agrees to. Raise it when their meaning changes.
ACCOUNT_TERMS_VERSION = "1"
SALT = "publisher-email-v1"


@api_view(["POST"])
@throttle_classes([ResetThrottle])
@transaction.atomic
def verify_email(request):
    user = User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
    destination = user.pending_email or user.email
    if user.publishing_suspended:
        return Response({"error": "Publishing is suspended."}, status=403)
    token = request.data.get("token")
    if token:
        if not isinstance(token, str):
            return Response({"error": "Invalid verification link."}, status=400)
        try:
            identity = signing.loads(token, salt=SALT, max_age=3600)
        except signing.BadSignature:
            identity = None
        if (not isinstance(identity, list) or len(identity) != 4 or identity[0] != user.pk or
                identity[2:] != [TERMS_VERSION, user.session_generation] or (destination and identity[1] != destination)):
            return Response({"error": "Request a fresh link from the account that owns this email."}, status=400)
        if request.data.get("terms") != TERMS_VERSION:
            return Response({"error": "Accept the publisher terms to continue."}, status=400)
        user.pending_email = ""
        user.email = user.verified_email = identity[1]
        user.terms_version = TERMS_VERSION
        user.terms_accepted_at = timezone.now()
        try:
            with transaction.atomic():
                user.save(update_fields=["email", "pending_email", "verified_email", "terms_version", "terms_accepted_at"])
        except IntegrityError:
            return Response({"error": "Choose another email address."}, status=400)
        return Response({"verified": True})
    email = destination or str(request.data.get("email") or "").strip().lower()
    validate_email(email)
    token = signing.dumps([user.pk, email, TERMS_VERSION, user.session_generation], salt=SALT)
    link = settings.PLATFORM_ORIGIN + "/account#" + urlencode({"verify": token})
    if not send_message(email, "Verify your publisher email",
                        f"Open this link while signed in to verify your publishing account. It expires in one hour.\n\n{link}"):
        return Response({"error": "Email delivery is unavailable. Please try again later."}, status=503)
    return Response({"sent": True})
