from django.db import models


class GitObject(models.Model):
    """One Git object (blob, tree, commit or tag), stored uncompressed.

    Objects are kept per project, so deleting a project deletes its history
    and nothing in one project can be read through another.
    """

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="git_objects")
    sha = models.CharField(max_length=40)
    type_num = models.PositiveSmallIntegerField()
    data = models.BinaryField()
    # Lets garbage collection leave recent, possibly unfinished work alone.
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "sha"], name="one_object_per_sha")]


class GitRef(models.Model):
    """A named pointer to a commit, such as refs/heads/main."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="git_refs")
    name = models.CharField(max_length=200)
    sha = models.CharField(max_length=40)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "name"], name="one_ref_per_name")]
