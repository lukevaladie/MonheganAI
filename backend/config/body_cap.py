"""Stop reading an oversized request body while it is still arriving.

Daphne hands a request to the application only after it has received the whole
body, and then queues that body in memory. A size check inside the application
therefore runs too late: the bytes are already held. This hooks the two places
where Daphne's request object learns about the body, the declared length and
each arriving piece, and closes the connection as soon as the path's limit is
passed, so an anonymous upload can never occupy more than that limit.
"""

import io
import logging

log = logging.getLogger(__name__)

REFUSAL = (b"HTTP/1.1 413 Request Entity Too Large\r\nContent-Type: text/plain\r\n"
           b"Content-Length: 27\r\nConnection: close\r\n\r\nThat request is too large.\n")


def install(limit_for_path):
    """Apply `limit_for_path(path) -> bytes` to every request Daphne receives. Safe to call twice."""
    try:
        from daphne.http_protocol import WebRequest
    except ImportError:  # Running under another server, which streams bodies to the application.
        return False
    if getattr(WebRequest, "_body_cap_installed", False):
        return True

    got_length, handle_chunk, process = WebRequest.gotLength, WebRequest.handleContentChunk, WebRequest.process

    def refuse(request):
        request._body_refused = True
        request.content = io.BytesIO()
        try:
            request.channel.transport.write(REFUSAL)
            request.channel.loseConnection()
        except Exception:  # The connection is already gone.
            log.debug("Could not answer an oversized request.", exc_info=True)

    def gotLength(self, length):
        path = getattr(self.channel, "_path", b"") or b""
        self._body_limit = limit_for_path(path.split(b"?", 1)[0].decode("latin-1"))
        self._body_seen = 0
        self._body_refused = False
        if length is not None and length > self._body_limit:
            refuse(self)
            return
        got_length(self, length)

    def handleContentChunk(self, data):
        if getattr(self, "_body_refused", False):
            return
        self._body_seen = getattr(self, "_body_seen", 0) + len(data)
        if self._body_seen > getattr(self, "_body_limit", float("inf")):
            refuse(self)
            return
        handle_chunk(self, data)

    def guarded_process(self):
        if getattr(self, "_body_refused", False):
            return None  # Already answered; the application never sees a truncated body.
        return process(self)

    WebRequest.gotLength = gotLength
    WebRequest.handleContentChunk = handleContentChunk
    WebRequest.process = guarded_process
    WebRequest._body_cap_installed = True
    return True
