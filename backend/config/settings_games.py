"""
Settings for the games service.

Same codebase and database as the platform, but the only routes are the ones
that serve game files. Game code is untrusted, so nothing that reads or sets a
platform login may be reachable here: no admin, no sessions, no auth.
"""

from .settings import *  # noqa: F401,F403
from .settings import GAMES_BASE_DOMAIN, INSTALLED_APPS, SINGLE_GAME_HOST

ROOT_URLCONF = "config.urls_games"

ALLOWED_HOSTS = ([f".{GAMES_BASE_DOMAIN}"] if GAMES_BASE_DOMAIN else []) + ([SINGLE_GAME_HOST] if SINGLE_GAME_HOST else [])

CSRF_TRUSTED_ORIGINS = []

INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "django.contrib.admin"]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

PLATFORM_SERVICE = False
