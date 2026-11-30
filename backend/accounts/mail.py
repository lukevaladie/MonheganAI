"""Transactional account mail, delivered through Resend's HTTPS API."""
import hashlib
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

log = logging.getLogger(__name__)


def send_reset_link(recipient, link):
    return send_message(recipient, "Reset your MonheganAI password",
                        f"Choose a new password for your MonheganAI account:\n\n{link}\n\n"
                        "This link expires in one hour and can be used once. "
                        "If you did not request it, you can ignore this email.")


def send_message(recipient, subject, body, *, idempotency_key=None):
    if not settings.RESEND_API_KEY:
        log.error("Transactional email unavailable: RESEND_API_KEY is missing.")
        return False
    payload = {
        "from": settings.DEFAULT_FROM_EMAIL,
        "to": [recipient],
        "subject": subject,
        "text": body,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    if idempotency_key:
        idempotency_key = f"{idempotency_key}-{hashlib.sha256(encoded).hexdigest()}"
    request = Request("https://api.resend.com/emails", data=encoded,
                      headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}",
                               **({"Idempotency-Key": idempotency_key} if idempotency_key else {}),
                               "Content-Type": "application/json", "User-Agent": "MonheganAI/1.0"})
    try:
        with urlopen(request, timeout=5):
            return True
    except (HTTPError, URLError, OSError) as exc:
        log.error("Resend email delivery failed (%s).", getattr(exc, "code", type(exc).__name__))
        return False
