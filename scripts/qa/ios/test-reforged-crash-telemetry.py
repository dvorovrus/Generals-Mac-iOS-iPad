"""Policy checks for out-of-process Reforged iPad crash diagnostics."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]


def parse_footprints(log):
    samples = []
    for line in log.splitlines():
        if "[REFORGED-MEM]" not in line:
            continue
        seconds = re.search(r"elapsedSec=(\d+)", line)
        footprint = re.search(r"footprintMB=(\d+(?:\.\d+)?)", line)
        if seconds and footprint:
            samples.append((int(seconds.group(1)), float(footprint.group(1))))
    return samples


class ReforgedCrashTelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patch = (ROOT / "ios/reforged/hub-runtime.patch").read_text(encoding="utf-8")
        cls.entry = (ROOT / "ios/reforged/ReforgedEngine.cpp").read_text(encoding="utf-8")
        cls.launcher = (ROOT / "GeneralsMD/Code/Main/IOSProfileLauncher.mm").read_text(encoding="utf-8")

    def test_heartbeat_is_periodic_and_persisted(self):
        self.assertIn("now - s_reforgedMemoryLast < 20000", self.patch)
        self.assertIn("TASK_VM_INFO", self.patch)
        self.assertIn("vm.phys_footprint", self.patch)
        self.assertIn("ReforgedLastHeartbeat.txt", self.patch)
        self.assertIn("SDL_EVENT_LOW_MEMORY", self.patch)
        self.assertIn('reportReforgedMemory( "background", true )', self.patch)
        self.assertIn("fflush(stderr)", self.patch)

    def test_unfinished_session_detected(self):
        self.assertIn('recordReforgedRun(markerState, "running")', self.entry)
        self.assertIn('recordReforgedRun(markerState, "exited")', self.entry)
        self.assertIn('recordReforgedRun(markerState, "exception")', self.entry)
        self.assertIn("unixSeconds=", self.entry)
        self.assertIn('unfinishedReforged = [lastReforgedRun hasPrefix:@"phase=running"]', self.launcher)

    def test_export_includes_heartbeat_and_marker(self):
        self.assertIn('@"ReforgedRunStatus.txt", @"ReforgedLastHeartbeat.txt"', self.launcher)
        self.assertIn('Reforged previous run:', self.launcher)
        self.assertIn('Reforged heartbeat:', self.launcher)

    def test_sample_parser(self):
        sample = (
            "[REFORGED-MEM] elapsedSec=0 reason=periodic footprintMB=510.1 residentMB=501.0 compressedMB=0.0\n"
            "[REFORGED-MEM] elapsedSec=20 reason=periodic footprintMB=560.8 residentMB=502.0 compressedMB=20.0\n"
            "[REFORGED-MEM] elapsedSec=40 reason=low-memory-warning taskInfoError=5\n"
        )
        self.assertEqual(parse_footprints(sample), [(0, 510.1), (20, 560.8)])


if __name__ == "__main__":
    unittest.main()
