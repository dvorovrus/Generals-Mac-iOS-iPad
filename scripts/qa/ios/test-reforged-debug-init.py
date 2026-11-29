"""Reject Reforged iOS builds whose entry has DEBUG_INIT compiled out.

CMake defines RELEASE_DEBUG_LOGGING only for selected targets, not transitively
for clients of gameengine. Without this flag ReforgedEngine calls DEBUG_INIT,
but its preprocessor expands the call to a no-op. GameMain then triggers the
blocking "DebugLog - Debug not inited properly" UIKit dialog.
"""

import argparse
import json
from pathlib import Path
import shlex
import unittest


ENTRY = "/Main/ReforgedEngine.cpp"
DEBUG = "/GameEngine/Source/Common/System/Debug.cpp"


def check_compile_commands(records):
    found = {}
    for record in records:
        path = record["file"].replace("\\\\", "/")
        for label, suffix in (("ReforgedEngine", ENTRY), ("gameengine Debug.cpp", DEBUG)):
            if not path.endswith(suffix):
                continue
            if label in found:
                raise AssertionError(f"duplicate compile entry for {label}")
            args = record.get("arguments")
            if args is None:
                args = shlex.split(record["command"])
            found[label] = "-DRELEASE_DEBUG_LOGGING" in args
    for label in ("ReforgedEngine", "gameengine Debug.cpp"):
        if label not in found:
            raise AssertionError(f"missing compile entry for {label}")
        if not found[label]:
            raise AssertionError(f"{label} lacks RELEASE_DEBUG_LOGGING; DEBUG_INIT will be disabled")
    print("Reforged and gameengine Debug.cpp both compile with RELEASE_DEBUG_LOGGING")


class CompileFlagTests(unittest.TestCase):
    @staticmethod
    def fixture(engine, debug):
        return [
            {"file": "/src/Main/ReforgedEngine.cpp",
             "arguments": ["clang++", "-DRELEASE_DEBUG_LOGGING" if engine else "-DNDEBUG", "-c"]},
            {"file": "/src/GameEngine/Source/Common/System/Debug.cpp",
             "command": "clang++ " + ("-DRELEASE_DEBUG_LOGGING" if debug else "-DNDEBUG") + " -c"},
        ]

    def test_correct(self):
        check_compile_commands(self.fixture(True, True))

    def test_missing_entry_flag(self):
        with self.assertRaisesRegex(AssertionError, "ReforgedEngine lacks"):
            check_compile_commands(self.fixture(False, True))

    def test_missing_engine_flag(self):
        with self.assertRaisesRegex(AssertionError, "Debug.cpp lacks"):
            check_compile_commands(self.fixture(True, False))

    def test_missing_entry(self):
        with self.assertRaisesRegex(AssertionError, "missing compile entry"):
            check_compile_commands(self.fixture(True, True)[1:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compile_commands", type=Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=["self-test"], exit=False)
    else:
        if args.compile_commands is None:
            parser.error("compile_commands path is required")
        check_compile_commands(json.loads(args.compile_commands.read_text(encoding="utf-8")))
