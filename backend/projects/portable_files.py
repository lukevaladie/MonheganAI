"""MIT-licensed routines for the portable game archive format."""
import re

RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.I)


def safe_path(name):
    parts = name.split("/")
    if (not parts or any(p in ("", ".", "..") or p.casefold() == ".git" or p[-1:] in (" ", ".")
                         or RESERVED.fullmatch(p) or re.search(r'[<>:"\\|?*\x00-\x1f]', p) for p in parts)):
        raise ValueError("Rename this file to a portable path before exporting: " + repr(name)[:150])
    return parts


def write_runtime(write, runtime, sdk):
    for name in ["standalone.mjs", "matches.mjs", "rules.mjs"]:
        write("runtime/" + name, (runtime / name).read_bytes())
    for name in ["package.json", "package-lock.json", "HOSTING.md"]:
        write(name, (runtime / name).read_bytes())
    write("licenses/MonheganAI-MIT.txt", (runtime / "LICENSE").read_bytes())
    write("public/_platform/sdk.js", sdk.read_bytes())
    dependencies = runtime / "node_modules"
    write("public/_platform/colyseus.js", (dependencies / "@colyseus/sdk/dist/colyseus.js").read_bytes())
    # Bundled browser code retains its upstream notices when distributed outside npm.
    for dep in ["@colyseus/sdk", "@colyseus/schema", "msgpackr", "ws", "tslib"]:
        package = dependencies / dep
        for path in sorted(package.glob("*")):
            if path.is_file() and path.name.lower().startswith(("license","notice","copyright")):
                write("licenses/" + dep.replace("@","").replace("/","-") + "-" + path.name, path.read_bytes())
