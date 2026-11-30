"""
Base settings, used by the platform service.

The games service uses config.settings_games, which imports everything here
and narrows it. Configuration comes from environment variables; in local
development they are read from a .env file at the repository root.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR.parent / ".env")

DEBUG = os.environ.get("DEBUG", "").lower() in {"1", "true", "yes"}

SECRET_KEY = os.environ.get("SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("SECRET_KEY must be set when DEBUG is off.")
    SECRET_KEY = "insecure-development-only-key"

# The platform's own address, for links and allowed origins.
PLATFORM_ORIGIN = os.environ.get("PLATFORM_ORIGIN", "http://localhost:8000").rstrip("/")

# The domain used only for games; each game is served from a subdomain of it.
# Browsers resolve *.localhost to this machine, so the default works locally.
SINGLE_GAME_HOST = os.environ.get("SINGLE_GAME_HOST", "").strip(".").lower()
SINGLE_GAME_SLUG = os.environ.get("SINGLE_GAME_SLUG", "")
if bool(SINGLE_GAME_HOST) != bool(SINGLE_GAME_SLUG):
    raise ImproperlyConfigured("Set SINGLE_GAME_HOST and SINGLE_GAME_SLUG together.")
GAMES_BASE_DOMAIN = os.environ.get("GAMES_BASE_DOMAIN", "" if SINGLE_GAME_HOST else "games.localhost").strip(".").lower()

# The port games are served on, for local development only.
GAMES_PORT = os.environ.get("GAMES_PORT", "8001" if DEBUG else "")

PASSWORD_RESET_TIMEOUT = 3600
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "MonheganAI <notifications@monheganai.com>")

ALLOWED_HOSTS = [urlsplit(PLATFORM_ORIGIN).hostname]
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
if DEBUG:
    ALLOWED_HOSTS += ["localhost", "127.0.0.1"]

CSRF_TRUSTED_ORIGINS = [PLATFORM_ORIGIN]
if DEBUG:
    # The Vite dev server, which proxies the API while the front end is being worked on.
    CSRF_TRUSTED_ORIGINS += ["http://localhost:5173", "http://127.0.0.1:5173"]

if not DEBUG:
    # Render terminates TLS and forwards the original scheme in this header.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Both services are HTTPS-only. Subdomains and preload stay off unless the operator opts in.
    SECURE_HSTS_SECONDS = int(os.environ.get("HSTS_SECONDS", str(365 * 24 * 3600)))

# A header the hosting edge overwrites with the visitor's address, such as cf-connecting-ip.
# Rate limits count by it. Unset, they read X-Forwarded-For using NUM_PROXIES below.
CLIENT_ADDRESS_HEADER = os.environ.get("CLIENT_ADDRESS_HEADER", "").strip().lower()

# Who runs this installation, shown on the terms and privacy pages and in security.txt.
OPERATOR_NAME = os.environ.get("OPERATOR_NAME", "").strip()
OPERATOR_EMAIL = os.environ.get("OPERATOR_EMAIL", "").strip()
# The companies that host this installation and handle its files and mail, listed on the privacy page.
SERVICE_PROVIDERS = os.environ.get("SERVICE_PROVIDERS", "").strip()
# Where visitors can get the source of the workshop they are using. The platform license asks anyone
# running a modified copy for other people to offer it. Shown in the footer when set.
SOURCE_URL = os.environ.get("SOURCE_URL", "").strip()

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "channels",
    "accounts",
    "projects",
    "gitstore",
    "workspace",
    "mcp_server",
    "serving",
    "gamedata",
    "relay",
    "arcade",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "config.security.AdminSignInLimit",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default="postgres://localhost:5432/vibearcade",
        conn_max_age=600,
    ),
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# True on the platform service, which runs the MCP server and the relay.
# The games service turns it off.
PLATFORM_SERVICE = True

# Relay rooms. Redis fans messages out across processes; without REDIS_URL the
# in-memory layer is enough for a single local process.
REDIS_URL = os.environ.get("REDIS_URL", "")
# A game may send dozens of small messages a second to each player, so each
# connection's queue is deeper than the default of 100, and a message nobody
# collected within a few seconds is dropped rather than delivered late.
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [REDIS_URL], "capacity": 1000, "expiry": 10},
        },
    }
else:
    CHANNEL_LAYERS = {
        "default": {"BACKEND": "channels.layers.InMemoryChannelLayer", "CONFIG": {"capacity": 1000, "expiry": 10}},
    }

# Rate limits, inspection locks and short-lived totals. Redis shares them across
# processes; one process can keep them in memory, with room for many addresses.
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                          "OPTIONS": {"MAX_ENTRIES": 100_000}}}

# Cloudflare R2, through its S3-compatible API.
R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
R2_BUCKET = os.environ.get("R2_BUCKET", "")
R2_ENDPOINT_URL = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else ""
# If the bucket is served from a public address, assets are fetched from it directly.
R2_PUBLIC_URL = os.environ.get("R2_PUBLIC_URL", "").rstrip("/")
# Where assets are kept when R2 is not configured: local development only.
ASSET_ROOT = BASE_DIR / "asset-store"
CLAMD_HOST = os.environ.get("CLAMD_HOST", "127.0.0.1")
CLAMD_PORT = int(os.environ.get("CLAMD_PORT", "3310"))
SCAN_MODE = os.environ.get("SCAN_MODE", "inline" if DEBUG else "workflow")
# $0.40/hour on Render's 2c-4g workflow plan. Reserve five minutes per dispatch.
SCAN_MONTHLY_SECONDS = int(os.environ.get("SCAN_MONTHLY_SECONDS", "45000"))

VERIFY_PUBLISHERS = os.environ.get("VERIFY_PUBLISHERS", "0" if DEBUG else "1") == "1"
PUBLISHER_GAMES = int(os.environ.get("PUBLISHER_GAMES", 5))
PROJECT_COLLABORATORS = int(os.environ.get("PROJECT_COLLABORATORS", 2))
PUBLISHER_STORAGE_BYTES = int(os.environ.get("PUBLISHER_STORAGE_BYTES", 100 * 1024 * 1024))
PUBLISHER_DAILY_UPLOADS = int(os.environ.get("PUBLISHER_DAILY_UPLOADS", 50))
PUBLISHER_DAILY_SCANS = int(os.environ.get("PUBLISHER_DAILY_SCANS", 10))
PUBLISHER_ROOMS = int(os.environ.get("PUBLISHER_ROOMS", 2))
PUBLISHER_TRAFFIC_ALERT_BYTES = int(os.environ.get("PUBLISHER_TRAFFIC_ALERT_BYTES", 1024**3))
# The most new inspections one publisher may start in a calendar month, so a single
# account cannot spend the whole installation's inspection budget.
PUBLISHER_MONTHLY_SCANS = int(os.environ.get("PUBLISHER_MONTHLY_SCANS", 40))
# The size of the database's disk in bytes. When set, uploads pause at 80% of it. 0 turns the guard off.
DATABASE_STORAGE_BYTES = int(os.environ.get("DATABASE_STORAGE_BYTES", 0))
# What games may save through the SDK. Guests need no account, so every level is bounded.
STORE_PLAYER_BYTES = int(os.environ.get("STORE_PLAYER_BYTES", 1024 * 1024))        # one player's saves in one game
STORE_SHARED_BYTES = int(os.environ.get("STORE_SHARED_BYTES", 8 * 1024 * 1024))    # a game's shared values
STORE_GAME_BYTES = int(os.environ.get("STORE_GAME_BYTES", 64 * 1024 * 1024))       # everything one game has saved
MODERATION_EMAIL = os.environ.get("MODERATION_EMAIL", "")
BROWSER_CHECK_MODE = os.environ.get("BROWSER_CHECK_MODE", "development" if DEBUG else "render")
if not DEBUG and BROWSER_CHECK_MODE == "development":
    raise ValueError("Production requires an isolated browser inspector.")
BROWSER_DOCKER_IMAGE = os.environ.get("BROWSER_DOCKER_IMAGE", "monhegan-inspector:1")
BROWSER_MONTHLY_SECONDS = int(os.environ.get("BROWSER_MONTHLY_SECONDS", 45000))

# What the platform's own pages may load. Game code runs on the games domain under
# its own policy (serving.policy); here it may only appear inside a frame.
_scheme = urlsplit(PLATFORM_ORIGIN).scheme
_games_port = f":{GAMES_PORT}" if GAMES_PORT else ""
GAME_ORIGINS = ([f"{_scheme}://*.{GAMES_BASE_DOMAIN}{_games_port}"] if GAMES_BASE_DOMAIN else []) + (
    [f"{_scheme}://{SINGLE_GAME_HOST}{_games_port}"] if SINGLE_GAME_HOST else [])
SECURE_CSP = {
    "default-src": ["'self'"],
    "script-src": ["'self'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "data:", "blob:", *GAME_ORIGINS],
    "font-src": ["'self'"],
    # Asset uploads go straight to private storage with a signed address.
    "connect-src": ["'self'", *([R2_ENDPOINT_URL, R2_ENDPOINT_URL.replace("https://", "https://*.", 1)]
                                if R2_ENDPOINT_URL else [])],
    "frame-src": GAME_ORIGINS or ["'none'"],
    "frame-ancestors": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "object-src": ["'none'"],
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# The built React app. Django serves it, so the app and the API share an origin.
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIST


def WHITENOISE_ADD_HEADERS_FUNCTION(headers, path, url):
    """WhiteNoise answers before the middleware that protects pages, so built HTML gets the same headers."""
    if path.endswith((".html", ".htm")):
        from django.utils.csp import build_policy

        headers["Content-Security-Policy"] = build_policy(SECURE_CSP)
        headers["X-Frame-Options"] = "DENY"
        headers["X-Content-Type-Options"] = "nosniff"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["config.api_auth.SessionAuth"],
    "EXCEPTION_HANDLER": "config.api.handle_exception",
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["config.api_auth.ObjectParser"],
    # How many proxies sit in front of the app, so throttles count the visitor's
    # address and not the proxy's. Render puts one in front.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0" if DEBUG else "1")) or None,
}
