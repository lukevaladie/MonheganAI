"""Everything a person or agent can do to a game's files and history.

The MCP tools, the web API and the Git endpoint all go through these
functions, so permissions and the rules for history live in one place.

How it maps to Git:

    the game            refs/heads/main, a linear list of checkpoints
    a draft             a tree that is not yet a commit (workspace.Draft)
    a checkpoint        a commit
    a contributor's     refs/heads/people/<username>, until a proposal is
    checkpoints         accepted
    accepting           a three-way merge, committed onto main as one commit
    publishing          recording which commit the stable address serves

Only owners save checkpoints straight onto main.
"""

import re
import stat
import time

import regex as timed_regex
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from dulwich.errors import NotTreeError
from dulwich.merge import Merger
from dulwich.object_store import commit_tree_changes, iter_tree_contents, tree_lookup_path
from dulwich.objects import Blob, Commit, Tree

from gitstore.models import GitObject, GitRef
from gitstore.store import EMPTY_TREE_SHA, PostgresObjectStore
from projects.models import RESERVED_SLUGS, Invite, Membership, Project, ProjectAddress, Role, validate_slug
from serving.addresses import SHORT_SHA, checkpoint_url, draft_url, published_url

from .models import Draft, Proposal

MAIN = "refs/heads/main"
FILE_MODE = 0o100644
CONFLICT_MARKER = b"<<<<<<< ours"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 2000
MAX_SEARCH_BYTES = 1024 * 1024
SEARCH_SECONDS = 2


class WorkspaceError(Exception):
    """Something to tell the person or agent, in plain words."""


# --- access ---------------------------------------------------------------


def get_project(user, slug, *, lock=False):
    projects = Project.objects.select_for_update(no_key=True) if lock else Project.objects
    project = projects.filter(slug=str(slug or "").strip().lower()).first()
    membership = project.membership_for(user) if project else None
    if membership is None:
        raise WorkspaceError(f'There is no game called "{slug}" that you can open.')
    return project, membership


def require(membership, ability, action, *, authoring=True):
    if authoring and ability in {"can_edit", "can_accept", "can_manage"}:
        from projects.publishing import require_publisher
        require_publisher(membership.user)
        if membership.project.suspended:
            raise WorkspaceError("This game is suspended.")
    if not getattr(membership, ability):
        raise WorkspaceError(f"Your role on this game ({membership.role}) cannot {action}.")


def _lock(project):
    """Serialise changes to one game's history. Call inside a transaction."""
    Project.objects.select_for_update(no_key=True).get(pk=project.pk)


# --- refs and commits -----------------------------------------------------


def read_ref(project, name):
    return GitRef.objects.filter(project=project, name=name).values_list("sha", flat=True).first() or ""


def write_ref(project, name, sha):
    if sha:
        GitRef.objects.update_or_create(project=project, name=name, defaults={"sha": sha})
    else:
        GitRef.objects.filter(project=project, name=name).delete()


def person_ref(user):
    """A member's own branch. Names Git would refuse fall back to the account's number."""
    # Sign-up only allows lowercase names, so a capital letter cannot collide with one.
    name = user.username if re.fullmatch(r"[a-z0-9][a-z0-9_-]*", user.username) else f"U{user.pk}"
    return f"refs/heads/people/{name}"


def _branch_head(project, membership):
    if not membership.can_manage:
        mine = read_ref(project, person_ref(membership.user))
        if mine:
            return mine
    return read_ref(project, MAIN)


def _tree_of(store, commit_sha):
    if not commit_sha:
        return EMPTY_TREE_SHA
    return store[commit_sha.encode()].tree.decode()


def _identity(user):
    host = urlsplit(settings.PLATFORM_ORIGIN).hostname
    return f"{user.username} <{user.username}@users.{host}>".encode()


def _commit(store, tree_sha, parents, author, message, committer=None):
    commit = Commit()
    commit.tree = tree_sha.encode()
    commit.parents = [p.encode() for p in parents if p]
    commit.author = _identity(author)
    commit.committer = _identity(committer or author)
    commit.author_time = commit.commit_time = int(time.time())
    commit.author_timezone = commit.commit_timezone = 0
    commit.encoding = b"UTF-8"
    commit.message = message.strip().encode() + b"\n"
    store.add_object(commit)
    return commit.id.decode()


def _first_parents(store, sha):
    store.load_commits()
    while sha:
        commit = store[sha.encode()]
        yield sha, commit
        sha = commit.parents[0].decode() if commit.parents else ""


def _latest_game_ancestor(store, main_head, starts):
    """The newest checkpoint of the game that any of `starts` descends from."""
    if not main_head:
        return ""
    chain = [sha for sha, _ in _first_parents(store, main_head)]
    index = {sha: i for i, sha in enumerate(chain)}
    store.load_commits()
    best, seen, queue = None, set(), [s for s in starts if s]
    while queue:
        sha = queue.pop()
        if sha in seen:
            continue
        seen.add(sha)
        if sha in index:
            best = index[sha] if best is None else min(best, index[sha])
        else:
            queue.extend(p.decode() for p in store[sha.encode()].parents)
    return "" if best is None else chain[best]


def _merge(store, base_tree, ours_tree, theirs_tree):
    """Three-way merge of trees. Returns (tree sha, conflicted paths)."""
    if ours_tree == theirs_tree or base_tree == theirs_tree:
        return ours_tree, []
    if base_tree == ours_tree:
        return theirs_tree, []
    if base_tree == EMPTY_TREE_SHA:
        store.add_object(Tree())
    merger = Merger(store)
    tree, conflicts = merger.merge_trees(
        store[base_tree.encode()], store[ours_tree.encode()], store[theirs_tree.encode()]
    )
    store.add_object(tree)
    return tree.id.decode(), sorted(p.decode("utf-8", "replace") for p in conflicts)


