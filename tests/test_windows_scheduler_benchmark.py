import hashlib
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from examples import windows_scheduler_benchmark as bench
from src.hardware.windows import CoreTempTelemetry


class TestWindowsSchedulerBenchmark(unittest.TestCase):
    def test_start_matches_system_peak_and_each_candidate_core(self):
        reference = (57.5, 60.5, 59.5, 63.5)
        self.assertTrue(bench.matching_start((55., 59., 56.5, 64.), reference, (1, 2)))
        self.assertFalse(bench.matching_start((55., 57., 59., 63.5), reference, (1, 2)))
        self.assertFalse(bench.matching_start((55., 60., 59., 67.), reference, (1, 2)))

    def test_cooldown_timeout_refuses_a_mismatched_start(self):
        hardware = Mock()
        hardware.sample.return_value = ((51., 65., 61.), (0, 0, 0))
        with patch.object(bench.time, "sleep"), patch.object(bench.time, "monotonic", side_effect=[0, 46]):
            with self.assertRaises(bench.StartTemperatureMismatch):
                bench.settle(hardware, 3, (51., 58., 65.), (1, 2))

    def test_windows_arm_runs_unpinned_and_counts_hottest_unselected_core(self):
        hardware = Mock()
        hardware.sample_telemetry.return_value = CoreTempTelemetry((50., 52., 68.), (10, 20, 30),
                                                                  (1400., 2200., 3192.2), 12.5)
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
        self.assertEqual(samples[-1]["package_watts"], 12.5)
        self.assertEqual(samples[-1]["channel_2_clock_MHz"], 3192.2)
        self.assertEqual(samples[-1]["sensor_frame"], 1)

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
