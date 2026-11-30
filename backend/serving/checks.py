"""Deterministic inspections. Uploaded code is never evaluated here."""
import hashlib
import re
import socket
import struct
from importlib.metadata import version
from pathlib import Path, PurePosixPath

from django.conf import settings
from wasmtime import Engine, Module, WasmtimeError

from .models import Inspection

RULES = hashlib.sha256(Path(__file__).read_bytes() + version("wasmtime").encode()).hexdigest()
WASM = Engine()


class ScanIssue(Exception):
    def __init__(self, detail, status="failed"):
        super().__init__(detail)
        self.status = status


def clamd(command, data=None):
    try:
        with socket.create_connection((settings.CLAMD_HOST, settings.CLAMD_PORT), timeout=3) as sock:
            sock.settimeout(30)
            sock.sendall(b"z" + command + b"\0")
            if data is not None:
                for offset in range(0, len(data), 65536):
                    chunk = data[offset:offset + 65536]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(b"\0" * 4)
            reply = bytearray()
            while len(reply) < 2048:
                chunk = sock.recv(512)
                if not chunk:
                    break
                reply.extend(chunk)
                if reply.endswith(b"\0"):
                    return reply[:-1].decode("utf-8", errors="replace")
    except OSError as exc:
        raise ScanIssue("The private scanner is unavailable. Retry shortly or contact the host.") from exc
    raise ScanIssue("The scanner returned an incomplete response. Retry the check.")


def scanner_version():
    identity = clamd(b"VERSION")
    if not re.fullmatch(r"ClamAV [\w.-]+/\d+/[^\r\n\0]{1,100}", identity):
        raise ScanIssue("ClamAV has no identifiable signature database. Ask the host to update it.")
    return identity


def browser_finding(name, data):
    suffix = PurePosixPath(name).suffix.lower()
    if data.startswith((b"MZ", b"\x7fELF")) or suffix in {".exe", ".dll", ".bat", ".cmd", ".ps1", ".msi"}:
        return "Remove native programs and shell scripts from the browser build."
    if data.startswith(b"\0asm") or suffix == ".wasm":
        try:
            Module.validate(WASM, data)
        except WasmtimeError:
            return "WebAssembly validation failed. Rebuild the module for the browser."
    if suffix in {".js", ".mjs", ".cjs", ".html", ".htm", ".svg"}:
        if re.search(rb"navigator\s*\.\s*serviceWorker\s*\.\s*register\s*\(", data):
            return "Remove the service worker registration. Hosted games must revalidate playable files."
        if re.search(rb"\b(?:new\s+ActiveXObject|WScript\s*\.\s*Shell)\b", data):
            return "Remove desktop scripting APIs from the browser build."
    return ""


def inspect_bytes(name, data, engine):
    digest = hashlib.sha256(data).hexdigest()
    suffix = PurePosixPath(name).suffix.lower()
    key = hashlib.sha256("\0".join((digest, suffix, engine, RULES)).encode()).hexdigest()
    cached = Inspection.objects.filter(pk=key).values_list("finding", flat=True).first()
    if cached is None:
        reply = clamd(b"INSTREAM", data)
        if reply.startswith("stream: ") and reply.endswith(" FOUND"):
            cached = "ClamAV detected " + reply[8:-6][:160] + ". Replace this file."
        elif reply == "stream: OK":
            cached = browser_finding(name, data)
        else:
            raise ScanIssue("ClamAV could not inspect the complete file. Check scanner limits and retry.")
        if scanner_version() != engine:
            raise ScanIssue("Scanner signatures changed during inspection. Retry the check.")
        Inspection.objects.get_or_create(pk=key, defaults={"finding": cached})
    if cached:
        raise ScanIssue(f"{name}: {cached}", "flagged")
    return digest