def resolve_checkpoint(project, text):
    """Find a commit from a full or shortened id."""
    text = (text or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{7,40}", text):
        raise WorkspaceError(f'"{text}" is not a checkpoint id. Use an id from list_checkpoints.')
    shas = list(
        GitObject.objects.filter(project=project, type_num=Commit.type_num, sha__startswith=text).values_list(
            "sha", flat=True
        )[:2]
    )
    if len(shas) != 1:
        problem = "No checkpoint" if not shas else "More than one checkpoint"
        raise WorkspaceError(f'{problem} matches "{text}".')
    return shas[0]


# --- drafts ---------------------------------------------------------------


def _open_draft(project, membership):
    """The member's draft, locked for this transaction, with its object store."""
    # Draft reads can fast-forward a tree and charge storage. Use the same lock order as writers.
    _lock(project)
    from projects.publishing import lock_owner
    lock_owner(project.created_by_id)
    store = PostgresObjectStore(project.id)
    draft = Draft.objects.select_for_update().filter(project=project, user=membership.user).first()
    head = _branch_head(project, membership)  # read after the lock, so it cannot be stale
    if draft is None:
        store.add_object(Tree())
        draft, _ = Draft.objects.get_or_create(
            project=project,
            user=membership.user,
            defaults={"base_sha": head, "tree_sha": _tree_of(store, head)},
        )
    elif (
        head != draft.base_sha
        and not draft.merged_sha
        and draft.tree_sha == _tree_of(store, draft.base_sha)
        # Checkpoints of their own that are not in the game yet are work, not an untouched draft.
        and not (draft.base_sha and draft.base_sha == read_ref(project, person_ref(membership.user)))
    ):
        # A draft nobody has touched follows the branch it belongs to.
        draft.base_sha, draft.tree_sha, draft.conflict_paths = head, _tree_of(store, head), []
        draft.save()
    return draft, store


def _editable_draft(user, slug, action, *, writing=False):
    project, membership = get_project(user, slug, lock=writing)
    require(membership, "can_edit", action, authoring=writing)
    if writing:
        from projects.publishing import consume
        consume(project.created_by_id, "uploads", settings.PUBLISHER_DAILY_UPLOADS)
    draft, store = _open_draft(project, membership)
    return project, membership, draft, store


def clean_path(path):
    path = (path or "").strip()
    while path.startswith("./"):
        path = path[2:]
    path = path.lstrip("/")
    parts = path.split("/")
    bad = (
        not path
        or len(path) > 300
        or "\\" in path
        or "\0" in path
        or any(part in ("", ".", "..", ".git") for part in parts)
    )
    if bad:
        raise WorkspaceError(f'"{path}" is not a usable file path. Use a relative path such as js/game.js.')
    return path


def _lookup(store, tree_sha, path):
    """The blob at a path, or None."""
    try:
        _mode, sha = tree_lookup_path(store.__getitem__, tree_sha.encode(), path.encode())
        obj = store[sha]
    except (KeyError, NotTreeError):
        return None
    return obj if isinstance(obj, Blob) else None


def _refuse_folder(store, tree_sha, path):
    try:
        _mode, sha = tree_lookup_path(store.__getitem__, tree_sha.encode(), path.encode())
    except (KeyError, NotTreeError):
        return
    if isinstance(store[sha], Tree):
        raise WorkspaceError(f"{path} is a folder. Choose a file path inside it.")


def _entries(store, tree_sha, prefix=""):
    entries = iter_tree_contents(store, tree_sha.encode())
    if prefix:
        start = prefix.rstrip("/").encode() + b"/"
        return [e for e in entries if e.path.startswith(start) or e.path == start[:-1]]
    return list(entries)


def _apply(store, draft, changes):
    try:
        tree = commit_tree_changes(store, draft.tree_sha.encode(), changes)
    except (KeyError, NotTreeError, AttributeError, AssertionError) as exc:
        raise WorkspaceError("That path runs through something that is a file, not a folder.") from exc
    draft.tree_sha = tree.decode() if isinstance(tree, bytes) else tree.id.decode()
    draft.save(update_fields=["tree_sha", "updated_at"])


def _text(blob, path):
    if b"\0" in blob.data[:8000]:
        raise WorkspaceError(f"{path} is a binary file ({len(blob.data)} bytes), so it cannot be shown as text.")
    return blob.data.decode("utf-8", errors="replace")


def _new_blob(store, path, content):
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise WorkspaceError(f"{path} would be {len(data)} bytes; the limit for a file is {MAX_FILE_BYTES}.")
    blob = Blob.from_string(data)
    store.add_object(blob)
    return blob


@transaction.atomic
def list_files(user, slug, path=""):
    _project, _m, draft, store = _editable_draft(user, slug, "read the source")
    prefix = clean_path(path) if path and path.strip("/. ") else ""
    entries = _entries(store, draft.tree_sha, prefix)
    sizes = store.sizes(e.sha.decode() for e in entries)
    return [{"path": e.path.decode("utf-8", "replace"), "bytes": sizes.get(e.sha.decode(), 0)} for e in entries]


@transaction.atomic
def read_file(user, slug, path, start_line=None, end_line=None):
    _project, _m, draft, store = _editable_draft(user, slug, "read the source")
    path = clean_path(path)
    blob = _lookup(store, draft.tree_sha, path)
    if blob is None:
        raise WorkspaceError(f"There is no file at {path}. Use list_files to see what exists.")
    lines = _text(blob, path).splitlines(keepends=True)
    total = len(lines)
    start = max(1, start_line or 1)
    end = min(total, end_line or total)
    return {
        "path": path,
        "start_line": start,
        "end_line": end,
        "total_lines": total,
        "text": "".join(lines[start - 1 : end]),
    }


@transaction.atomic
def search_files(user, slug, query, regex=False, path="", limit=100):
    _project, _m, draft, store = _editable_draft(user, slug, "read the source")
    if not query:
        raise WorkspaceError("Give some text to search for.")
    if len(query) > 300:
        raise WorkspaceError("That search is too long.")
    try:
        pattern = timed_regex.compile(query if regex else timed_regex.escape(query))
    except timed_regex.error as exc:
        raise WorkspaceError(f"That is not a valid regular expression: {exc}") from exc
    deadline = time.monotonic() + SEARCH_SECONDS
    prefix = clean_path(path) if path and path.strip("/. ") else ""
    matches = []
    entries = _entries(store, draft.tree_sha, prefix)
    store.load(e.sha for e in entries)
    for entry in entries:
        data = store[entry.sha].data
        if len(data) > MAX_SEARCH_BYTES or b"\0" in data[:8000]:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            remaining = deadline - time.monotonic()
            try:
                found = remaining > 0 and pattern.search(line, timeout=min(remaining, 0.25))
            except TimeoutError:
                found, remaining = False, 0
            if remaining <= 0:
                raise WorkspaceError("That search took too long. Use a simpler pattern or search under one folder.")
            if found:
                matches.append({"path": entry.path.decode("utf-8", "replace"), "line": number, "text": line.strip()[:300]})
                if len(matches) >= limit:
                    return matches
    return matches


@transaction.atomic
def write_file(user, slug, path, content):
    _project, _m, draft, store = _editable_draft(user, slug, "edit files", writing=True)
    path = clean_path(path)
    _refuse_folder(store, draft.tree_sha, path)
    existed = _lookup(store, draft.tree_sha, path) is not None
    if not existed and len(_entries(store, draft.tree_sha)) >= MAX_FILES:
        raise WorkspaceError(f"A game can hold at most {MAX_FILES} files.")
    blob = _new_blob(store, path, content)
    _apply(store, draft, [(path.encode(), FILE_MODE, blob.id)])
    return {"path": path, "created": not existed, "bytes": len(blob.data)}


@transaction.atomic
def edit_file(user, slug, path, old_text, new_text, replace_all=False):
    _project, _m, draft, store = _editable_draft(user, slug, "edit files", writing=True)
    path = clean_path(path)
    blob = _lookup(store, draft.tree_sha, path)
    if blob is None:
        raise WorkspaceError(f"There is no file at {path}. Use write_file to create it.")
    if not old_text:
        raise WorkspaceError("old_text is empty. Give the exact text to replace.")
    text = _text(blob, path)
    count = text.count(old_text)
    if count == 0:
        raise WorkspaceError(
            f"old_text was not found in {path}. It must match the file exactly, including spaces and line breaks."
        )
    if count > 1 and not replace_all:
        raise WorkspaceError(
            f"old_text appears {count} times in {path}. Include more surrounding text, or set replace_all."
        )
    new_blob = _new_blob(store, path, text.replace(old_text, new_text))
    _apply(store, draft, [(path.encode(), FILE_MODE, new_blob.id)])
    return {"path": path, "replacements": count}


@transaction.atomic
def delete_file(user, slug, path):
    _project, _m, draft, store = _editable_draft(user, slug, "edit files", writing=True)
    path = clean_path(path)
    if _lookup(store, draft.tree_sha, path) is None:
        raise WorkspaceError(f"There is no file at {path}.")
    _apply(store, draft, [(path.encode(), None, None)])
    return {"path": path}


@transaction.atomic
def move_file(user, slug, from_path, to_path):
    _project, _m, draft, store = _editable_draft(user, slug, "edit files", writing=True)
    from_path, to_path = clean_path(from_path), clean_path(to_path)
    blob = _lookup(store, draft.tree_sha, from_path)
    if blob is None:
        raise WorkspaceError(f"There is no file at {from_path}.")
    _refuse_folder(store, draft.tree_sha, to_path)
    if _lookup(store, draft.tree_sha, to_path) is not None:
        raise WorkspaceError(f"There is already a file at {to_path}. Delete it first if you mean to replace it.")
    _apply(store, draft, [(from_path.encode(), None, None)])
    _apply(store, draft, [(to_path.encode(), FILE_MODE, blob.id)])
    return {"from": from_path, "to": to_path}


# --- checkpoints ----------------------------------------------------------


def _unresolved(store, draft):
    paths = []
    for path in draft.conflict_paths:
        blob = _lookup(store, draft.tree_sha, path)
        if blob is not None and CONFLICT_MARKER in blob.data:
            paths.append(path)
    return paths


def _fold_in_game(store, draft, main_head):
    """Merge the game's newest checkpoint into a draft. Returns conflicted paths."""
    base = _latest_game_ancestor(store, main_head, [draft.base_sha, draft.merged_sha])
    if base == main_head:
        return _unresolved(store, draft)
    earlier = _unresolved(store, draft)
    draft.tree_sha, conflicts = _merge(store, _tree_of(store, base), draft.tree_sha, _tree_of(store, main_head))
    # A file left unresolved by an earlier merge stays on the list until its markers are gone.
    draft.conflict_paths = sorted(set(conflicts) | set(earlier))
    return draft.conflict_paths


def _conflict_report(store, tree_sha, paths, ours, theirs):
    files = []
    for path in paths:
        blob = _lookup(store, tree_sha, path)
        if blob is not None and CONFLICT_MARKER in blob.data and len(blob.data) <= MAX_FILE_BYTES:
            files.append({"path": path, "kind": "both changed", "text": blob.data.decode("utf-8", errors="replace")})
        else:
            files.append({"path": path, "kind": "changed on one side and removed or replaced on the other"})
    return {"files": files, "ours": ours, "theirs": theirs}


def _checkpoint_summary(project, sha, commit):
    author = commit.author.decode("utf-8", errors="replace").split(" <")[0]
    return {
        "id": sha[:SHORT_SHA],
        "revision": sha,
        "info_url": f"{settings.PLATFORM_ORIGIN}/arcade/{project.slug}?revision={sha}",
        "message": commit.message.decode("utf-8", errors="replace").strip().split("\n")[0],
        "author": author,
        "saved_at": commit.commit_time,
        "url": checkpoint_url(project, sha),
        "published": sha == project.published_sha,
    }


@transaction.atomic
def save_checkpoint(user, slug, message):
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_edit", "save checkpoints")
    message = (message or "").strip()
    if not message:
        raise WorkspaceError("Give the checkpoint a short message saying what changed.")
    draft, store = _open_draft(project, membership)

    unresolved = _unresolved(store, draft)
    if unresolved:
        raise WorkspaceError(
            "These files still contain conflict markers (<<<<<<< ours ... >>>>>>> theirs). "
            "Edit them into their final form, then save again: " + ", ".join(unresolved)
        )

    merged_game = False
    if membership.can_manage:
        ref, head = MAIN, read_ref(project, MAIN)
        if head != draft.base_sha:
            conflicts = _fold_in_game(store, draft, head)
            draft.base_sha, draft.merged_sha = head, ""
            draft.save()
            merged_game = True
            if conflicts:
                return {
                    "saved": False,
                    "conflicts": _conflict_report(
                        store, draft.tree_sha, conflicts, ours="your draft", theirs="the game as it is now"
                    ),
                }
        parents = [head]
    else:
        ref = person_ref(user)
        head = read_ref(project, ref) or draft.base_sha
        parents = [head, draft.merged_sha]

    if draft.tree_sha == _tree_of(store, head) and not draft.merged_sha and not merged_game:
        raise WorkspaceError("Nothing has changed since the last checkpoint.")

    sha = _commit(store, draft.tree_sha, parents, user, message)
    write_ref(project, ref, sha)
    from serving.jobs import queue_revision
    queue_revision(project, sha)
    if ref == MAIN:
        write_ref(project, person_ref(user), "")  # a branch from before they could accept is now in the game
    draft.base_sha, draft.merged_sha, draft.conflict_paths = sha, "", []
    draft.save()
    return {
        "saved": True,
        "checkpoint": _checkpoint_summary(project, sha, store[sha.encode()]),
        "in_game": membership.can_manage,
        "merged_newer_game": merged_game,
    }


@transaction.atomic
def list_checkpoints(user, slug, limit=30):
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "see the history")
    store = PostgresObjectStore(project.id)
    main_head = read_ref(project, MAIN)
    game = [(sha, commit) for sha, commit in _first_parents(store, main_head)]
    in_game = {sha for sha, _ in game}
    items = []
    mine = read_ref(project, person_ref(user))
    for sha, commit in _first_parents(store, mine):
        if sha in in_game:
            break
        items.append({**_checkpoint_summary(project, sha, commit), "where": "yours, not in the game yet"})
    for sha, commit in game:
        items.append({**_checkpoint_summary(project, sha, commit), "where": "game"})
    return items[: max(1, limit)]


