"""Owner backup of a playable release, its source record and the project's reachable Git history."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from dulwich.objects import ShaFile
from dulwich.repo import Repo

from gitstore.models import GitObject, GitRef
from workspace.service import WorkspaceError
from .models import SourceReference


def write_history(project, sha, directory):
    # Capture the ref tips first. Concurrent pushes append immutable objects.
    refs = dict(GitRef.objects.filter(project=project).values_list("name", "sha"))
    refs["refs/tags/monhegan-checkpoint-" + sha] = sha
    bare = directory / "history.git"
    bare.mkdir()
    with Repo.init_bare(str(bare), default_branch=b"main") as repo:
        rows = GitObject.objects.filter(project=project).values_list("sha", "type_num", "data")
        for oid, kind, data in rows.iterator(chunk_size=4):
            obj = ShaFile.from_raw_string(kind, bytes(data))
            if obj.id.decode() != oid:
                raise WorkspaceError("A stored Git object failed its integrity check.")
            repo.object_store.add_object(obj)
        for name, tip in refs.items():
            repo.refs[name.encode()] = tip.encode()
    bundle = directory / "history.bundle"
    # Git packs only objects reachable from the selected refs, without a checkout.
    subprocess.run(["git", "-C", str(bare), "-c", "pack.threads=1", "-c", "pack.window=0",
                    "bundle", "create", str(bundle), "--all"], check=True, timeout=120,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return bundle


def project_archive(project, sha, release):
    source = SourceReference.objects.filter(project=project, revision=sha).values(
        "repository", "commit", "instructions").first()
    output = tempfile.TemporaryFile()
    try:
        with tempfile.TemporaryDirectory() as tmp, ZipFile(output, "w") as archive:
            try:
                history = write_history(project, sha, Path(tmp))
            except (subprocess.SubprocessError, KeyError) as error:
                raise WorkspaceError("Could not assemble the Git history. Retry the handoff.") from error
            archive.write(history, "history.bundle")
            with archive.open("game.zip", "w") as target:
                shutil.copyfileobj(release, target, 1024 * 1024)
            record = {"format": 1, "project": project.slug, "revision": sha,
                      "checkpoint_tag": "monhegan-checkpoint-" + sha, "editable_source": source}
            archive.writestr("project.json", json.dumps(record, indent=2, ensure_ascii=False) + "\n", ZIP_DEFLATED)
            archive.writestr("README.md", (
                "# Private project handoff\n\nKeep this archive with the project owner. History can include unpublished code. "
                "Distribute game.zip separately for play.\n\n"
                "1. Unzip game.zip and follow HOSTING.md to run this release. It includes the inspected assets for this checkpoint.\n"
                "2. Run `git clone history.bundle history` to restore the hosted Git project. "
                f"Run `git -C history switch --detach monhegan-checkpoint-{sha}` to inspect this exact build. "
                "Use `git clone --mirror history.bundle history.git` to retain every exported ref.\n"
                "3. Read project.json for the editable repository, commit and build instructions. "
                "Clone that repository with your own Git access and check out the recorded commit. "
                "A null editable_source means the owner had not attached an authoring project.\n\n"
                "The Git bundle contains committed branch history. Local authoring files, uncommitted drafts, "
                "historical asset snapshots, workshop accounts and hosted player saves need their own backups.\n"
            ), ZIP_DEFLATED)
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise
