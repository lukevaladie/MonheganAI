from django.urls import path, re_path

from arcade import views as plays
from gamedata import views as gamedata
from gamedata import matches

from . import access, views

# Everything the platform itself answers on a game's address sits under two
# reserved prefixes, /_platform/ and /_assets/. Every other path is a game file.
urlpatterns = [
    path("healthz", views.healthz),
    path("_platform/enter", access.enter),
    path("_platform/play.js", plays.play_script),
    path("_platform/build", access.gated(views.build_identity)),
    path("_platform/play", plays.start_play),
    path("_platform/sdk.js", access.gated(gamedata.sdk)),
    path("_platform/colyseus.js", access.gated(matches.browser_client)),
    path("_platform/match-seat", access.gated(matches.reserve)),
    path("_platform/session", access.gated(gamedata.session)),
    path("_platform/player", access.gated(gamedata.rename)),
    path("_platform/room-ticket", access.gated(gamedata.room_ticket)),
    path("_platform/store/<str:scope>", access.gated(gamedata.store_keys)),
    path("_platform/store/<str:scope>/<path:key>", access.gated(gamedata.store_entry)),
    path("_assets/<str:asset_id>/<str:name>", access.gated(views.serve_asset)),
    re_path(r"^(?P<path>.*)$", access.gated(views.serve_game_file)),
]