@transaction.atomic
def restore_checkpoint(user, slug, checkpoint):
    project, _m, draft, store = _editable_draft(user, slug, "restore checkpoints", writing=True)
    sha = resolve_checkpoint(project, checkpoint)
    draft.tree_sha, draft.conflict_paths = _tree_of(store, sha), []
    draft.save()
    return {"restored": sha[:SHORT_SHA], "preview_url": draft_url(draft)}


@transaction.atomic
def sync_draft(user, slug):
    """Bring the game's newest checkpoint into the member's draft."""
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_edit", "edit files")
    draft, store = _open_draft(project, membership)
    main_head = read_ref(project, MAIN)
    before = draft.tree_sha
    conflicts = _fold_in_game(store, draft, main_head)
    if membership.can_manage:
        draft.base_sha, draft.merged_sha = main_head, ""
    elif _latest_game_ancestor(store, main_head, [draft.base_sha]) != main_head:
        draft.merged_sha = main_head
    draft.save()
    result = {"changed": draft.tree_sha != before, "preview_url": draft_url(draft)}
    if conflicts:
        result["conflicts"] = _conflict_report(
            store, draft.tree_sha, conflicts, ours="your draft", theirs="the game as it is now"
        )
    return result


@transaction.atomic
def preview_url(user, slug, checkpoint=None):
    project, membership = get_project(user, slug)
    if checkpoint:
        require(membership, "can_see_source", "open checkpoints")
        return checkpoint_url(project, resolve_checkpoint(project, checkpoint))
    require(membership, "can_edit", "have a draft", authoring=False)
    draft, _store = _open_draft(project, membership)
    return draft_url(draft)


