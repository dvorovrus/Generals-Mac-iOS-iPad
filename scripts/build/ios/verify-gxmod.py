#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path, PurePosixPath


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def safe_path(name: str) -> bool:
    p = PurePosixPath(name)
    return bool(name) and not p.is_absolute() and ".." not in p.parts and "." not in p.parts


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--sha256")
    ap.add_argument("--package-bytes", type=int)
    args = ap.parse_args()

    if args.package_bytes is not None and Path(args.package).stat().st_size != args.package_bytes:
        fail("package byte count mismatch")

    if args.sha256:
        actual = sha256(args.package)
        if actual.lower() != args.sha256.lower():
            fail(f"SHA-256 mismatch: {actual}")

    with tarfile.open(args.package, "r:") as tar:
        members = tar.getmembers()
        if not members or members[0].name != "manifest.json":
            fail("manifest.json must be the first archive entry")
        if not all(safe_path(m.name) for m in members):
            fail("unsafe archive path")
        bad_types = [m.name for m in members if not (m.isfile() or m.isdir())]
        if bad_types:
            fail("links/special entries are forbidden: " + ", ".join(bad_types[:10]))

        manifest_file = tar.extractfile(members[0])
        if manifest_file is None:
            fail("manifest.json cannot be read")
        manifest = json.load(manifest_file)
        for key in ("schemaVersion", "profileId", "name", "version", "profileFiles"):
            if key not in manifest:
                fail(f"manifest missing {key}")
        if manifest["schemaVersion"] != 1:
            fail("unsupported schemaVersion")

        profile_files = [m for m in members if m.isfile() and m.name.startswith("profile/")]
        # GeneralsX @build Codex 28/11/2026 Mirror the Hub's Reforged import rules.
        if str(manifest["profileId"]).lower() == "reforged":
            if manifest["profileId"] != "reforged" or manifest.get("runtimeAdapter") != "reforged-data-v1":
                fail("invalid Reforged profile or runtime adapter")
            if not profile_files or len(profile_files) != len(members) - 1:
                fail("Reforged packages require only manifest.json and BIG resources")
            seen = set()
            for member in profile_files:
                name = member.name.removeprefix("profile/")
                if ("/" in name or "\\" in name or not name.startswith("Reforged")
                        or not name.endswith(".big") or member.size < 16 or name.lower() in seen):
                    fail(f"invalid Reforged resource path or size: {member.name}")
                with tar.extractfile(member) as resource:
                    if resource.read(4) != b"BIGF":
                        fail(f"missing BIGF signature: {member.name}")
                seen.add(name.lower())

        if len(profile_files) != int(manifest["profileFiles"]):
            fail(
                f"profileFiles mismatch: manifest={manifest['profileFiles']} archive={len(profile_files)}"
            )
        if "profileBytes" in manifest:
            actual_profile_bytes = sum(m.size for m in profile_files)
            if actual_profile_bytes != int(manifest["profileBytes"]):
                fail(
                    f"profileBytes mismatch: manifest={manifest['profileBytes']} archive={actual_profile_bytes}"
                )

    print("GXMOD VALID")
    print(f"Profile: {manifest['profileId']}")
    print(f"Name: {manifest['name']}")
    print(f"Version: {manifest['version']}")
    print(f"Profile files: {len(profile_files)}")
    print(f"SHA-256: {sha256(args.package)}")


if __name__ == "__main__":
    main()
