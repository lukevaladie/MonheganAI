import secrets
import string

from django.conf import settings
from django.db import models
from django.db.models import Q

ID_ALPHABET = string.ascii_lowercase + string.digits


def _public_id():
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(10))


class Player(models.Model):
    """Someone playing one game: a platform account, or a guest known only to that game."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="players")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="players"
    )
    # The id games see. It says nothing about the account behind it.
    public_id = models.CharField(max_length=10, unique=True, default=_public_id)
    name = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "user"], condition=Q(user__isnull=False), name="one_player_per_account"
            )
        ]

    def describe(self):
        return {"id": self.public_id, "name": self.name, "guest": self.user_id is None}


class Environment(models.TextChoices):
    TEST = "test", "Test"  # drafts and checkpoints
    LIVE = "live", "Live"  # the published game


class StoreEntry(models.Model):
    """One JSON value a game saved, for one player or for the whole game.

    Entries are keyed to the game, not to a version of its code, so restoring
    an old checkpoint does not lose what players saved since.
    """

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="store_entries")
    environment = models.CharField(max_length=4, choices=Environment.choices)
    # Empty for a value shared by everyone in the game.
    player = models.ForeignKey(Player, null=True, blank=True, on_delete=models.CASCADE, related_name="entries")
    key = models.CharField(max_length=120)
    value = models.JSONField()
    # Bytes of JSON as received, so the store's limits can be totalled without reading the values.
    size = models.PositiveIntegerField(default=0, db_default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["project", "environment", "player", "key"],
                condition=Q(player__isnull=False),
                name="one_value_per_player_key",
            ),
            models.UniqueConstraint(
                fields=["project", "environment", "key"],
                condition=Q(player__isnull=True),
                name="one_value_per_game_key",
            ),
        ]