# --- what changed -----------------------------------------------------------

MAX_DIFF_CHARS = 20_000
MAX_DIFFED_BYTES = 200_000


def _unified(store, old_sha, new_sha):
    """A unified diff of two blobs, or None for binary or very large files."""
    import difflib

    texts = []
    for sha in (old_sha, new_sha):
        data = store[sha].data if sha else b""
        if b"\0" in data[:8000] or len(data) > MAX_DIFFED_BYTES:
            return None
        texts.append(data.decode("utf-8", "replace").splitlines())
    lines = list(difflib.unified_diff(texts[0], texts[1], lineterm="", n=3))[2:]
    text = "\n".join(lines)
    return text if len(text) <= MAX_DIFF_CHARS else text[:MAX_DIFF_CHARS] + "\n… (cut short)"


def _changes(store, old_tree, new_tree, with_diff=True):
    """The files that differ between two trees: added, changed or deleted."""
    old = {e.path: e.sha for e in iter_tree_contents(store, old_tree.encode())}
    new = {e.path: e.sha for e in iter_tree_contents(store, new_tree.encode())}
    differing = [path for path in sorted(set(old) | set(new)) if old.get(path) != new.get(path)]
    store.load([sha for path in differing for sha in (old.get(path), new.get(path)) if sha])
    changes = []
    for path in differing:
        before, after = old.get(path), new.get(path)
        change = {
            "path": path.decode("utf-8", "replace"),
            "status": "added" if before is None else "deleted" if after is None else "changed",
        }
        if with_diff:
            change["diff"] = _unified(store, before, after)
        changes.append(change)
    return changes


@transaction.atomic
def draft_changes(user, slug, with_diff=True):
    """What the member's draft changes since its last checkpoint."""
    _project, _m, draft, store = _editable_draft(user, slug, "have a draft")
    store.add_object(Tree())
    return _changes(store, _tree_of(store, draft.base_sha), draft.tree_sha, with_diff)


def proposal_changes(user, slug, proposal_id, revision=None, since=None):
    """What a proposal changes, against the checkpoint of the game it started from."""
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "see proposals")
    proposal = Proposal.objects.filter(project=project, pk=proposal_id).first()
    if proposal is None:
        raise WorkspaceError(f"There is no proposal {proposal_id} on this game.")
    store = PostgresObjectStore(project.id)
    store.add_object(Tree())
    if revision:
        sha = resolve_checkpoint(project, revision)
        base = resolve_checkpoint(project, since) if since else _latest_game_ancestor(store, read_ref(project, MAIN), [sha])
        return _changes(store, _tree_of(store, base), _tree_of(store, sha))
    if proposal.accepted_sha:
        return checkpoint_changes(user, slug, proposal.accepted_sha)
    base = _latest_game_ancestor(store, read_ref(project, MAIN), [proposal.head_sha])
    return _changes(store, _tree_of(store, base), _tree_of(store, proposal.head_sha))


def checkpoint_changes(user, slug, checkpoint):
    """What one checkpoint changed from the one before it."""
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "see the history")
    store = PostgresObjectStore(project.id)
    store.add_object(Tree())
    sha = resolve_checkpoint(project, checkpoint)
    parents = store[sha.encode()].parents
    before = parents[0].decode() if parents else ""
    return _changes(store, _tree_of(store, before), _tree_of(store, sha))


# --- git push -------------------------------------------------------------


def _extends(store, new, old):
    """Whether `old` is one of `new`'s checkpoints: on its first-parent line, not merged in from the side.

    A push whose newest commit is a merge with the game as its second parent
    would otherwise drop the game's own checkpoints out of the history.
    """
    return any(sha == old for sha, _ in _first_parents(store, new))


def push_rule(project, membership):
    """Decide which refs a member may move with git push.

    The game (main) only moves forward, and only for owners. Everyone who can edit may push their own branch.
    """
    mine = person_ref(membership.user).encode()

    def allow(name, old, new):
        if name == mine:
            return membership.can_edit
        if name == MAIN.encode():
            if not membership.can_manage or new is None:
                return False
            store = PostgresObjectStore(project.id)
            return old is None or _extends(store, new.decode(), old.decode())
        return False

    return allow


def after_push(project, membership, updated):
    """Point the pusher's draft at what they pushed to their own branch."""
    from serving.jobs import queue_revision
    for ref, sha in updated.items():
        if sha and ref.startswith(b"refs/heads/"):
            queue_revision(project, sha.decode())
    mine = person_ref(membership.user).encode()
    if mine not in updated:
        return
    store = PostgresObjectStore(project.id)
    head = (updated[mine] or b"").decode() or read_ref(project, MAIN)
    draft = Draft.objects.select_for_update().filter(project=project, user=membership.user).first()
    if draft:
        earlier = _unresolved(store, draft)
        draft.tree_sha, conflicts = _merge(store, _tree_of(store, draft.base_sha), draft.tree_sha, _tree_of(store, head))
        draft.base_sha = head
        draft.conflict_paths = sorted(set(earlier) | set(conflicts))
        draft.save()


@transaction.atomic
def preview_log(user, slug):
    """What the draft's preview page reported while showing the current version."""
    _project, _m, draft, _store = _editable_draft(user, slug, "have a draft")
    current = [e for e in draft.preview_log if e.get("version") == draft.tree_sha]
    errors = [e["text"] for e in current if e["kind"] != "load"]
    return {"opened": bool(current), "errors": list(dict.fromkeys(errors)), "preview_url": draft_url(draft)}


@transaction.atomic
def discard_changes(user, slug):
    """Throw away everything in the draft since its last checkpoint."""
    project, membership, draft, store = _editable_draft(user, slug, "edit files", writing=True)
    head = _branch_head(project, membership)
    draft.base_sha, draft.tree_sha = head, _tree_of(store, head)
    draft.merged_sha, draft.conflict_paths = "", []
    draft.save()
    return {"preview_url": draft_url(draft)}


# --- proposals ------------------------------------------------------------


