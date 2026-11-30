import hashlib
import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

TOKEN_PREFIX = "mgn_"


class User(AbstractUser):
    email = models.EmailField()
    pending_email = models.EmailField(blank=True, db_default="")
    verified_email = models.EmailField(blank=True, db_default="")
    terms_version = models.CharField(max_length=32, blank=True, db_default="")
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    publishing_suspended = models.BooleanField(default=False, db_default=False)
    session_generation = models.PositiveIntegerField(default=0, db_default=0, editable=False)
    # The site terms shown beside the sign-up button, recorded when the account is created.
    account_terms_version = models.CharField(max_length=32, blank=True, db_default="")
    account_terms_accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(models.functions.Lower("email"), condition=~models.Q(email=""),
                                    name="unique_account_email_ci")
        ]

    @property
    def platform_admin(self):
        return self.is_active and self.is_staff and self.is_superuser

    def _get_session_auth_hash(self, secret=None):
        digest = super()._get_session_auth_hash(secret)
        # Keep existing logins valid until the operator explicitly ends access.
        return f"{self.session_generation}.{digest}" if self.session_generation else digest


def _hash(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


class AccessToken(models.Model):
    """A personal token an agent or Git client presents instead of a password.

    Only the hash is stored; the raw token is shown once, when it is created.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="access_tokens")
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    hint = models.CharField(max_length=8)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def issue(cls, user, name):
        raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
        token = cls.objects.create(user=user, name=name, token_hash=_hash(raw), hint=raw[-4:])
        return token, raw

    @classmethod
    def authenticate(cls, raw):
        """Return the active user a raw token belongs to, or None."""
        if not raw or not raw.startswith(TOKEN_PREFIX):
            return None
        token = cls.objects.select_related("user").filter(token_hash=_hash(raw)).first()
        if token is None or not token.user.is_active:
            return None
        now = timezone.now()
        if token.last_used_at is None or (now - token.last_used_at).total_seconds() > 60:
            cls.objects.filter(pk=token.pk).update(last_used_at=now)
        return token.user
