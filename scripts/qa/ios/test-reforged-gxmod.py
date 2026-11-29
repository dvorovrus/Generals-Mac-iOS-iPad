"""Exercise the review-time verifier with generated, data-only fixtures."""

import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest


VERIFIER = Path(__file__).resolve().parents[2] / "build/ios/verify-gxmod.py"


class ReforgedPackageTest(unittest.TestCase):
    def verify(self, name=b"Data\\INI\\Test.ini", *, offset_adjustment=0, channel="beta", digest=None):
        payload = b"; original test fixture\n"
        data_start = 16 + 8 + len(name) + 1
        big = (b"BIGF" + struct.pack("<I", data_start + len(payload))
               + struct.pack(">IIII", 1, data_start, data_start + offset_adjustment, len(payload))
               + name + b"\0" + payload)
        manifest = json.dumps({
            "schemaVersion": 1, "profileId": "reforged", "name": "Reforged test fixture",
            "version": "0.0.1", "channel": channel, "runtimeAdapter": "reforged-data-v1",
            "profileFiles": 1, "profileBytes": len(big),
        }).encode()
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "test.gxmod"
            with tarfile.open(package, "w:", format=tarfile.USTAR_FORMAT) as archive:
                for path, data in (("manifest.json", manifest), ("profile/ReforgedTest.big", big)):
                    entry = tarfile.TarInfo(path)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
            args = [sys.executable, str(VERIFIER), str(package)]
            if digest is not None:
                args += ["--sha256", digest]
            return subprocess.run(args, capture_output=True, text=True)

    def test_accepts_beta_data(self):
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_invalid_member_paths_and_ranges(self):
        for options in ({"name": b"Data/../outside.ini"}, {"name": b"engine.dylib"},
                        {"offset_adjustment": -1}, {"offset_adjustment": 1}):
            with self.subTest(options=options):
                result = self.verify(**options)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid BIGF directory entry", result.stderr)

    def test_rejects_stable_and_bad_digest(self):
        for options, message in (({"channel": "stable"}, "adapter or channel"),
                                 ({"digest": "0" * 64}, "SHA-256 mismatch")):
            with self.subTest(options=options):
                result = self.verify(**options)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