def _proposal_summary(project, proposal):
    return {
        "id": proposal.pk,
        "revision": proposal.head_sha,
        "title": proposal.title,
        "description": proposal.description,
        "author": proposal.author.username,
        "status": proposal.status,
        "created_at": int(proposal.created_at.timestamp()),
        "url": checkpoint_url(project, proposal.head_sha),
    }


@transaction.atomic
def propose_change(user, slug, title, description=""):
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_edit", "propose changes")
    if membership.can_manage:
        raise WorkspaceError("Your checkpoints already go straight into the game, so there is nothing to propose.")
    title = (title or "").strip()[:120]
    if not title:
        raise WorkspaceError("Give the proposal a short title.")
    draft, store = _open_draft(project, membership)
    head = read_ref(project, person_ref(user))
    if not head:
        raise WorkspaceError("Save a checkpoint first; a proposal offers your checkpoints to the game.")
    if draft.tree_sha != _tree_of(store, head) or draft.merged_sha:
        raise WorkspaceError("Your draft has changes that are not in a checkpoint yet. Save a checkpoint, then propose.")
    if _tree_of(store, head) == _tree_of(store, read_ref(project, MAIN)):
        raise WorkspaceError("Your checkpoints do not differ from the game, so there is nothing to propose.")
    return offer_revision(project, user, head, title, description)


def offer_revision(project, user, head, title, description=""):
    """Create or advance the author's proposal while holding the project lock."""
    proposal = Proposal.objects.filter(project=project, author=user, status=Proposal.Status.OPEN).first()
    if proposal is None:
        proposal = Proposal(project=project, author=user)
    proposal.title, proposal.description, proposal.head_sha = title, (description or "").strip(), head
    proposal.save()
    return _proposal_summary(project, proposal)


@transaction.atomic
def list_proposals(user, slug, include_closed=False):
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "see proposals")
    proposals = Proposal.objects.filter(project=project).select_related("author")
    if not include_closed:
        proposals = proposals.filter(status=Proposal.Status.OPEN)
    return [_proposal_summary(project, p) for p in proposals[:50]]


def _open_proposal(project, proposal_id):
    proposal = (
        Proposal.objects.select_for_update(of=("self",))
        .select_related("author")
        .filter(project=project, pk=proposal_id)
        .first()
    )
    if proposal is None:
        raise WorkspaceError(f"There is no proposal {proposal_id} on this game.")
    if proposal.status != Proposal.Status.OPEN:
        raise WorkspaceError(f"Proposal {proposal_id} was already {proposal.status}.")
    return proposal


@transaction.atomic
def accept_proposal(user, slug, proposal_id, revision, resolutions=None):
    """Merge a proposal into the game as one new checkpoint.

    If the merge conflicts, nothing changes and the conflicting files are
    returned. Call again with `resolutions`, a mapping of path to final file
    content (or None to delete the file), covering every conflicted path.
    """
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_accept", "accept proposals")
    proposal = _open_proposal(project, proposal_id)
    store = PostgresObjectStore(project.id)
    head = read_ref(project, MAIN)
    theirs = proposal.head_sha
    if proposal.author_id == user.pk and not membership.can_manage:
        raise WorkspaceError("Another reviewer must accept your proposal.")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise WorkspaceError("Review the proposal and supply its full revision before accepting.")
    if revision != theirs:
        changes = proposal_changes(user, slug, proposal_id, theirs, since=revision)
        return {"accepted": False, "stale": True, "proposal": _proposal_summary(project, proposal), "changes": changes}
    base = _latest_game_ancestor(store, head, [theirs])
    tree, conflicts = _merge(store, _tree_of(store, base), _tree_of(store, head), _tree_of(store, theirs))

    if conflicts:
        resolved = {clean_path(path): content for path, content in (resolutions or {}).items()}
        missing = [c for c in conflicts if not any(r == c or r.startswith(c + "/") for r in resolved)]
        if missing:
            report = _conflict_report(store, tree, conflicts, ours="the game as it is now", theirs="the proposal")
            return {"accepted": False, "conflicts": report}
        if any(not any(path == c or path.startswith(c + "/") for c in conflicts) for path in resolved):
            raise WorkspaceError("Resolutions may only change conflicting files.")
        changes = []
        for path, content in resolved.items():
            if content is None:
                if _lookup(store, tree, path) is not None:
                    changes.append((path.encode(), None, None))
            else:
                changes.append((path.encode(), FILE_MODE, _new_blob(store, path, content).id))
        tree = commit_tree_changes(store, tree.encode(), changes).decode()

    author = proposal.author
    message = f"{proposal.title}\n\nProposed by {author.username}. Accepted by {user.username}."
    sha = _commit(store, tree, [head], author, message, committer=user)
    from serving.jobs import queue_revision
    queue_revision(project, sha)
    write_ref(project, MAIN, sha)
    proposal.status, proposal.accepted_sha = Proposal.Status.ACCEPTED, sha
    proposal.resolved_at, proposal.resolved_by = timezone.now(), user
    proposal.save()

    # The author starts again from the game. Work they have not proposed yet
    # is carried over into their draft.
    draft = Draft.objects.select_for_update().filter(project=project, user=author).first()
    if read_ref(project, person_ref(author)) != theirs:
        return {"accepted": True, "checkpoint": _checkpoint_summary(project, sha, store[sha.encode()])}
    if draft is not None:
        earlier = _unresolved(store, draft)
        draft.tree_sha, conflicts = _merge(store, _tree_of(store, theirs), draft.tree_sha, tree)
        draft.conflict_paths = sorted(set(conflicts) | set(earlier))
        draft.base_sha, draft.merged_sha = sha, ""
        draft.save()
    write_ref(project, person_ref(author), "")
    return {"accepted": True, "checkpoint": _checkpoint_summary(project, sha, store[sha.encode()])}


@transaction.atomic
def decline_proposal(user, slug, proposal_id):
    project, membership = get_project(user, slug, lock=True)
    proposal = _open_proposal(project, proposal_id)
    if proposal.author_id != user.pk:
        require(membership, "can_accept", "decline proposals")
    proposal.status = Proposal.Status.DECLINED
    proposal.resolved_at, proposal.resolved_by = timezone.now(), user
    proposal.save()
    return _proposal_summary(project, proposal)


# --- publishing -----------------------------------------------------------


MAX_PLAYERS = 99


