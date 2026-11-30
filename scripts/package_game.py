"""Package a local browser build for independent hosting or Windows. Requires Python 3.11+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from projects import desktop_bundle, portable_files


def build_archive(folder, archive, args):
    if not (folder / "index.html").is_file():
        raise ValueError("Choose a built browser folder with index.html at its root.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.slug) or len(args.slug) > 80:
        raise ValueError("Use a stable game slug of up to 80 lowercase letters, digits and hyphens.")
    origins = sorted(set(args.allow_origin))
    for origin in origins:
        if not re.fullmatch(r"(?:https|wss)://[a-zA-Z0-9.-]+(?::[0-9]+)?", origin) or not urlsplit(origin).hostname:
            raise ValueError("Supply a bare HTTPS or WSS service origin without credentials or a path.")
        urlsplit(origin).port  # Validate the optional port.
    runtime = ROOT / "runtime"
    sdk = ROOT / "sdk/monhegan.js"
    digest = hashlib.sha256()
    metadata = dict(version=1, slug=args.slug, name=args.name or args.slug, creator=args.creator,
                    attribution=args.credit, private=args.private, service_origins=origins, assets={},
                    sdk_version="1", runtime_version="1", protocol_version=1)
    digest.update(json.dumps(metadata, sort_keys=True).encode())
    seen = set()
    with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=3) as bundle:
        for path in sorted(folder.rglob("*"), key=lambda p: p.relative_to(folder).as_posix()):
            name = path.relative_to(folder).as_posix()
            parts = portable_files.safe_path(name)
            if (path.is_symlink() or not path.resolve().is_relative_to(folder)
                    or any(p.startswith(".") or p.casefold() == "node_modules" for p in parts)
                    or parts[0].casefold() == "_platform"):
                raise ValueError(f"Remove hidden, linked, dependency or reserved paths from the build: {name}")
            if name.casefold() in seen:
                raise ValueError(f"Paths in the build differ only in case: {name}")
            seen.add(name.casefold())
            if path.is_dir():
                continue
            if not path.is_file() or (parts[0].casefold() == "server" and name != "server/rules.json"):
                raise ValueError(f"Only browser files and server/rules.json belong in the build: {name}")
            data = path.read_bytes()
            if name == "server/rules.json":
                validator = "import {compileRules} from './rules.mjs'; import fs from 'node:fs'; compileRules(JSON.parse(fs.readFileSync(0,'utf8')))"
                subprocess.run(["node", "--input-type=module", "-e", validator], cwd=runtime, input=data, check=True)
            bundle.writestr(name if name == "server/rules.json" else "public/" + name, data)
            digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
        portable_files.write_runtime(bundle.writestr, runtime, sdk)
        metadata["revision"] = digest.hexdigest()[:40]
        bundle.writestr("manifest.json", json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path, help="New ZIP outside the build folder")
    parser.add_argument("--slug", required=True, help="Stable game identifier across releases")
    parser.add_argument("--name")
    parser.add_argument("--creator", default="")
    parser.add_argument("--credit", default="")
    parser.add_argument("--allow-origin", action="append", default=[], help="External HTTPS/WSS origin the game requires")
    parser.add_argument("--private", action="store_true", help="Require GAME_ACCESS_KEY on a standalone host")
    parser.add_argument("--windows", action="store_true", help="Build a Windows x64 ZIP with the prepared Electron template")
    parser.add_argument("--online-origin", default="", help="HTTPS origin serving this same build for Windows online mode")
    args = parser.parse_args()
    folder, output = args.build.resolve(), args.output.absolute()
    if output.exists() or output.resolve().is_relative_to(folder):
        parser.error("Choose an unused output path outside the input folder.")
    if args.online_origin and not args.windows:
        parser.error("--online-origin applies to Windows packages.")
    shell = ROOT / "desktop"
    if args.windows and not (shell / ".cache/windows-x64.zip").is_file():
        parser.error("Prepare the Windows runtime first with python desktop/prepare.py.")
    if not (ROOT / "runtime/node_modules/@colyseus/sdk/dist/colyseus.js").is_file():
        parser.error("Install the pinned runtime dependencies with npm ci --prefix runtime --ignore-scripts.")
    try:
        origin = desktop_bundle.game_origin(args.online_origin)
        with tempfile.TemporaryDirectory(dir=output.parent) as staging:
            result = Path(staging) / "browser.zip"
            build_archive(folder, result, args)
            if args.windows:
                profile = hashlib.sha256(("local/" + args.slug).encode()).hexdigest()[:28]
                windows = Path(staging) / "windows.zip"
                with result.open("rb") as source, windows.open("w+b") as target:
                    desktop_bundle.write_windows(source, target, shell=shell, profile=profile, origin=origin)
                result = windows
            try:
                os.link(result, output)  # Publish atomically on filesystems with hard links.
            except FileExistsError:
                raise
            except OSError:
                # Removable media can lack hard links. Exclusive creation protects existing files.
                with result.open("rb") as source, output.open("xb") as target:
                    try:
                        shutil.copyfileobj(source, target, 1024 * 1024)
                        target.flush()
                    except BaseException:
                        target.close()
                        output.unlink()
                        raise
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Could not package the game: {exc}\n")
    print(output)


if __name__ == "__main__":
    main()
