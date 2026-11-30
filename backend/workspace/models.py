import secrets
import string

from django.conf import settings
from django.db import models

KEY_ALPHABET = string.ascii_lowercase + string.digits


def _preview_key():
    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(12))


class Draft(models.Model):
    """One person's working copy of one game.

    The files are a Git tree. Edits replace `tree_sha`; saving a checkpoint
    turns the tree into a commit whose parent is `base_sha`.
    """

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="drafts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="drafts")
    # The commit this draft started from; empty in a game with no checkpoints.
    base_sha = models.CharField(max_length=40, blank=True)
    tree_sha = models.CharField(max_length=40)
    # A commit of the game merged into this draft since its last checkpoint.
    merged_sha = models.CharField(max_length=40, blank=True)
    # Files a merge left with conflict markers, to be fixed before saving.
    conflict_paths = models.JSONField(default=list, blank=True)
    # What the preview page reported while showing this draft: loads and errors.
    preview_log = models.JSONField(default=list, blank=True)
    # Makes the draft's preview address unguessable.
    preview_key = models.CharField(max_length=12, unique=True, default=_preview_key)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="one_draft_per_person")]


class Proposal(models.Model):
    """A contributor's checkpoints, offered to the game."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="proposals")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="proposals")
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    head_sha = models.CharField(max_length=40)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # The commit on the game that an accepted proposal became.
    accepted_sha = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]


class GameTransfer(models.Model):
    """One idempotent request from a local workspace, scoped to one ref."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="transfers")
    request_id = models.UUIDField()
    new_name = models.CharField(max_length=80, blank=True)
    ref = models.CharField(max_length=200)
    previous = models.CharField(max_length=40, blank=True)
    base = models.CharField(max_length=40, blank=True)
    title = models.CharField(max_length=120)
    revision = models.CharField(max_length=40, blank=True)
    receipt = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "request_id"], name="one_transfer_per_request")]