def arcade_details(project, *, player_mode=None, max_players=None, how_to_play=None, cover_path=None,
                   description=None, about=None):
    """Apply owner-supplied catalog information. Omitted fields keep their value.

    max_players of 0 or an empty string clears the count, so the page shows the mode's name.
    """
    from projects.models import PlayerMode

    fields = {}
    if player_mode is not None:
        if player_mode not in ("", *PlayerMode.values):
            raise WorkspaceError("Choose singleplayer, multiplayer or both, or leave the player mode unspecified.")
        fields["player_mode"] = player_mode
    if max_players is not None:
        if isinstance(max_players, bool) or not str(max_players).strip().isdigit() and str(max_players).strip() != "":
            raise WorkspaceError(f"Give the most players as a whole number from 2 to {MAX_PLAYERS}, or 0 to clear it.")
        count = int(str(max_players).strip() or 0)
        if count and not 2 <= count <= MAX_PLAYERS:
            raise WorkspaceError(f"Give the most players as a whole number from 2 to {MAX_PLAYERS}, or 0 to clear it.")
        fields["max_players"] = count or None
    mode = fields.get("player_mode", project.player_mode)
    if fields.get("max_players") and mode not in (PlayerMode.MULTIPLAYER, PlayerMode.BOTH):
        raise WorkspaceError("Choose multiplayer or both before giving the most players.")
    if "player_mode" in fields and mode not in (PlayerMode.MULTIPLAYER, PlayerMode.BOTH) and project.max_players:
        fields.setdefault("max_players", None)  # a count has no meaning for a singleplayer game
    for key, value in (("how_to_play", how_to_play), ("description", description)):
        if value is not None:
            if not isinstance(value, str) or len(value.strip()) > 280:
                raise WorkspaceError("Keep the description and controls to 280 characters each.")
            fields[key] = value.strip()
    if about is not None:
        if not isinstance(about, str) or len(about.strip()) > 4000:
            raise WorkspaceError("Keep the game story to 4,000 characters.")
        fields["about"] = about.strip()
    if cover_path is not None:
        if not isinstance(cover_path, str):
            raise WorkspaceError("Use a game-relative path for the cover image.")
        path = cover_path.strip().removeprefix("/")
        if path:
            if (not re.fullmatch(r"[\w./ -]+\.(png|jpe?g|webp|avif|gif)", path, re.I)
                    or any(part in ("", ".", "..") for part in path.split("/"))
                    or path.startswith("_platform/") or len(path) > 300):
                raise WorkspaceError("Choose a PNG, JPEG, WebP, AVIF or GIF path inside this game.")
        fields["cover_path"] = path
    for key, value in fields.items():
        setattr(project, key, value)
    return list(fields)


def publish_version(user, slug, checkpoint=None, listed=None, **catalog):
    from serving.jobs import revision_status
    project, membership = get_project(user, slug)
    require(membership, "can_manage", "publish")
    sha = resolve_checkpoint(project, checkpoint) if checkpoint else read_ref(project, MAIN)
    if not sha:
        raise WorkspaceError("This game has no checkpoints yet. Save one, then publish it.")
    result = revision_status(project, sha, retry=True)
    if result["status"] != "approved":
        raise WorkspaceError(result["detail"])
    return _publish_reviewed(user, slug, sha, listed, catalog)


@transaction.atomic
def _publish_reviewed(user, slug, checkpoint, listed, catalog):
    from serving.models import BuildReview
    project, membership = get_project(user, slug, lock=True)
    if not BuildReview.objects.select_for_update().filter(project=project, revision=checkpoint, status="approved", disabled=False).first():
        raise WorkspaceError("This revision needs a completed inspection before publication.")
    require(membership, "can_manage", "publish")
    store = PostgresObjectStore(project.id)
    main_head = read_ref(project, MAIN)
    if not main_head:
        raise WorkspaceError("This game has no checkpoints yet. Save one, then publish it.")
    sha = resolve_checkpoint(project, checkpoint) if checkpoint else main_head
    if sha not in {s for s, _ in _first_parents(store, main_head)}:
        raise WorkspaceError("Only checkpoints that are in the game can be published.")
    from serving.models import ReleaseRecord
    if project.published_sha and not ReleaseRecord.objects.filter(project=project, revision=project.published_sha).exists():
        ReleaseRecord.objects.create(project=project, revision=project.published_sha)
    ReleaseRecord.objects.create(project=project, revision=sha)
    arcade_details(project, **catalog)
    project.published_sha, project.published_at = sha, timezone.now()
    if listed is not None:
        project.listed = bool(listed) and not project.private
    project.save()
    return {"published": sha[:SHORT_SHA], "url": published_url(project), "listed_in_arcade": project.listed,
            "game_page_url": game_page_url(project)}


@transaction.atomic
def unpublish(user, slug):
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_manage", "unpublish", authoring=False)
    project.published_sha, project.published_at, project.listed = "", None, False
    project.save()


# --- assets and rooms -----------------------------------------------------

MAX_ASSET_BYTES = 25 * 1024 * 1024
MAX_ASSETS = 500


def _asset_summary(asset):
    return {
        "id": asset.public_id,
        "path": asset.path,
        "name": asset.name,
        "bytes": asset.size,
        "content_type": asset.content_type,
    }


@transaction.atomic
def create_asset_upload(user, slug, filename, size_bytes, content_type=""):
    """Register a binary file and return a link to upload it to."""
    import mimetypes

    from projects import assets
    from projects.models import Asset

    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_edit", "upload assets")
    name = re.sub(r"[^A-Za-z0-9._-]", "-", (filename or "").strip().split("/")[-1])[:100].strip(".-")
    if not name:
        raise WorkspaceError("Give the file a name, such as car.glb.")
    try:
        size = int(size_bytes)
    except (TypeError, ValueError):
        size = 0
    if not 0 < size <= MAX_ASSET_BYTES:
        raise WorkspaceError(f"Give the file's exact size in bytes. The limit is {MAX_ASSET_BYTES}.")
    if project.assets.filter(withdrawn=False).count() >= MAX_ASSETS:
        raise WorkspaceError(f"A game can hold at most {MAX_ASSETS} assets.")
    content_type = (content_type or mimetypes.guess_type(name)[0] or "application/octet-stream").strip()[:100]
    from projects.publishing import check_storage, consume
    consume(project.created_by_id, "uploads", settings.PUBLISHER_DAILY_UPLOADS)
    check_storage(project.created_by_id, size)
    asset = Asset.objects.create(project=project, name=name, content_type=content_type, size=size, uploaded_by=user)
    return {**_asset_summary(asset), "upload_url": assets.upload_url(asset)}


@transaction.atomic
def delete_asset(user, slug, asset_id):
    from projects import assets

    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_manage", "delete assets")
    asset = project.assets.filter(public_id=asset_id, withdrawn=False).first()
    if asset is None:
        raise WorkspaceError("There is no such asset on this game.")
    assets.delete(asset)
    # Approved revisions retain the inspected snapshot; new revisions omit this upload.
    asset.withdrawn = True
    asset.save(update_fields=["withdrawn"])


@transaction.atomic
def delete_project(user, slug):
    """Remove a game with its history, drafts, saved data and assets."""
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_manage", "delete the game", authoring=False)
    remove_project_files_and_data(project)


def remove_project_files_and_data(project):
    from projects import assets

    ProjectAddress.objects.get_or_create(slug=project.slug)
    for asset in project.assets.all():
        assets.delete_snapshots(asset)
        assets.delete(asset)
    project.delete()


def list_assets(user, slug):
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "see the assets")
    return [_asset_summary(asset) for asset in project.assets.filter(withdrawn=False)]


