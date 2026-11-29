from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

audit = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                           "build/ios/verify-reforged-images.py"))
inspect = audit["inspect_load_commands"]
DIAGNOSTICS = audit["DIAGNOSTICS"]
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

    def test_app_policy_rejects_assets_and_legacy_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("GameData", "Profiles", "INIZH.BIG", "mod.exe", "ReforgedRuntime.framework"):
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
