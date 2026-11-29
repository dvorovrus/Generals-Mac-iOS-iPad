#!/usr/bin/env python3
"""Audit the two Mach-O images added or replaced by Reforged Hub packaging."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

DIAGNOSTICS = "ReforgedDiagnostics.framework/ReforgedDiagnostics"
SDL = "libSDL3.0.dylib"
SYSTEM_PREFIXES = ("/System/Library/", "/usr/lib/")
DEPENDENCY_COMMANDS = {
    "LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB", "LC_REEXPORT_DYLIB",
    "LC_LOAD_UPWARD_DYLIB", "LC_LAZY_LOAD_DYLIB",
}
FORBIDDEN_COMMANDS = {
    "LC_ROUTINES", "LC_ROUTINES_64", "LC_MAIN", "LC_UNIXTHREAD",
    "LC_LOAD_DYLINKER", "LC_DYLD_ENVIRONMENT",
}


def inspect_load_commands(output, image):
    """Require the exact ID and dependency closure for each staged image."""
    identities = []
    dependencies = []
    initializers = []
    runpaths = []
    for block in re.split(r"^Load command \d+\s*$", output, flags=re.MULTILINE)[1:]:
        command = re.search(r"^\s*cmd (LC_\w+)\s*$", block, re.MULTILINE)
        if command is None:
            raise ValueError(f"{image}: malformed Mach-O load command")
        kind = command[1]
        if kind in FORBIDDEN_COMMANDS:
            raise ValueError(f"{image}: forbidden load command {kind}")
        if kind == "LC_RPATH":
            runpath = re.search(r"^\s*path (.+) \(offset \d+\)\s*$", block, re.MULTILINE)
            if runpath is None:
                raise ValueError(f"{image}: missing LC_RPATH path")
            runpaths.append(runpath[1])
        if kind == "LC_ID_DYLIB" or kind in DEPENDENCY_COMMANDS:
            name = re.search(r"^\s*name (.+) \(offset \d+\)\s*$", block, re.MULTILINE)
            if name is None:
                raise ValueError(f"{image}: missing dylib name for {kind}")
            path = name[1]
            if kind == "LC_ID_DYLIB":
                identities.append(path)
            else:
                dependencies.append((kind, path))
        initializers.extend(re.findall(
            r"^\s*sectname (__mod_init_func|__init_offsets)\s*$", block, re.MULTILINE
        ))

    if identities != [f"@rpath/{image}"]:
        raise ValueError(f"{image}: unexpected install names {identities}")
    expected_runpaths = ["@loader_path/.."] if image == DIAGNOSTICS else []
    if runpaths != expected_runpaths:
        raise ValueError(f"{image}: unexpected runpaths {runpaths}")
    private = [(kind, path) for kind, path in dependencies
               if not path.startswith(SYSTEM_PREFIXES) or ".." in path.split("/")]
    expected = [("LC_LOAD_DYLIB", f"@rpath/{SDL}")] if image == DIAGNOSTICS else []
    if private != expected:
        raise ValueError(f"{image}: unexpected private dependencies {private}")
    return {"installName": identities[0], "runpaths": runpaths, "dependencies": dependencies,
            "initializerSections": initializers}


def xcrun(*args):
    return subprocess.check_output(("xcrun", *args), text=True)


def audit(frameworks):
    inventory = {}
    for image in (DIAGNOSTICS, SDL):
        path = frameworks / image
        if any(entry.is_symlink() for entry in (path, path.parent)) or not path.is_file():
            raise ValueError(f"{image}: expected a regular file")
        binary = str(path)
        arch = xcrun("lipo", "-archs", binary).strip()
        platforms = re.findall(r"^\s*platform\s+(\S+)\s*$",
                               xcrun("vtool", "-show-build", binary), re.MULTILINE)
        if arch != "arm64" or platforms != ["IOS"]:
            raise ValueError(f"{image}: expected arm64 iPhoneOS, got {arch} {platforms}")
        details = inspect_load_commands(xcrun("otool", "-l", binary), image)
        if image == DIAGNOSTICS:
            exports = xcrun("nm", "-gjU", binary).splitlines()
            if exports != ["_GXReforgedProbeV1"]:
                raise ValueError(f"{image}: expected only the V1 probe export")
            if re.search(r"preMainInitMemoryManager|11AsciiString|13UnicodeString",
                         xcrun("nm", "-a", binary)):
                raise ValueError(f"{image}: links legacy engine allocator or strings")
            details["exports"] = exports
        with path.open("rb") as contents:
            details["sha256"] = hashlib.file_digest(contents, "sha256").hexdigest()
        inventory[image] = {"arch": arch, "platform": platforms[0], **details}
    return inventory


def audit_app(app):
    for path in app.rglob("*"):
        if (path.name.lower() in {"reforgedruntime", "reforgedruntime.framework"}
                or path.suffix.lower() in {".big", ".exe", ".dll"}
                or path.relative_to(app).parts[0].lower() in {"gamedata", "profiles", "autolaunchprofile.txt"}):
            raise ValueError(f"unexpected content in the Hub shell: {path.relative_to(app)}")
    return audit(app / "Frameworks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--app", action="store_true", help="audit a complete Hub app bundle")
    args = parser.parse_args()
    try:
        inspect_directory = audit_app if args.app else audit
        print(json.dumps(inspect_directory(args.directory), indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Reforged binary audit failed: {error}\n")
