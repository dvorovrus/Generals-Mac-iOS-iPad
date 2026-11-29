#!/usr/bin/env python3
"""Audit the Reforged Hub diagnostic or the separately staged engine candidate."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

DIAGNOSTICS = "ReforgedDiagnostics.framework/ReforgedDiagnostics"
ENGINE = "ReforgedEngine.framework/ReforgedEngine"
HARNESS = "ReforgedEngineHarness"
SDL = "libSDL3.0.dylib"
FRAMEWORK_EXPORTS = {DIAGNOSTICS: "_GXReforgedProbeV1", ENGINE: "_GXReforgedRunEngineV1"}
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
    entry_count = 0
    for block in re.split(r"^Load command \d+\s*$", output, flags=re.MULTILINE)[1:]:
        command = re.search(r"^\s*cmd (LC_\w+)\s*$", block, re.MULTILINE)
        if command is None:
            raise ValueError(f"{image}: malformed Mach-O load command")
        kind = command[1]
        if image == HARNESS and kind in {"LC_MAIN", "LC_LOAD_DYLINKER"}:
            entry_count += kind == "LC_MAIN"
            continue
        if kind in FORBIDDEN_COMMANDS:
            raise ValueError(f"{image}: forbidden load command {kind}")
        if image in {ENGINE, HARNESS} and (kind == "LC_CODE_SIGNATURE"
                                           or re.search(r"^\s*sectname __interpose\s*$", block, re.MULTILINE)):
            raise ValueError(f"{image}: expected unsigned, non-interposing engine image")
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

    if identities != ([] if image == HARNESS else [f"@rpath/{image}"]):
        raise ValueError(f"{image}: unexpected install names {identities}")
    expected_runpaths = ["@loader_path/.."] if image in FRAMEWORK_EXPORTS else []
    if image == HARNESS:
        if entry_count != 1:
            raise ValueError(f"{image}: expected one UIKit process entry")
        expected_runpaths = ["@executable_path/Frameworks"]
    if runpaths != expected_runpaths:
        raise ValueError(f"{image}: unexpected runpaths {runpaths}")
    private = [(kind, path) for kind, path in dependencies
               if not path.startswith(SYSTEM_PREFIXES) or ".." in path.split("/")]
    expected = [("LC_LOAD_DYLIB", f"@rpath/{SDL}")] if image != SDL else []
    if private != expected:
        raise ValueError(f"{image}: unexpected private dependencies {private}")
    return {"installName": identities[0] if identities else None,
            "runpaths": runpaths, "dependencies": dependencies,
            "initializerSections": initializers}


def xcrun(*args):
    return subprocess.check_output(("xcrun", *args), text=True)


def audit(frameworks, framework=DIAGNOSTICS, harness=None, *, with_engine=False):
    inventory = {}
    paths = [(framework, frameworks / framework), (SDL, frameworks / SDL)]
    if with_engine:
        paths.append((ENGINE, frameworks / ENGINE))
    if harness is not None:
        paths.append((HARNESS, harness))
    for image, path in paths:
        if any(entry.is_symlink() for entry in (path, path.parent)) or not path.is_file():
            raise ValueError(f"{image}: expected a regular file")
        binary = str(path)
        arch = xcrun("lipo", "-archs", binary).strip()
        platforms = re.findall(r"^\s*platform\s+(\S+)\s*$",
                               xcrun("vtool", "-show-build", binary), re.MULTILINE)
        if arch != "arm64" or platforms != ["IOS"]:
            raise ValueError(f"{image}: expected arm64 iPhoneOS, got {arch} {platforms}")
        details = inspect_load_commands(xcrun("otool", "-l", binary), image)
        if image in FRAMEWORK_EXPORTS:
            exports = xcrun("nm", "-gjU", binary).splitlines()
            if exports != [FRAMEWORK_EXPORTS[image]]:
                raise ValueError(f"{image}: unexpected exports {exports}")
            symbols = xcrun("nm", "-a", binary)
            if image == DIAGNOSTICS and re.search(
                    r"preMainInitMemoryManager|11AsciiString|13UnicodeString", symbols):
                raise ValueError(f"{image}: links legacy engine allocator or strings")
            if image == ENGINE and not re.search(r"\b[tT] __Z8GameMainiPPc$", symbols, re.MULTILINE):
                raise ValueError(f"{image}: expected the linked game entry")
            details["exports"] = exports
        with path.open("rb") as contents:
            details["sha256"] = hashlib.file_digest(contents, "sha256").hexdigest()
        inventory[image] = {"arch": arch, "platform": platforms[0], **details}
    return inventory


def audit_app(app, *, with_engine=False):
    # GeneralsX @build Codex 29/11/2026 Permit only the exact staged engine paths.
    engine_paths = {f"Frameworks/{ENGINE}", f"Frameworks/{ENGINE.split('/')[0]}"}
    for path in app.rglob("*"):
        relative = path.relative_to(app)
        if with_engine and relative.as_posix() in engine_paths:
            continue
        if (path.name.lower() in {"reforgedruntime", "reforgedruntime.framework",
                                  "reforgedengine", "reforgedengine.framework",
                                  HARNESS.lower(), f"{HARNESS.lower()}.app"}
                or path.suffix.lower() in {".big", ".exe", ".dll"}
                or relative.parts[0].lower() in {"gamedata", "profiles", "autolaunchprofile.txt"}):
            raise ValueError(f"unexpected content in the Hub shell: {relative}")
    return audit(app / "Frameworks", with_engine=with_engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--app", action="store_true", help="audit a complete Hub app bundle")
    mode.add_argument("--engine-candidate", action="store_true", help="audit a staged engine candidate")
    parser.add_argument("--with-engine", action="store_true", help="require the optional Hub engine image")
    args = parser.parse_args()
    if args.engine_candidate and args.with_engine:
        parser.error("--with-engine applies only to Hub builds")
    try:
        if args.engine_candidate:
            inventory = audit(args.directory / "Frameworks", ENGINE, args.directory / HARNESS)
        else:
            if args.app:
                inventory = audit_app(args.directory, with_engine=args.with_engine)
            else:
                inventory = audit(args.directory, with_engine=args.with_engine)
        print(json.dumps(inventory, indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Reforged binary audit failed: {error}\n")
