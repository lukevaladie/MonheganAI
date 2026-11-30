"""Signed tokens that carry a player's identity between the two services.

Both services share SECRET_KEY, so either can check what the other signed.
Every token names the game it is for and is refused anywhere else.
"""

from django.core import signing
from django.utils.crypto import constant_time_compare, salted_hmac

PLAYER_SALT = "monhegan.player"
HANDOFF_SALT = "monhegan.handoff"
ROOM_SALT = "monhegan.room"

PLAYER_MAX_AGE = 400 * 24 * 3600
HANDOFF_MAX_AGE = 3600
ROOM_MAX_AGE = 60


def _load(token, salt, max_age):
    if not isinstance(token, str) or not token:
        return None
    try:
        return signing.loads(token, salt=salt, max_age=max_age)
    except signing.BadSignature:
        return None


def _account_stamp(user, project_id):
    # Scope the proof to one game so it cannot identify the same account across games.
    return salted_hmac("monhegan.game-account", f"{project_id}:{user.pk}:{user.session_generation}:{user.password}",
                       algorithm="sha256").hexdigest()


def current_account(user, project_id, stamp):
    return user.is_active and isinstance(stamp, str) and constant_time_compare(stamp, _account_stamp(user, project_id))


def player_token(player, environment):
    """What a game's page keeps to stay the same player.

    It carries the guest's id and name, so a guest needs no row in the
    database until they save something. It is good for one environment: a
    token handed to a draft is refused by the published game.
    """
    payload = {"g": player.project_id, "e": environment, "i": player.public_id, "n": player.name}
    if player.user_id is not None:
        payload["account"] = _account_stamp(player.user, player.project_id)
    return signing.dumps(payload, salt=PLAYER_SALT)


def read_player_token(token, project, environment):
    """Return the signed identity for this game and environment."""
    data = _load(token, PLAYER_SALT, PLAYER_MAX_AGE)
    if not data or data.get("g") != project.pk or data.get("e") != environment or not data.get("i"):
        return None
    return data["i"], str(data.get("n", "")), data.get("account")


def handoff_token(user, project, environment):
    """Lets a signed-in person arrive at a game as themselves. Carried in the link's fragment."""
    return signing.dumps({"u": user.pk, "g": project.pk, "e": environment,
                          "account": _account_stamp(user, project.pk)}, salt=HANDOFF_SALT)


def read_handoff_token(token, project, environment):
    data = _load(token, HANDOFF_SALT, HANDOFF_MAX_AGE)
    if data and data.get("g") == project.pk and data.get("e") == environment and data.get("account"):
        return data["u"], data["account"]
    return None


def room_ticket(player, label, room, grant=None, revision="legacy", owner=None):
    """Admits one player to one room of one version of a game, for the next minute."""
    payload = {
        "id": player.public_id,
        "name": player.name,
        "guest": player.user_id is None,
        "label": label,
        "project": player.project_id,
        "grant": grant,
        "room": room,
        "revision": revision,
        "owner": owner,
    }
    return signing.dumps(payload, salt=ROOM_SALT)


def read_room_ticket(ticket):
    return _load(ticket, ROOM_SALT, ROOM_MAX_AGE)
