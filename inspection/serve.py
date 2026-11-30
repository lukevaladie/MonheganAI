"""Serve only the sealed candidate in this disposable VM, reading the ZIP in place."""
import mimetypes
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

archive = ZipFile(sys.argv[1])


class Candidate(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
        if path.endswith("/"):
            path += "index.html"
        try:
            entry = archive.getinfo(path)
        except KeyError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(entry.file_size))
        self.end_headers()
        with archive.open(entry) as stream:
            while chunk := stream.read(65536):
                self.wfile.write(chunk)


server = ThreadingHTTPServer(("127.0.0.1", 0), Candidate)
print(server.server_port, flush=True)
server.serve_forever()
