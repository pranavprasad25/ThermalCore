import hashlib
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from examples import windows_scheduler_benchmark as bench


class TestWindowsSchedulerBenchmark(unittest.TestCase):
    def test_windows_arm_runs_unpinned_and_counts_hottest_unselected_core(self):
        hardware = Mock()
        hardware.sample.return_value = ((50., 52., 68.), (10, 20, 30))
        with patch.object(bench, "BURSTS", 1), patch.object(bench, "BLOCKS_PER_BURST", 8), \
                patch.object(bench, "CHUNK", b"test"), patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((45., 46., 47.), (0, 0, 0))):
            metrics, samples = bench.trial(hardware, (4, 2), (0, 1), 3, "Windows", 57, None)
        hardware.pinned.assert_not_called()
        hardware.move_to.assert_not_called()
        self.assertEqual(metrics["sha256"], hashlib.sha256(b"test" * 8).hexdigest())
        self.assertEqual(metrics["bytes_hashed"], 32)
        self.assertEqual(metrics["peak_C"], 68)
        self.assertEqual(len(samples), 4)

    def test_differences_compare_equal_work_in_both_orders_and_include_holds(self):
        rows = [dict(pair=pair, mode=mode, bytes_hashed=100, sha256="abc", moves=0,
                     peak_C=65 if mode == "Windows" else 64, elapsed_s=10 if mode == "Windows" else 11)
                for pair, modes in [(1, ("Windows", "ThermoShift")), (2, ("ThermoShift", "Windows"))]
                for mode in modes]
        for temperature, elapsed in bench.paired_differences(rows):
            self.assertEqual(temperature, -1)
            self.assertAlmostEqual(elapsed, 10)
        rows[-1]["sha256"] = "def"
        with self.assertRaises(ValueError):
            bench.paired_differences(rows)
