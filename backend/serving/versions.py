"""Immutable runtime lines. Introduce a new key and directory for incompatible changes."""
from dataclasses import dataclass
from pathlib import Path
from django.conf import settings
from .checks import ScanIssue

ROOT = settings.BASE_DIR.parent
CURRENT = "1"


@dataclass(frozen=True)
class Runtime:
    sdk: Path
    directory: Path
    protocol: int

    @property
    def client(self):
        return self.directory / "node_modules/@colyseus/sdk/dist/colyseus.js"


RELEASES = {"1": Runtime(ROOT / "sdk/monhegan.js", ROOT / "runtime", 1)}


def release(review):
    return by_version(review.runtime_version)


def by_version(version):
    try:
        return RELEASES[version]
    except KeyError:
        raise ScanIssue("This checkpoint requires a runtime that is unavailable on this host.") from None
