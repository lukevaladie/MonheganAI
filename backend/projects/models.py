import re
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.signals import pre_delete
from django.dispatch import receiver

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$")
RESERVED_SLUGS = {"www", "api", "app", "admin", "static", "assets", "mcp", "git", "arcade", "platform"}


def validate_slug(slug):
    """A slug becomes a DNS label, and "--" separates it from a preview suffix."""
    if not SLUG_RE.match(slug) or "--" in slug:
        raise ValidationError(
            "Use 1 to 30 lowercase letters, digits and single hyphens, starting and ending with a letter or digit."
        )
    if slug in RESERVED_SLUGS:
        raise ValidationError(f'"{slug}" is reserved.')


class PlayerMode(models.TextChoices):
    SOLO = "solo", "Singleplayer"
    MULTIPLAYER = "multiplayer", "Multiplayer"
    BOTH = "both", "Singleplayer + Multiplayer"


class ProjectAddress(models.Model):
    """A game origin stays reserved after its project is deleted."""
    slug = models.CharField(max_length=30, primary_key=True)


class Project(models.Model):
    """One project is one game."""

    slug = models.CharField(max_length=30, unique=True, validators=[validate_slug])
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=280, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    # The commit served at the game's stable address. Empty until published.
    published_sha = models.CharField(max_length=40, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    # Whether the published game appears in the arcade.
    listed = models.BooleanField(default=False)
    player_mode = models.CharField(max_length=12, choices=PlayerMode.choices, blank=True)
    # The most people who can play together, when the publisher wants the page to show a count
    # ("1–4 players") instead of the mode's name. Empty shows the name.
    max_players = models.PositiveSmallIntegerField(null=True, blank=True)
    about = models.TextField(max_length=4000, blank=True)
    how_to_play = models.CharField(max_length=280, blank=True)
    cover_path = models.CharField(max_length=300, blank=True)
    private = models.BooleanField(default=False)
    allow_forks = models.BooleanField(default=False)
    runtime_version = models.CharField(max_length=20, default="1", db_default="1", editable=False)
    suspended = models.BooleanField(default=False, db_default=False)
    service_purpose = models.CharField(max_length=500, blank=True, db_default="")
    feedback_enabled = models.BooleanField(default=False, db_default=False)
    service_origins = models.JSONField(default=list, db_default=[], blank=True)
    # Persistent attribution survives rename or deletion of the original.
    fork_credit = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return self.slug

    def membership_for(self, user):
        if user is None or not user.is_authenticated:
            return None
        return self.memberships.filter(user=user).first()


class PublisherUsage(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    uploads = models.PositiveIntegerField(default=0)
    scans = models.PositiveIntegerField(default=0)
    traffic_bytes = models.PositiveBigIntegerField(default=0, db_default=0)
    traffic_alerted = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "day"], name="publisher_daily_usage")]


class SourceReference(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    revision = models.CharField(max_length=40)
    repository = models.URLField(max_length=500)
    commit = models.CharField(max_length=64)
    instructions = models.TextField(max_length=4000)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "revision"], name="source_per_checkpoint")]


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    EDITOR = "editor", "Editor"
    CONTRIBUTOR = "contributor", "Contributor"
    PLAYER = "player", "Player"


class Membership(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=12, choices=Role.choices)
    # For editors: whether the owner lets them accept proposals.
    can_accept_proposals = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="one_membership_per_user")]

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.pk:
            Project.objects.select_for_update(no_key=True).get(pk=self.project_id)
            previous = Membership.objects.filter(pk=self.pk).values("user_id", "project_id").first()
            if previous and (self.role != Role.OWNER or previous["user_id"] != self.user_id or
                             previous["project_id"] != self.project_id):
                Invite.objects.filter(project_id=previous["project_id"], created_by_id=previous["user_id"],
                                      used_at__isnull=True).delete()
        return super().save(*args, **kwargs)

    @property
    def can_see_source(self):
        return self.role != Role.PLAYER

    @property
    def can_edit(self):
        return self.role != Role.PLAYER

    @property
    def can_accept(self):
        return self.role == Role.OWNER or (self.role == Role.EDITOR and self.can_accept_proposals)

    @property
    def can_manage(self):
        return self.role == Role.OWNER


class PlaySession(models.Model):
    """Opaque game-side grant. Platform logout or removal from the game ends it."""
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE)
    session = models.ForeignKey("sessions.Session", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "session"], name="play_grant_per_login")]


def _invite_code():
    return secrets.token_urlsafe(12)


class Invite(models.Model):
    """A link that lets whoever opens it join a project with a given role."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="invites")
    code = models.CharField(max_length=24, unique=True, default=_invite_code)
    role = models.CharField(max_length=12, choices=Role.choices)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    used_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    used_at = models.DateTimeField(null=True, blank=True)


@receiver(pre_delete, sender=Membership)
def withdraw_member_invites(sender, instance, **kwargs):
    Invite.objects.filter(project_id=instance.project_id, created_by_id=instance.user_id, used_at=None).delete()


def _asset_id():
    return secrets.token_hex(6)


class Asset(models.Model):
    """A binary file a game uses: an image, a sound, a model.

    The bytes live in object storage, not in Git. Game code refers to an asset
    by /_assets/<id>/<name>, and that reference is what gets versioned.
    """

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="assets")
    withdrawn = models.BooleanField(default=False, db_default=False)
    public_id = models.CharField(max_length=12, default=_asset_id)
    name = models.CharField(max_length=100)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["project", "public_id"], name="asset_path_per_game")]

    @property
    def path(self):
        return f"/_assets/{self.public_id}/{self.name}"
