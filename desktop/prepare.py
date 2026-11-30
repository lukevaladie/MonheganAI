"""Prepare the verified Windows runtime once when building the platform service."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile

VERSION = "45.5.0"
SHA256 = "20155c8b8aa5b1f575f3757bdf21490e0bac2f19a65a26ce9ba99bcf9f2c69bd"
FILE = f"electron-v{VERSION}-win32-x64.zip"
URL = f"https://github.com/electron/electron/releases/download/v{VERSION}/{FILE}"
CACHE = Path(__file__).resolve().parent / ".cache"
TEMPLATE = CACHE / "windows-x64.zip"


def prepare():
    CACHE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as temp:
        source = Path(temp) / FILE
        request = Request(URL, headers={"User-Agent": "MonheganAI desktop packager"})
        with urlopen(request, timeout=120) as response, source.open("wb") as dest:
            shutil.copyfileobj(response, dest, 1024 * 1024)
        with source.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != SHA256:
                raise RuntimeError("The Electron download did not match its pinned release checksum.")
        finished = Path(temp) / "game.zip"
        with ZipFile(source) as upstream, ZipFile(finished, "w", ZIP_DEFLATED, compresslevel=3) as base:
            for info in upstream.infolist():
                if info.is_dir() or info.filename == "resources/default_app.asar":
                    continue
                name = {"electron.exe": "Game.exe", "electron_wer.dll": "Game_wer.dll"}.get(info.filename, info.filename)
                with upstream.open(info) as inp, base.open(name, "w") as out:
                    shutil.copyfileobj(inp, out, 1024 * 1024)
        os.replace(finished, TEMPLATE)
    print(f"Prepared Electron {VERSION} for Windows x64 ({TEMPLATE.stat().st_size:,} bytes).")


if __name__ == "__main__":
    prepare()
