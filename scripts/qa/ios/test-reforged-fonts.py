"""Validate Reforged iPad UI font staging and link policy."""

import argparse
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
FONTS = ("arial.ttf", "arialbold.ttf", "timesnewroman.ttf", "couriernew.ttf")
FONT_MAGIC = (bytes.fromhex("00010000"), b"OTTO", b"true", b"ttcf")


def validate_fonts(root: Path) -> None:
    for name in FONTS:
        path = root / name
        if not path.is_file() or path.stat().st_size < 100:
            raise ValueError(f"missing bundled UI font: {name}")
        with path.open("rb") as fp:
            magic = fp.read(4)
        if magic not in FONT_MAGIC:
            raise ValueError(f"invalid TrueType/OpenType header: {name}")
    license_path = root / "OFL.txt"
    if not license_path.is_file() or "SIL OPEN FONT LICENSE" not in license_path.read_text(encoding="utf-8").upper():
        raise ValueError("missing original SIL OFL license")


class ReforgedFontTests(unittest.TestCase):
    def test_font_runtime_is_ios_specific(self):
        patch = (ROOT / "ios/reforged/hub-runtime.patch").read_text(encoding="utf-8")
        self.assertIn("#if defined(TARGET_OS_IOS) && TARGET_OS_IOS", patch)
        for name in FONTS:
            self.assertIn("fonts/" + name, patch)
        self.assertIn("/System/Library/Fonts/Supplemental/", patch)

    def test_fonts_linked_only_to_reforged_view(self):
        launcher = (ROOT / "GeneralsMD/Code/Main/IOSProfileLauncher.mm").read_text(encoding="utf-8")
        self.assertIn('stringByAppendingPathComponent:@"ReforgedFonts"', launcher)
        self.assertIn('stringByAppendingPathComponent:@"fonts"', launcher)
        self.assertIn("withDestinationPath:fonts", launcher)

    def test_positive_staged_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for name in FONTS:
                (base / name).write_bytes(bytes.fromhex("00010000") + bytes(200))
            (base / "OFL.txt").write_text("SIL OPEN FONT LICENSE Version 1.1", encoding="utf-8")
            validate_fonts(base)

    def test_reject_missing_and_invalid_fonts(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for name in FONTS:
                (base / name).write_bytes(b"garbage" * 50)
            (base / "OFL.txt").write_text("SIL OPEN FONT LICENSE Version 1.1", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid TrueType"):
                validate_fonts(base)
            (base / "arial.ttf").unlink()
            with self.assertRaisesRegex(ValueError, "missing bundled"):
                validate_fonts(base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--verify-staged", type=Path)
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=["test-reforged-fonts.py"])
    elif args.verify_staged is not None:
        validate_fonts(args.verify_staged)
        print("Reforged iPad UI fonts and SIL OFL license verified.")
    else:
        parser.error("specify --self-test or --verify-staged")
