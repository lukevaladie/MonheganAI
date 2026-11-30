"""Bind a Windows distribution to its hosted project and save profile."""
import hashlib
import tempfile
from pathlib import Path

from django.conf import settings

from serving.addresses import checkpoint_url
from workspace.service import WorkspaceError
from . import desktop_bundle

ROOT = Path(__file__).resolve().parents[2] / "desktop"


def game_origin(value):
    try:
        return desktop_bundle.game_origin(value)
    except ValueError as exc:
        raise WorkspaceError(str(exc)) from None


def windows_archive(project, revision, source, origin):
    if not (ROOT / ".cache/windows-x64.zip").is_file():
        raise WorkspaceError("The Windows export runtime is missing. The host operator can install it with python desktop/prepare.py.")
    profile = hashlib.sha256(f"{settings.PLATFORM_ORIGIN}/{project.pk}/{project.slug}".encode()).hexdigest()[:28]
    extra = [settings.PLATFORM_ORIGIN.replace("https:", "wss:", 1)] if origin and origin == checkpoint_url(project, revision).rstrip("/") else []
    output = tempfile.TemporaryFile()
    try:
        desktop_bundle.write_windows(source, output, shell=ROOT, profile=profile, origin=origin, extra_origins=extra)
        output.seek(0)
        return output
    except BaseException:
        output.close()
        raise
