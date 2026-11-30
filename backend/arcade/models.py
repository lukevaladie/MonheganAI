from django.db import models


class PublicPlay(models.Model):
    """An anonymous started session on the published game, shared across its releases."""
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="public_plays")
    session = models.UUIDField()
    # Older receipts counted starts but recorded neither time nor browser identity.
    started_at = models.DateTimeField(null=True, db_index=True)
    browser = models.UUIDField(null=True)
    active_seconds = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "session"], name="one_public_play_per_session")]
        indexes = [models.Index(fields=["project", "started_at"], name="arcade_game_start")]
