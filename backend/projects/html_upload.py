"""Import a self-contained HTML file through the same checkpoint API used by agents."""
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.db import transaction
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from serving.jobs import revision_status
from workspace import service, transfers
from workspace.models import GameTransfer


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tag = ""
        self.paths = set()
        self.remote_scripts = set()

    def add(self, value):
        value = value.strip()
        if not value or value.startswith(("#", "//", "/_platform/", "/_assets/")):
            return
        parsed = urlsplit(value)
        if parsed.scheme in {"", "file"} and parsed.path:
            self.paths.add(value[:150])

    def css(self, css):
        for url in re.findall(r"""(?:url\(\s*|@import\s+)['"]?([^)'"\s]+)""", css, re.I):
            self.add(url)

    def handle_starttag(self, tag, attrs):
        self.tag = tag
        for key, value in attrs:
            if not value:
                continue
            if tag == "script" and key == "src" and value.strip().lower().startswith(("https:", "http:", "//")):
                self.remote_scripts.add(value[:150])
            if key in ("src", "poster", "background") or (key == "href" and tag in ("link", "use", "image")) or (key == "data" and tag == "object"):
                self.add(value)
            if key == "srcset" and not value.lstrip().startswith("data:"):
                for candidate in value.split(","):
                    if candidate.strip():
                        self.add(candidate.strip().split()[0])
            if key == "style":
                self.css(value)

    def handle_endtag(self, tag):
        self.tag = ""

    def handle_data(self, data):
        if self.tag == "style":
            self.css(data)
        if self.tag == "script":
            for url in re.findall(r"""(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\bfetch\(\s*|\bnew\s+(?:URL|Worker|Audio)\(\s*)['"]([^'"]+)['"]""", data):
                self.add(url)
            for url in re.findall(r"""\.(?:src|poster)\s*=\s*['"]([^'"]+)['"]""", data):
                self.add(url)


def validate(upload):
    if not upload or not upload.name.lower().endswith((".htm", ".html")):
        raise service.WorkspaceError("Choose a single .html or .htm game file.")
    if upload.size > service.MAX_FILE_BYTES:
        raise service.WorkspaceError("Choose an HTML file of 2 MiB or less, or send the built folder from your agent.")
    body = upload.read()
    try:
        html = body.decode("utf-8-sig")
        if "\0" in html or not re.search(r"<(?:!doctype\s+html|html|head|body|script|canvas|div|button)\b", html, re.I):
            raise ValueError
        references = References()
        references.feed(html)
        references.close()
    except (ValueError, AssertionError):
        raise service.WorkspaceError("Choose a browser game saved as UTF-8 HTML.") from None
    if references.remote_scripts:
        raise service.WorkspaceError("The game loads a script from another site. Inline that script or ask your agent to bundle it into the game folder.")
    if references.paths:
        names = ", ".join(sorted(references.paths)[:8])
        raise service.WorkspaceError(f"The HTML needs local files: {names}. Inline them or send the whole game folder from your coding agent.")
    return body


@api_view(["POST"])
@parser_classes([MultiPartParser])
def upload_html(request):
    body = validate(request.FILES.get("file"))
    name = request.data.get("name", "").strip()
    private = request.data.get("access") == "private"
    if request.data.get("access") not in {"private", "link"} or not name:
        raise service.WorkspaceError("Name the game and choose who can play it.")
    key = transfers._id(request.data.get("request_id"))
    with transaction.atomic():
        # prepare serializes this creator's request IDs and recovers a lost response.
        grant = transfers.prepare(request.user, str(key), new_name=name, title="Upload HTML game", private=private)
        game, member = service.get_project(request.user, grant["project"], lock=True)
        if "revision" in grant:
            receipt = grant
        else:
            service.write_file(request.user, game.slug, "index.html", body)
            checkpoint = service.save_checkpoint(request.user, game.slug, "Upload HTML game")["checkpoint"]
            send = GameTransfer.objects.get(user=request.user, request_id=key)
            receipt = transfers.record(send, game, member, checkpoint["revision"])
    return Response({**receipt, "private": game.private, "scan": revision_status(game, receipt["revision"])}, status=201)