def create_room(user, slug, checkpoint=None):
    """A link that puts everyone who opens it in the same room of the same version."""
    import secrets

    project, membership = get_project(user, slug)
    if checkpoint:
        require(membership, "can_see_source", "open checkpoints")
        base = checkpoint_url(project, resolve_checkpoint(project, checkpoint))
    elif project.published_sha:
        base = published_url(project)
    else:
        require(membership, "can_see_source", "open checkpoints")
        head = read_ref(project, MAIN)
        if not head:
            raise WorkspaceError("This game has no checkpoints yet. Save one, then start a room.")
        base = checkpoint_url(project, head)
    room = secrets.token_hex(4)
    return {"room": room, "url": f"{base}?room={room}"}


# --- projects -------------------------------------------------------------


def _free_slug(name):
    base = re.sub(r"[^a-z0-9]+", "-", slugify(name).lower())[:26].strip("-") or "game"
    slug, n = base, 1
    while True:
        if slug not in RESERVED_SLUGS and not Project.objects.filter(slug=slug).exists():
            _, reserved = ProjectAddress.objects.get_or_create(slug=slug)
            if reserved:
                return slug
        n += 1
        slug = f"{base[:29 - len(str(n))].rstrip('-')}-{n}"


def git_url(project):
    return f"{settings.PLATFORM_ORIGIN}/git/{project.slug}.git"


def game_page_url(project):
    if project.published_sha and not project.private:
        return f"{settings.PLATFORM_ORIGIN}/arcade/{project.slug}"
    return None


def project_summary(project, membership):
    summary = {
        "slug": project.slug,
        "private": project.private,
        "allow_forks": project.allow_forks,
        "service_purpose": project.service_purpose,
        "feedback_enabled": project.feedback_enabled,
        "service_origins": project.service_origins,
        "service_purpose": project.service_purpose,
        "fork_credit": project.fork_credit,
        "name": project.name,
        "description": project.description,
        "player_mode": project.player_mode,
        "max_players": project.max_players,
        "how_to_play": project.how_to_play,
        "cover_path": project.cover_path,
        "role": membership.role,
        "published_url": published_url(project) if project.published_sha else None,
        "game_page_url": game_page_url(project),
        "listed_in_arcade": project.listed,
    }
    if membership.can_see_source:
        summary["git_url"] = git_url(project)
    return summary


def check_privacy(private):
    if not isinstance(private, bool):
        raise WorkspaceError("Choose true or false for private.")
    if private and settings.R2_PUBLIC_URL:
        raise WorkspaceError("Private games require private asset storage. Ask the host to disable public bucket access.")


def get_game_page(user, slug):
    project, membership = get_project(user, slug)
    return {**project_summary(project, membership), "about": project.about, "published_revision": project.published_sha or None}


def browse_source(user, slug, path=""):
    """Read a directory or file from the shared Git branch, without opening a personal draft."""
    project, membership = get_project(user, slug)
    require(membership, "can_see_source", "browse the source")
    head = read_ref(project, MAIN)
    if not head:
        return {"checkpoint": None, "entries": []}
    store = PostgresObjectStore(project.id)
    commit = store[head.encode()]
    result = {"checkpoint": _checkpoint_summary(project, head, commit)}
    mode, sha = stat.S_IFDIR, commit.tree
    if path:
        if any(part in ("", ".", "..") for part in path.split("/")):
            raise WorkspaceError("Choose a file or folder from the repository.")
        try:
            mode, sha = tree_lookup_path(store.__getitem__, commit.tree, path.encode())
        except (KeyError, NotTreeError):
            raise WorkspaceError("This path is absent from the current checkpoint.") from None
    if stat.S_ISDIR(mode):
        entries = store[sha].items()
        sizes = store.sizes(e.sha.decode() for e in entries if not stat.S_ISDIR(e.mode))
        result["entries"] = [
            {"name": e.path.decode("utf-8", "replace"), "directory": stat.S_ISDIR(e.mode), "bytes": sizes.get(e.sha.decode())}
            for e in sorted(entries, key=lambda e: (not stat.S_ISDIR(e.mode), e.path.lower()))
        ]
    elif stat.S_ISREG(mode) or stat.S_ISLNK(mode):
        size = store.sizes([sha.decode()])[sha.decode()]
        result["bytes"] = size
        if size > 128 * 1024:
            result["notice"] = "This file exceeds the 128 KiB preview limit. Clone the repository to open it locally."
        else:
            data = store[sha].data
            try:
                content = data.decode("utf-8")
            except UnicodeDecodeError:
                content = None
            if content is None or "\0" in content:
                result["notice"] = "Binary file. Clone the repository to open it locally."
            else:
                result["text"] = content
    else:
        result["notice"] = "This Git entry has no file preview."
    return result


@transaction.atomic
def update_project_settings(user, slug, changes):
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_manage", "change the game's settings")
    changed = []
    for field in ("private", "allow_forks", "feedback_enabled"):
        if field in changes:
            if not isinstance(changes[field], bool):
                raise WorkspaceError(f"Choose true or false for {field}.")
            setattr(project, field, changes[field])
            changed.append(field)
    check_privacy(project.private)
    if "service_origins" in changes:
        from serving.policy import service_origins
        try:
            project.service_origins = service_origins(changes["service_origins"])
        except ValueError as exc:
            raise WorkspaceError(str(exc)) from exc
        changed.append("service_origins")
    if "service_purpose" in changes:
        project.service_purpose = str(changes["service_purpose"]).strip()[:500]
        changed.append("service_purpose")
    if project.service_origins and not project.service_purpose and "service_origins" in changes:
        raise WorkspaceError("Describe why this game needs its external services.")
    if "name" in changes:
        project.name = str(changes["name"]).strip()[:80] or project.name
        changed.append("name")
    changed.extend(arcade_details(project, **{
        key: changes[key] for key in ("player_mode", "max_players", "how_to_play", "cover_path", "description", "about")
        if key in changes
    }))
    if project.private or "listed" in changes:
        project.listed = bool(changes.get("listed")) and bool(project.published_sha) and not project.private
        changed.append("listed")
    project.save(update_fields=changed)


@transaction.atomic
def create_project_invite(user, slug, role):
    project, membership = get_project(user, slug, lock=True)
    require(membership, "can_manage", "invite people")
    if role not in Role.values:
        raise WorkspaceError("Choose a role for the invite.")
    if role != Role.PLAYER:
        from projects.publishing import check_collaborator_space
        check_collaborator_space(project)
    invite = Invite.objects.create(project=project, role=role, created_by=user)
    return {"role": role, "url": f"{settings.PLATFORM_ORIGIN}/invite/{invite.code}"}


