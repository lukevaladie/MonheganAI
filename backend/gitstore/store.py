"""Git storage in Postgres, behind Dulwich's object store and refs interfaces.

Dulwich does the Git work (packs, the wire protocol, merges); these classes
only swap its in-memory dictionaries for database tables.
"""

from dulwich.object_store import MemoryObjectStore
from dulwich.objects import ShaFile
from dulwich.refs import DictRefsContainer
from dulwich.repo import MemoryRepo

from .models import GitObject, GitRef

MAIN_REF = b"refs/heads/main"
EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class ObjectTooLarge(OSError):
    """Raised as an OSError because that is what Dulwich reports back to a pushing client."""


class PostgresObjectStore(MemoryObjectStore):
    def __init__(self, project_id, max_object_bytes=None, defer_quota=False):
        super().__init__()
        self.project_id = project_id
        self.max_object_bytes = max_object_bytes
        # A push adds its objects one at a time. Totalling the publisher's storage after
        # each one makes a large push quadratic, so the push checks once, at the end.
        self.defer_quota = defer_quota
        self._quota_due = False
        self._cache = {}
        self._commits_loaded = False

    def _rows(self):
        return GitObject.objects.filter(project_id=self.project_id)

    def _load(self, sha):
        sha = self._to_hexsha(sha)
        obj = self._cache.get(sha)
        if obj is None:
            row = self._rows().filter(sha=sha.decode()).values_list("type_num", "data").first()
            if row is None:
                raise KeyError(sha)
            obj = ShaFile.from_raw_string(row[0], bytes(row[1]), sha)
            self._cache[sha] = obj
        return obj

    def load(self, shas):
        """Fetch many objects in one query, for code about to read them one by one."""
        wanted = [sha for sha in {self._to_hexsha(s).decode() for s in shas} if sha.encode() not in self._cache]
        for sha, type_num, data in self._rows().filter(sha__in=wanted).values_list("sha", "type_num", "data"):
            self._cache[sha.encode()] = ShaFile.from_raw_string(type_num, bytes(data), sha.encode())

    def load_commits(self):
        """Fetch every commit of the project in one query. Commits are small; history walks need them all."""
        if self._commits_loaded:
            return
        self._commits_loaded = True
        rows = self._rows().filter(type_num=1).values_list("sha", "data")
        for sha, data in rows:
            self._cache.setdefault(sha.encode(), ShaFile.from_raw_string(1, bytes(data), sha.encode()))

    def contains_loose(self, sha):
        sha = self._to_hexsha(sha)
        return sha in self._cache or self._rows().filter(sha=sha.decode()).exists()

    def __iter__(self):
        return (sha.encode() for sha in self._rows().values_list("sha", flat=True).iterator())

    def __getitem__(self, name):
        return self._load(name).copy()

    def __delitem__(self, name):
        sha = self._to_hexsha(name)
        self._cache.pop(sha, None)
        self._rows().filter(sha=sha.decode()).delete()

    def add_object(self, obj):
        self.add_objects([(obj, None)])

    def add_objects(self, objects, progress=None):
        rows = []
        added = {}
        for obj, _path in objects:
            if obj.id in self._cache or obj.id in added:
                continue
            if self.max_object_bytes and obj.raw_length() > self.max_object_bytes:
                raise ObjectTooLarge(
                    f"a file of {obj.raw_length()} bytes is over the {self.max_object_bytes} byte limit; "
                    "upload large binaries as assets instead"
                )
            added[obj.id] = obj.copy()
            rows.append(
                GitObject(
                    project_id=self.project_id,
                    sha=obj.id.decode(),
                    type_num=obj.type_num,
                    data=obj.as_raw_string(),
                )
            )
        if rows:
            from django.db import transaction
            if self.defer_quota:
                GitObject.objects.bulk_create(rows, ignore_conflicts=True, batch_size=200)
                self._quota_due = True
            else:
                from projects.publishing import check_storage, lock_owner
                owner = self._owner()
                with transaction.atomic():
                    lock_owner(owner)
                    GitObject.objects.bulk_create(rows, ignore_conflicts=True, batch_size=200)
                    check_storage(owner)
            self._cache.update(added)

    def _owner(self):
        from projects.models import Project
        return Project.objects.values_list("created_by_id", flat=True).get(pk=self.project_id)

    def check_quota(self):
        """Apply the storage limits to everything added since the last check.

        The caller holds the transaction open, so a refusal here discards the objects.
        """
        if self._quota_due:
            from projects.publishing import check_storage
            check_storage(self._owner())
            self._quota_due = False

    def sizes(self, shas):
        """Byte sizes for many objects in one query."""
        from django.db.models.functions import Length

        rows = self._rows().filter(sha__in=list(shas)).annotate(size=Length("data"))
        return dict(rows.values_list("sha", "size"))


class PostgresRefsContainer(DictRefsContainer):
    """Refs in a table. `allow` decides whether a ref update may happen."""

    def __init__(self, project_id, allow=None):
        refs = {
            name.encode(): sha.encode()
            for name, sha in GitRef.objects.filter(project_id=project_id).values_list("name", "sha")
        }
        refs[b"HEAD"] = b"ref: " + MAIN_REF
        super().__init__(refs)
        self.project_id = project_id
        self.allow = allow
        self.updated = {}

    def _persist(self, name):
        if name == b"HEAD":
            return
        sha = self._refs.get(name)
        self.updated[name] = sha
        if sha is None:
            GitRef.objects.filter(project_id=self.project_id, name=name.decode()).delete()
        else:
            GitRef.objects.update_or_create(
                project_id=self.project_id, name=name.decode(), defaults={"sha": sha.decode()}
            )

    def _allowed(self, name, old, new):
        """Raise if the update is refused.

        Dulwich ignores a False return and tells the client the push
        succeeded; only an exception is reported back as a failure.
        """
        if self.allow is not None and not self.allow(name, old, new):
            raise PermissionError(f"{name.decode()} may not be updated this way")
        return True

    def set_symbolic_ref(self, name, other, *args, **kwargs):
        raise NotImplementedError("Symbolic refs are fixed.")

    def set_if_equals(self, name, old_ref, new_ref, *args, **kwargs):
        if not self._allowed(name, self._refs.get(name), new_ref):
            return False
        done = super().set_if_equals(name, old_ref, new_ref, *args, **kwargs)
        if not done:
            raise PermissionError("The destination changed. Fetch the new version and review the differences before retrying.")
        self._persist(name)
        return True

    def add_if_new(self, name, ref, *args, **kwargs):
        if not self._allowed(name, None, ref):
            return False
        done = super().add_if_new(name, ref, *args, **kwargs)
        if not done:
            raise PermissionError("The destination changed. Fetch the new version and review the differences before retrying.")
        self._persist(name)
        return True

    def remove_if_equals(self, name, old_ref, *args, **kwargs):
        if not self._allowed(name, self._refs.get(name), None):
            return False
        done = super().remove_if_equals(name, old_ref, *args, **kwargs)
        if not done:
            raise PermissionError("The destination changed. Fetch the new version and review the differences before retrying.")
        self._persist(name)
        return True


class PostgresRepo(MemoryRepo):
    """A bare repository whose objects and refs live in Postgres."""

    def __init__(self, project_id, allow=None, max_object_bytes=None, defer_quota=False):
        super().__init__()
        self.object_store = PostgresObjectStore(project_id, max_object_bytes, defer_quota=defer_quota)
        self.refs = PostgresRefsContainer(project_id, allow=allow)
