from django.db import models


class PublicPlay(models.Model):
    """An anonymous started session on the published game, shared across its releases."""
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="public_plays")
    session = models.UUIDField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "session"], name="one_public_play_per_session")]
