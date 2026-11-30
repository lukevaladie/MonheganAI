"""Bound what a pushed pack can expand to, before anything inflates it.

A pack names each object's size up front and compresses its bytes, so a few
hundred kilobytes on the wire can ask the server to build a gigabyte in
memory. This walks the pack once, inflating in small pieces that are thrown
away, and refuses it as soon as an object, the object count or the total goes
over its limit. Nothing here keeps more than one small buffer.
"""

import struct
import zlib

FLUSH = b"0000"
OFS_DELTA, REF_DELTA = 6, 7
PIECE = 64 * 1024


class PackRefused(Exception):
    pass


def pack_start(body):
    """Where the pack begins in a receive-pack request: after the ref commands and their flush."""
    at = 0
    while at + 4 <= len(body):
        prefix = body[at:at + 4]
        if prefix == FLUSH:
            return at + 4
        try:
            length = int(prefix, 16)
        except ValueError:
            raise PackRefused("That push is not a valid Git request.") from None
        if length < 4:
            raise PackRefused("That push is not a valid Git request.")
        at += length
    raise PackRefused("That push is not a valid Git request.")


def _varint(data, at):
    """A little-endian base-128 number, as used for sizes inside a delta."""
    value = shift = 0
    while True:
        if at >= len(data) or shift > 63:
            raise PackRefused("That push contains a damaged object.")
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, at


def check_pack(body, *, max_object_bytes, max_objects, max_total_bytes):
    """Raise PackRefused if the pack in a receive-pack request would expand past the limits."""
    data = memoryview(body)[pack_start(body):]
    if not len(data):
        return 0  # A push that only deletes or moves refs carries no pack.
    if len(data) < 32 or bytes(data[:4]) != b"PACK":
        raise PackRefused("That push is not a valid Git pack.")
    version, count = struct.unpack(">II", data[4:12])
    if version not in (2, 3):
        raise PackRefused("That push uses an unsupported pack version.")
    if count > max_objects:
        raise PackRefused(f"That push has {count} objects; send at most {max_objects} at a time")
    end = len(data) - 20  # the trailing checksum
    at = 12
    total = 0
    for _ in range(count):
        if at >= end:
            raise PackRefused("That push ends before its last object.")
        byte = data[at]
        at += 1
        kind = (byte >> 4) & 7
        size = byte & 0x0F
        shift = 4
        while byte & 0x80:
            if at >= end or shift > 60:
                raise PackRefused("That push contains a damaged object.")
            byte = data[at]
            at += 1
            size |= (byte & 0x7F) << shift
            shift += 7
        if size > max_object_bytes:
            raise PackRefused(
                f"a file of {size} bytes is over the {max_object_bytes} byte limit; upload large binaries as assets instead")
        if kind == REF_DELTA:
            at += 20
        elif kind == OFS_DELTA:
            while True:
                if at >= end:
                    raise PackRefused("That push contains a damaged object.")
                byte = data[at]
                at += 1
                if not byte & 0x80:
                    break
        elif kind not in (1, 2, 3, 4):
            raise PackRefused("That push contains an unknown object type.")

        inflater = zlib.decompressobj()
        produced = 0
        head = b""
        while not inflater.eof:
            if at >= end and not inflater.unconsumed_tail:
                raise PackRefused("That push ends in the middle of an object.")
            piece = inflater.unconsumed_tail or bytes(data[at:min(at + PIECE, end)])
            if not inflater.unconsumed_tail:
                at += len(piece)
            try:
                out = inflater.decompress(piece, PIECE)
            except zlib.error:
                raise PackRefused("That push contains a damaged object.") from None
            if len(head) < 32:
                head += out[:32 - len(head)]
            produced += len(out)
            if produced > size:
                raise PackRefused("That push contains an object larger than it declares.")
        at -= len(inflater.unused_data)
        total += produced
        if kind in (OFS_DELTA, REF_DELTA):
            # A delta is small itself; what matters is the size of the file it rebuilds.
            _base, offset = _varint(head, 0)
            result, _ = _varint(head, offset)
            if result > max_object_bytes:
                raise PackRefused(
                    f"a file of {result} bytes is over the {max_object_bytes} byte limit; upload large binaries as assets instead")
            total += result
        if total > max_total_bytes:
            raise PackRefused(f"That push expands to more than {max_total_bytes} bytes; send it in smaller parts")
    return count
