import uuid

from django.db import models


class Inspection(models.Model):
    """One deterministic result for exact bytes, browser file type and rule versions."""
    key = models.CharField(max_length=64, primary_key=True)
    finding = models.CharField(max_length=300, blank=True)


class SealedAsset(models.Model):
    asset = models.ForeignKey("projects.Asset", on_delete=models.CASCADE)
    digest = models.CharField(max_length=64)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset", "digest"], name="one_sealed_asset_copy")]


class BuildReview(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE)
    revision = models.CharField(max_length=80)
    tree = models.CharField(max_length=40)
    asset_ids = models.JSONField(default=list)
    engine = models.CharField(max_length=180, blank=True)
    rules = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=12, default="pending")
    detail = models.CharField(max_length=500, blank=True)
    assets = models.JSONField(default=dict)
    file_count = models.PositiveIntegerField(default=0)
    disabled = models.BooleanField(default=False)
    checked_at = models.DateTimeField(auto_now=True)
    runtime_version = models.CharField(max_length=20, default="1", db_default="1")
    origins = models.JSONField(default=list, db_default=[])
    origin_purpose = models.CharField(max_length=500, blank=True, db_default="")
    origins_approved = models.BooleanField(default=False, db_default=False)
    browser_policy = models.CharField(max_length=64, blank=True, db_default="")
    browser_checked = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "revision"], name="one_review_per_build")]


class ReleaseRecord(models.Model):
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE)
    revision = models.CharField(max_length=40)
    published_at = models.DateTimeField(auto_now_add=True)


class ScanMonth(models.Model):
    month = models.DateField(primary_key=True)
    reserved_seconds = models.PositiveIntegerField(default=0)
    browser_seconds = models.PositiveIntegerField(default=0, db_default=0)


class ScanBatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    engine = models.CharField(max_length=180, blank=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)
    # What the batch finally counted against the month, once its unused reservation was returned.
    charged_seconds = models.PositiveIntegerField(null=True, blank=True)


class PlayerNote(models.Model):
    reviewed_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE)
    revision = models.CharField(max_length=40)
    kind = models.CharField(max_length=12, choices=[("feedback", "Playtest feedback"), ("report", "Safety report")])
    body = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
