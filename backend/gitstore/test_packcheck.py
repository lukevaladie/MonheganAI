"""A push is measured before anything builds its objects in memory."""
import base64
import hashlib
import struct
import zlib

from django.test import SimpleTestCase, TestCase

from accounts.models import AccessToken, User
from workspace import service

from .models import GitObject
from .packcheck import PackRefused, check_pack

LIMITS = {"max_object_bytes": 5 * 1024 * 1024, "max_objects": 100, "max_total_bytes": 20 * 1024 * 1024}


def _header(kind, size):
    byte = (kind << 4) | (size & 0x0F)
    size >>= 4
    out = bytearray()
    while size:
        out.append(byte | 0x80)
        byte = size & 0x7F
        size >>= 7
    out.append(byte)
    return bytes(out)


def pack(objects, declared_count=None):
    """A pack of (type number, declared size, raw bytes) entries."""
    body = b"PACK" + struct.pack(">II", 2, len(objects) if declared_count is None else declared_count)
    for kind, declared, raw in objects:
        body += _header(kind, declared) + zlib.compress(raw)
    return body + hashlib.sha1(body).digest()


def request(packed, ref=b"refs/heads/people/owner", new=b"1" * 40):
    line = b"0" * 40 + b" " + new + b" " + ref + b"\0report-status"
    return (b"%04x" % (len(line) + 4)) + line + b"0000" + packed


def zeros(megabytes):
    """A blob of zero bytes: about a thousandth of its size once compressed."""
    return (3, megabytes * 1024 * 1024, bytes(megabytes * 1024 * 1024))


class PackCheckTests(SimpleTestCase):
    def test_an_ordinary_push_passes(self):
        body = request(pack([(3, 5, b"hello"), (3, 0, b""), (3, 70000, b"x" * 70000)]))
        self.assertEqual(check_pack(body, **LIMITS), 3)

    def test_a_push_without_a_pack_passes(self):
        line = b"1" * 40 + b" " + b"0" * 40 + b" refs/heads/people/owner\0report-status"
        self.assertEqual(check_pack((b"%04x" % (len(line) + 4)) + line + b"0000", **LIMITS), 0)

    def test_a_small_request_that_expands_past_the_object_limit_is_refused(self):
        body = request(pack([zeros(6)]))
        self.assertLess(len(body), 20000)
        with self.assertRaisesMessage(PackRefused, "byte limit"):
            check_pack(body, **LIMITS)

    def test_an_object_that_understates_its_size_is_refused(self):
        with self.assertRaisesMessage(PackRefused, "larger than it declares"):
            check_pack(request(pack([(3, 10, bytes(2 * 1024 * 1024))])), **LIMITS)

    def test_too_many_objects_or_too_much_in_total_is_refused(self):
        with self.assertRaisesMessage(PackRefused, "objects"):
            check_pack(request(pack([(3, 1, b"x")], declared_count=5000)), **LIMITS)
        with self.assertRaisesMessage(PackRefused, "expands to more than"):
            check_pack(request(pack([zeros(4)] * 6)), **LIMITS)

    def test_a_delta_that_rebuilds_an_oversized_file_is_refused(self):
        def varint(value):
            out = bytearray()
            while True:
                byte = value & 0x7F
                value >>= 7
                out.append(byte | (0x80 if value else 0))
                if not value:
                    return bytes(out)
        delta = varint(10) + varint(900 * 1024 * 1024) + b"\x00"
        body = b"PACK" + struct.pack(">II", 2, 1) + _header(7, len(delta)) + b"\x11" * 20 + zlib.compress(delta)
        with self.assertRaisesMessage(PackRefused, "byte limit"):
            check_pack(request(body + hashlib.sha1(body).digest()), **LIMITS)

    def test_damaged_input_is_refused_cleanly(self):
        for broken in (b"zzzz", request(b"NOPE" + bytes(40)), request(pack([(3, 5, b"hello")])[:-30]),
                       request(b"PACK" + struct.pack(">II", 2, 1) + _header(3, 5) + b"not zlib at all" + bytes(20))):
            with self.assertRaises(PackRefused):
                check_pack(broken, **LIMITS)


class PushEndpointTests(TestCase):
    def test_the_endpoint_refuses_the_expansion_before_unpacking(self):
        owner = User.objects.create_user("owner")
        service.create_project(owner, "Racer", slug="racer")
        token = AccessToken.issue(owner, "git")[1]
        before = GitObject.objects.count()
        answer = self.client.post(
            "/git/racer.git/git-receive-pack", data=request(pack([zeros(40)])),
            content_type="application/x-git-receive-pack-request",
            headers={"Authorization": "Basic " + base64.b64encode(b"owner:" + token.encode()).decode()})
        self.assertEqual(answer["Content-Type"], "application/x-git-receive-pack-result")
        self.assertIn(b"unpack a file of 41943040 bytes is over the 5242880 byte limit", answer.content)
        self.assertIn(b"ng refs/heads/people/owner unpacker error", answer.content)
        self.assertEqual(GitObject.objects.count(), before)
