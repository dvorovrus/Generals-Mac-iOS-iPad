from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

audit = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                           "build/ios/verify-reforged-images.py"))
inspect = audit["inspect_load_commands"]
DIAGNOSTICS = audit["DIAGNOSTICS"]
ENGINE = audit["ENGINE"]
HARNESS = audit["HARNESS"]
SDL = audit["SDL"]


def image_output(*commands):
    field = {"LC_RPATH": "path"}
    return "\n".join(f"Load command {index}\n      cmd {kind}\n"
                     f"     {field.get(kind, 'name')} {name} (offset 24)"
                     for index, (kind, name) in enumerate(commands))


class DependencyAuditTests(unittest.TestCase):
    def setUp(self):
        self.diagnostic_commands = (("LC_ID_DYLIB", f"@rpath/{DIAGNOSTICS}"),
                                    ("LC_RPATH", "@loader_path/.."))
        self.sdl_dependency = ("LC_LOAD_DYLIB", f"@rpath/{SDL}")
        self.system_dependency = ("LC_LOAD_WEAK_DYLIB", "/usr/lib/libSystem.B.dylib")

    def test_expected_device_images(self):
        output = image_output(*self.diagnostic_commands, self.sdl_dependency, self.system_dependency)
        self.assertEqual(inspect(output, DIAGNOSTICS)["dependencies"],
                         [self.sdl_dependency, self.system_dependency])
        output = image_output(("LC_ID_DYLIB", f"@rpath/{SDL}"), self.system_dependency)
        self.assertEqual(inspect(output, SDL)["dependencies"], [self.system_dependency])

    def test_rejects_hidden_private_dependencies_and_process_entry(self):
        for kind in ("LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB", "LC_REEXPORT_DYLIB",
                     "LC_LOAD_UPWARD_DYLIB", "LC_LAZY_LOAD_DYLIB", "LC_ROUTINES_64", "LC_MAIN"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                inspect(image_output(*self.diagnostic_commands, self.sdl_dependency,
                                     (kind, "@rpath/ReforgedRuntime.framework/ReforgedRuntime")),
                        DIAGNOSTICS)

    def test_rejects_missing_duplicate_and_weak_shared_sdl(self):
        for deps in ((), (self.sdl_dependency,) * 2, (("LC_LOAD_WEAK_DYLIB", f"@rpath/{SDL}"),)):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                inspect(image_output(*self.diagnostic_commands, *deps), DIAGNOSTICS)

    def test_rejects_external_path_hidden_below_system_prefix(self):
        with self.assertRaises(ValueError):
            inspect(image_output(*self.diagnostic_commands, self.sdl_dependency,
                                 ("LC_LOAD_DYLIB", "/usr/lib/../../tmp/libExternal.dylib")),
                    DIAGNOSTICS)

    def test_rejects_missing_or_wrong_install_name(self):
        for output in ("", image_output(("LC_ID_DYLIB", f"@rpath/{SDL}"), self.sdl_dependency)):
            with self.subTest(output=output), self.assertRaises(ValueError):
                inspect(output, DIAGNOSTICS)

    def test_reports_cpp_initializer_sections_without_rejecting_them(self):
        output = image_output(*self.diagnostic_commands, self.sdl_dependency)
        output += "\nLoad command 3\n      cmd LC_SEGMENT_64\n  sectname __init_offsets"
        self.assertEqual(inspect(output, DIAGNOSTICS)["initializerSections"], ["__init_offsets"])

    def test_rejects_external_runpath(self):
        output = image_output(*self.diagnostic_commands, self.sdl_dependency,
                              ("LC_RPATH", "/tmp/device/SDL3"))
        with self.assertRaisesRegex(ValueError, "unexpected runpaths"):
            inspect(output, DIAGNOSTICS)

    def test_engine_candidate_and_its_uikit_host(self):
        engine = (("LC_ID_DYLIB", f"@rpath/{ENGINE}"), ("LC_RPATH", "@loader_path/.."),
                  self.sdl_dependency)
        host = (("LC_MAIN", ""), ("LC_LOAD_DYLINKER", "/usr/lib/dyld"),
                ("LC_RPATH", "@executable_path/Frameworks"), self.sdl_dependency)
        self.assertEqual(inspect(image_output(*engine), ENGINE)["installName"], f"@rpath/{ENGINE}")
        self.assertIsNone(inspect(image_output(*host), HARNESS)["installName"])
        with self.assertRaisesRegex(ValueError, "expected one UIKit process entry"):
            inspect(image_output(*host[1:]), HARNESS)
        with self.assertRaisesRegex(ValueError, "unexpected private dependencies"):
            inspect(image_output(*host, ("LC_LOAD_DYLIB", f"@rpath/{ENGINE}")), HARNESS)
        for forbidden in ("LC_MAIN", "LC_CODE_SIGNATURE"):
            with self.subTest(forbidden=forbidden), self.assertRaises(ValueError):
                inspect(image_output(*engine, (forbidden, "")), ENGINE)
        with self.assertRaisesRegex(ValueError, "non-interposing"):
            inspect(image_output(*engine) + "\nLoad command 3\n cmd LC_SEGMENT_64\n sectname __interpose",
                    ENGINE)

    def test_candidate_requires_the_real_game_entry_and_only_the_v1_export(self):
        def tool_output(tool, flag, binary):
            if tool == "lipo":
                return "arm64\n"
            if tool == "vtool":
                return "platform IOS\n"
            if tool == "otool":
                if binary.endswith("ReforgedEngine"):
                    return image_output(("LC_ID_DYLIB", f"@rpath/{ENGINE}"),
                                        ("LC_RPATH", "@loader_path/.."), self.sdl_dependency)
                if binary.endswith("ReforgedDiagnostics"):
                    return image_output(*self.diagnostic_commands, self.sdl_dependency)
                return image_output(("LC_ID_DYLIB", f"@rpath/{SDL}"))
            if binary.endswith("ReforgedDiagnostics"):
                return "_GXReforgedProbeV1\n"
            return exports if flag == "-gjU" else symbols

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            engine = root / ENGINE
            engine.parent.mkdir()
            engine.write_bytes(b"engine fixture")
            (root / SDL).write_bytes(b"SDL fixture")
            with patch.dict(audit["audit"].__globals__, xcrun=tool_output):
                exports = "_GXReforgedRunEngineV1\n"
                symbols = "0000000000001000 t __Z8GameMainiPPc\n"
                self.assertIn(ENGINE, audit["audit"](root, ENGINE))
                diagnostic = root / DIAGNOSTICS
                diagnostic.parent.mkdir()
                diagnostic.write_bytes(b"diagnostic fixture")
                self.assertEqual(set(audit["audit"](root, with_engine=True)),
                                 {DIAGNOSTICS, SDL, ENGINE})
                engine.unlink()
                with self.assertRaisesRegex(ValueError, "expected a regular file"):
                    audit["audit"](root, with_engine=True)
                engine.write_bytes(b"engine fixture")
                symbols = "                 U __Z8GameMainiPPc\n"
                with self.assertRaisesRegex(ValueError, "linked game entry"):
                    audit["audit"](root, ENGINE)
                exports += "_SDL_main\n"
                with self.assertRaisesRegex(ValueError, "unexpected exports"):
                    audit["audit"](root, ENGINE)

    def test_app_policy_rejects_assets_and_legacy_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("GameData", "Profiles", "INIZH.BIG", "mod.exe",
                         "ReforgedRuntime.framework", "ReforgedEngine.framework", HARNESS):
                with self.subTest(name=name):
                    path = root / name
                    path.touch()
                    with self.assertRaisesRegex(ValueError, "unexpected content"):
                        audit["audit_app"](root)
                    path.unlink()

    def test_final_inventory_fails_for_an_engine_symbol_or_wrong_platform(self):
        def tool_output(tool, flag, binary):
            is_diagnostic = binary.endswith("ReforgedDiagnostics")
            if tool == "lipo":
                return "arm64\n"
            if tool == "vtool":
                return f"    platform {platform}\n"
            if tool == "otool":
                if is_diagnostic:
                    return image_output(*self.diagnostic_commands, self.sdl_dependency)
                return image_output(("LC_ID_DYLIB", f"@rpath/{SDL}"))
            if flag == "-gjU":
                return "_GXReforgedProbeV1\n"
            return symbols

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            probe = root / DIAGNOSTICS
            probe.parent.mkdir()
            probe.write_bytes(b"probe fixture")
            (root / SDL).write_bytes(b"SDL fixture")
            with patch.dict(audit["audit"].__globals__, xcrun=tool_output):
                platform = "IOS"
                symbols = "_GXReforgedProbeV1"
                inventory = audit["audit"](root)
                self.assertEqual(set(inventory), {DIAGNOSTICS, SDL})
                self.assertEqual(inventory[DIAGNOSTICS]["exports"], [symbols])
                self.assertEqual(len(inventory[SDL]["sha256"]), 64)
                symbols = "_Z24preMainInitMemoryManagerv"
                with self.assertRaisesRegex(ValueError, "allocator"):
                    audit["audit"](root)
                platform = "IOSSIMULATOR"
                with self.assertRaisesRegex(ValueError, "expected arm64 iPhoneOS"):
                    audit["audit"](root)


if __name__ == "__main__":
    unittest.main()