@transaction.atomic
def create_project(user, name, slug=None, description="", private=False):
    from django.core.exceptions import ValidationError
    from projects.publishing import require_publisher, consume
    require_publisher(user)
    consume(user.pk, "uploads", settings.PUBLISHER_DAILY_UPLOADS)
    # consume holds the creator row lock until this transaction commits.
    if Project.objects.filter(created_by=user).count() >= settings.PUBLISHER_GAMES:
        raise WorkspaceError(f"Your hosted game limit is {settings.PUBLISHER_GAMES}. "
                             "Remove a game before creating or remixing another.")
    name = str(name or "").strip()[:80]
    if not name:
        raise WorkspaceError("Give the game a name.")
    if slug:
        slug = str(slug).strip().lower()
        try:
            validate_slug(slug)
        except ValidationError as exc:
            raise WorkspaceError(f'"{slug}" cannot be a game address. {exc.messages[0]}') from exc
        if Project.objects.filter(slug=slug).exists() or not ProjectAddress.objects.get_or_create(slug=slug)[1]:
            raise WorkspaceError(f'The address "{slug}" is taken. Choose another.')
    else:
        slug = _free_slug(name)
    check_privacy(private)
    from serving import versions
    project = Project.objects.create(runtime_version=versions.CURRENT, slug=slug, name=name, description=str(description or "").strip()[:280],
                                     created_by=user, private=private)
    membership = Membership.objects.create(project=project, user=user, role=Role.OWNER)
    draft, _store = _open_draft(project, membership)
    return {**project_summary(project, membership), "preview_url": draft_url(draft)}


@transaction.atomic
def fork_project(user, slug, name):
    """Start independent history at a playable snapshot, preserving relative asset paths."""
    from botocore.exceptions import BotoCoreError, ClientError
    from projects import assets
    from projects.models import Asset

    original = Project.objects.select_for_update().filter(slug=slug).first()
    member = original.membership_for(user) if original else None
    if not original or original.suspended or not original.allow_forks or (original.private and not (member and member.can_see_source)):
        raise WorkspaceError("This game is not available to remix.")
    sha = original.published_sha or (read_ref(original, MAIN) if member and member.can_see_source else "")
    if not sha:
        raise WorkspaceError("There is no playable checkpoint available to remix.")
    source = PostgresObjectStore(original.pk)
    tree = _tree_of(source, sha)
    if _lookup(source, tree, "index.html") is None:
        raise WorkspaceError("The original needs an index.html at the root to make a playable fork.")
    from serving.models import BuildReview
    review = BuildReview.objects.filter(project=original, revision=sha).first()
    if review and (review.disabled or review.status == "flagged"):
        raise WorkspaceError("This revision is unavailable to remix.")
    if (not review or not review.file_count) and settings.SCAN_MODE == "inline":
        from serving.checks import ScanIssue
        from serving.jobs import ensure_review
        try:
            review = ensure_review(original, source, tree.encode(), sha)
        except ScanIssue as exc:
            raise WorkspaceError(str(exc)) from exc
    if (not review or not review.file_count or review.tree != tree or
            set(review.asset_ids) != set(review.assets) or
            not all(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
                    for digest in review.assets.values())):
        raise WorkspaceError("Finish the inspection for this checkpoint before remixing it.")
    created = create_project(user, name or f"{original.name} remix", private=original.private)
    game, _ = get_project(user, created["slug"])
    game.fork_credit = f"{original.name} ({original.slug}) by {original.created_by.username}, revision {sha}"
    catalog = arcade_details(game, player_mode=original.player_mode, max_players=original.max_players or 0,
                             how_to_play=original.how_to_play,
                            cover_path=original.cover_path, description=original.description, about=original.about)
    game.runtime_version = review.runtime_version
    game.service_origins = review.origins
    game.service_purpose = review.origin_purpose
    game.save(update_fields=["runtime_version", "fork_credit", "service_origins", "service_purpose", *catalog])
    store = PostgresObjectStore(game.pk)
    pending = [tree.encode()]
    while pending:
        obj = source[pending.pop()]
        store.add_object(obj)
        if isinstance(obj, Tree):
            pending.extend(e.sha for e in obj.iteritems() if e.mode != 0o160000)  # gitlinks belong to another repo
    head = _commit(store, tree, [], user, "Remixed from " + game.fork_credit)
    write_ref(game, MAIN, head)
    copied = []
    try:
        source_assets = list(original.assets.filter(public_id__in=review.assets))
        if len(source_assets) != len(review.assets):
            raise WorkspaceError("An inspected asset is missing. Restore it before remixing this checkpoint.")
        from projects.publishing import check_storage
        check_storage(user.pk, sum(asset.size for asset in source_assets))
        for asset in source_assets:
            target = Asset.objects.create(project=game, public_id=asset.public_id, name=asset.name,
                        content_type=asset.content_type, size=asset.size, uploaded_by=user)
            copied.append(target)
            assets.copy_asset(asset, target, review.assets[asset.public_id])
        from serving.jobs import queue_revision
        queue_revision(game, head)
    except (OSError, ClientError, BotoCoreError, WorkspaceError) as exc:
        for asset in copied:
            assets.delete(asset)
        if isinstance(exc, WorkspaceError):
            raise
        raise WorkspaceError("An uploaded asset could not be copied. Check the original uploads and try the remix again.") from exc
    return {"slug": game.slug, "revision": head, "url": checkpoint_url(game, head), "fork_credit": game.fork_credit}


def project_detail(user, slug):
    """Everything the game's page shows, trimmed to what the member may see."""
    project, membership = get_project(user, slug)
    detail = {
        **project_summary(project, membership),
        "about": project.about,
        "published_id": project.published_sha[:SHORT_SHA],
        "published_checkpoint_url": checkpoint_url(project, project.published_sha) if project.published_sha else None,
        "can": {
            "edit": membership.can_edit,
            "accept": membership.can_accept,
            "manage": membership.can_manage,
            "see_source": membership.can_see_source,
        },
        "members": [
            {
                "id": m.user_id,
                "username": m.user.username,
                "role": m.role,
                "can_accept_proposals": m.can_accept_proposals,
            }
            for m in project.memberships.select_related("user").order_by("created_at")
        ],
    }
    from gamedata.tokens import handoff_token

    # Added to play links so the person arrives at the game as themselves.
    if not project.private:
        detail["play_as"] = {env: handoff_token(user, project, env) for env in ("test", "live")}
    if membership.can_see_source:
        detail["main_revision"] = read_ref(project, MAIN)
        detail["assets"] = list_assets(user, slug)
        detail["checkpoints"] = list_checkpoints(user, slug, limit=50)
        detail["proposals"] = list_proposals(user, slug, include_closed=True)
    if membership.can_edit:
        detail["draft_url"] = preview_url(user, slug)
        draft = Draft.objects.get(project=project, user=user)
        log = preview_log(user, slug)
        detail["draft"] = {
            "changes": draft_changes(user, slug, with_diff=False),
            "conflicts": draft.conflict_paths,
            "opened": log["opened"],
            "errors": log["errors"],
        }
    if membership.can_manage:
        detail["invites"] = [
            {"code": i.code, "role": i.role, "url": f"{settings.PLATFORM_ORIGIN}/invite/{i.code}"}
            for i in project.invites.filter(used_at__isnull=True).order_by("-created_at")
        ]
    return detail


def list_projects(user):
    memberships = Membership.objects.filter(user=user).select_related("project").order_by("-project__created_at")
    return [project_summary(m.project, m) for m in memberships]
