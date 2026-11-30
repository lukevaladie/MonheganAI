import hashlib
import secrets
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

TOKEN_PREFIX = "mgn_"


class HostingPlan(models.Model):
    name = models.CharField(max_length=80, unique=True)
    games = models.PositiveIntegerField("hosted games", null=True, blank=True)
    collaborators = models.PositiveIntegerField("editing collaborators per game", null=True, blank=True)
    storage_bytes = models.PositiveBigIntegerField("stored bytes", null=True, blank=True)
    daily_uploads = models.PositiveIntegerField("daily upload operations", null=True, blank=True)
    daily_scans = models.PositiveIntegerField("daily build scans", null=True, blank=True)
    monthly_scans = models.PositiveIntegerField("monthly build scans", null=True, blank=True)
    relay_rooms = models.PositiveIntegerField("simultaneous relay rooms", null=True, blank=True)
    server_matches = models.PositiveIntegerField("simultaneous server-run matches", null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


@dataclass(frozen=True)
class HostingLimits:
    games: int
    collaborators: int
    storage_bytes: int
    daily_uploads: int
    daily_scans: int
    monthly_scans: int
    relay_rooms: int
    server_matches: int

    @classmethod
    def for_creator(cls, creator):
        plan = creator.hosting_plan

        def allowance(field, default):
            value = getattr(plan, field, None)
            return default if value is None else value

        return cls(
            games=allowance("games", settings.PUBLISHER_GAMES),
            collaborators=allowance("collaborators", settings.PROJECT_COLLABORATORS),
            storage_bytes=allowance("storage_bytes", settings.PUBLISHER_STORAGE_BYTES),
            daily_uploads=allowance("daily_uploads", settings.PUBLISHER_DAILY_UPLOADS),
            daily_scans=allowance("daily_scans", settings.PUBLISHER_DAILY_SCANS),
            monthly_scans=allowance("monthly_scans", settings.PUBLISHER_MONTHLY_SCANS),
            relay_rooms=allowance("relay_rooms", settings.PUBLISHER_ROOMS),
            server_matches=allowance("server_matches", settings.PUBLISHER_ROOMS),
        )


class User(AbstractUser):
    email = models.EmailField()
    pending_email = models.EmailField(blank=True, db_default="")
    verified_email = models.EmailField(blank=True, db_default="")
    terms_version = models.CharField(max_length=32, blank=True, db_default="")
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    publishing_suspended = models.BooleanField(default=False, db_default=False)
    hosting_plan = models.ForeignKey(HostingPlan, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="creators", help_text="Leave blank to use the installation defaults.")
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
