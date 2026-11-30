from django.test import SimpleTestCase

from .asgi import application, body_limit


class BodyLimitTests(SimpleTestCase):
    def test_limits_by_path(self):
        self.assertGreater(body_limit("/git/racer.git/git-receive-pack"), body_limit("/api/login"))
        self.assertGreater(body_limit("/api/asset-uploads/abc"), body_limit("/api/projects"))

    async def call(self, headers, chunks):
        sent = []
        queue = [
            {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
            for index, chunk in enumerate(chunks)
        ]

        async def receive():
            return queue.pop(0)

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "method": "POST", "path": "/api/login", "raw_path": b"/api/login",
                 "query_string": b"", "headers": headers, "scheme": "http", "server": ("testserver", 80),
                 "client": ("127.0.0.1", 1), "http_version": "1.1"}
        await application(scope, receive, send)
        return sent[0]["status"]

    async def test_a_declared_oversize_body_is_refused_before_it_is_read(self):
        status = await self.call([(b"content-length", b"5000000"), (b"host", b"localhost")], [b""])
        self.assertEqual(status, 413)

    async def test_an_undeclared_oversize_body_is_refused_as_it_arrives(self):
        chunk = b"x" * (600 * 1024)
        status = await self.call([(b"host", b"localhost")], [chunk, chunk, chunk])
        self.assertEqual(status, 413)
