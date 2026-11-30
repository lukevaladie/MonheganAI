"""The addresses games are served from, and how a host name maps back.

    racer.<games domain>                  the published version
    racer--draft-<key>.<games domain>     one person's draft
    racer--cp-<commit>.<games domain>     a specific checkpoint or proposal

A slug never contains "--", so the first "--" separates it from the suffix.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings

SHORT_SHA = 12


@dataclass(frozen=True)
class Target:
    slug: str
    kind: str  # "published", "draft" or "checkpoint"
    value: str = ""

    @property
    def label(self):
        if self.kind == "published":
            return self.slug
        suffix = "cp" if self.kind == "checkpoint" else "draft"
        return f"{self.slug}--{suffix}-{self.value}"


def _origin(label):
    scheme = urlsplit(settings.PLATFORM_ORIGIN).scheme
    port = f":{settings.GAMES_PORT}" if settings.GAMES_PORT else ""
    if not settings.GAMES_BASE_DOMAIN:
        if settings.SINGLE_GAME_HOST and label == settings.SINGLE_GAME_SLUG:
            return f"{scheme}://{settings.SINGLE_GAME_HOST}{port}/"
        # These links keep the revision identity and can redirect once wildcard DNS is ready.
        return f"{settings.PLATFORM_ORIGIN}/waiting-for-game-host/{label}/"
    return f"{scheme}://{label}.{settings.GAMES_BASE_DOMAIN}{port}/"


def published_url(project):
    return _origin(project.slug)


def draft_url(draft):
    return _origin(f"{draft.project.slug}--draft-{draft.preview_key}")


def checkpoint_url(project, sha):
    return _origin(f"{project.slug}--cp-{sha[:SHORT_SHA]}")


def parse_host(host):
    """Return the Target a host name refers to, or None."""
    host = host.split(":")[0].lower().rstrip(".")
    if settings.SINGLE_GAME_HOST and host == settings.SINGLE_GAME_HOST:
        return Target(settings.SINGLE_GAME_SLUG, "published")
    if not settings.GAMES_BASE_DOMAIN:
        return None
    suffix = "." + settings.GAMES_BASE_DOMAIN
    if not host.endswith(suffix):
        return None
    label = host[: -len(suffix)]
    if not label or "." in label:
        return None
    slug, sep, rest = label.partition("--")
    if not sep:
        return Target(slug, "published")
    kind, _, value = rest.partition("-")
    if kind == "draft" and value:
        return Target(slug, "draft", value)
    if kind == "cp" and value:
        return Target(slug, "checkpoint", value)
    return None
