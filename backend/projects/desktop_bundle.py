"""MIT-licensed Windows archive assembly shared by hosted and local exports."""
import json
import re
import shutil
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile


def game_origin(value):
    if not value:
        return ""
    try:
        url = urlsplit(value)
        port = url.port
        if (len(value) > 255 or url.scheme != "https" or not url.hostname or url.username is not None
                or url.password is not None or port == 0 or url.path not in ("", "/") or url.query or url.fragment
                or not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::\d{1,5})?", url.netloc)):
            raise ValueError
        host = url.hostname.lower()
        if ":" in host:
            host = "[" + host + "]"
        return "https://" + host + (f":{port}" if port and port != 443 else "")
    except ValueError:
        raise ValueError("Use the shared game's HTTPS origin, such as https://game.example.org, without a path or credentials.") from None


def write_windows(source, output, *, shell, profile, origin="", extra_origins=()):
    template = shell / ".cache/windows-x64.zip"
    with ZipFile(source) as inspected:
        manifest = json.loads(inspected.read("manifest.json"))
    allowed = [*manifest.get("service_origins", []), *extra_origins]
    with template.open("rb") as base:
        shutil.copyfileobj(base, output, 1024 * 1024)
    with ZipFile(source) as inspected, ZipFile(output, "a", ZIP_DEFLATED, compresslevel=3) as game:
        app = "resources/app/"
        for item in inspected.infolist():
            if item.filename.startswith("public/"):
                dest = app + item.filename
            elif item.filename.startswith("licenses/") or item.filename in {"manifest.json","server/rules.json"}:
                dest = "source/" + item.filename
            else:
                continue
            with inspected.open(item) as inp, game.open(dest, "w") as out:
                shutil.copyfileobj(inp, out, 1024 * 1024)
        game.write(shell / "main.cjs", app + "main.cjs")
        game.write(shell / "DESKTOP.md", "READ-ME.md")
        game.writestr(app + "package.json", json.dumps({
            "name": "monhegan-game", "productName": manifest["name"], "main": "main.cjs", "version": "1.0.0",
        }))
        game.writestr(app + "game.json", json.dumps({
            "profile": profile, "name": manifest["name"], "slug": manifest["slug"], "revision": manifest["revision"],
            "onlineOrigin": origin, "serviceOrigins": allowed,
        }))
