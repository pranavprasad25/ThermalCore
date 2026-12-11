import hashlib
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from examples import windows_scheduler_benchmark as bench
from src.hardware.windows import CoreTempTelemetry, Processor


class TestWindowsSchedulerBenchmark(unittest.TestCase):
    def test_required_ac_disconnect_aborts_before_recording_checkpoint(self):
        hardware = Mock()
        hardware.on_ac_power.side_effect = [True, False]
        with patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench, "CHUNK", b"test"), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((45., 46.), (0, 0))):
            with self.assertRaisesRegex(RuntimeError, "AC power is required"):
                bench.trial(hardware, (0, 2), (0, 1), 2, "Windows", 70, None, bursts=2, require_ac=True)
        hardware.sample_telemetry.assert_not_called()

    def test_throughput_filter_keeps_only_cores_close_to_fastest(self):
        channels = {0: 0, 2: 1, 4: 2}
        rates = {0: (100, 100), 2: (96, 98), 4: (90, 91)}
        self.assertEqual(bench.comparable_channels(channels, rates), {0: 0, 2: 1})

    def test_custom_bursts_and_rest_use_exact_work(self):
        hardware = Mock()
        hardware.sample_telemetry.return_value = CoreTempTelemetry((60., 65.), (10, 20), (2000., 1600.), 10.)
        with patch.object(bench, "BLOCKS_PER_BURST", 4), patch.object(bench, "CHUNK", b"test"), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((45., 46.), (0, 0))), \
                patch.object(bench.time, "sleep") as rest:
            metrics, samples = bench.trial(hardware, (0, 2), (0, 1), 2, "Windows", 70, None,
                                          bursts=3, pause_seconds=.10)
        self.assertEqual(metrics["bytes_hashed"], 48)
        self.assertEqual(metrics["sha256"], hashlib.sha256(b"test" * 12).hexdigest())
        self.assertEqual(len(samples), 12)
        self.assertEqual([call.args for call in rest.call_args_list], [(.10,), (.10,)])

    def test_profiled_trial_starts_on_coolest_core_in_throughput_shortlist(self):
        hardware = Mock()
        hardware.pinned.return_value = nullcontext()
        hardware.running_cpu.return_value = 4
        hardware.sample_telemetry.return_value = CoreTempTelemetry(
            (48., 52., 50.), (0, 0, 50), (2000., 1600., 1900.), 9.)
        topology = tuple(Processor(cpu, cpu, 1, True, False) for cpu in (0, 2, 4))
        with patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((44., 51., 48.), (0, 0, 0))):
            metrics, _ = bench.trial(hardware, (0, 2), (0, 1), 3, "Optimized", 70, None, bursts=1,
                                     all_core_channels={0: 0, 2: 1, 4: 2}, profiled_channels={2: 1, 4: 2},
                                     topology=topology)
        hardware.pinned.assert_called_once_with(4)
        self.assertEqual(metrics["initial_cpu"], 4)

    def test_profiled_trial_releases_after_two_slow_bursts(self):
        hardware = Mock()
        release = Mock()
        hardware.pinned.return_value = nullcontext(release)
        hardware.running_cpu.return_value = 0
        hardware.sample_telemetry.return_value = CoreTempTelemetry(
            (49., 51., 50.), (50, 0, 0), (2000., 1600., 1900.), 9.)
        topology = tuple(Processor(cpu, cpu, 1, True, False) for cpu in (0, 2, 4))
        with patch.object(bench, "CHUNK", b"test"), patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((45., 47., 48.), (0, 0, 0))):
            metrics, samples = bench.trial(hardware, (0, 2), (0, 1), 3, "Optimized", 70, None, bursts=3,
                                          pause_seconds=0, all_core_channels={0: 0, 2: 1, 4: 2},
                                          profiled_channels={0: 0, 2: 1}, topology=topology,
                                          minimum_rate=float("inf"))
        release.assert_called_once_with()
        self.assertGreater(metrics["fallback_at_s"], 0)
        self.assertEqual(samples[7]["action"], "RELEASE")
        self.assertEqual(metrics["bytes_hashed"], 48)

    def test_profiled_trial_with_hot_start_uses_original_affinity(self):
        hardware = Mock()
        hardware.sample_telemetry.return_value = CoreTempTelemetry(
            (85., 75., 74.), (50, 0, 0), (2000., 1600., 1900.), 9.)
        topology = tuple(Processor(cpu, cpu, 1, True, False) for cpu in (0, 2, 4))
        with patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(Mock())), \
                patch.object(bench, "settle", return_value=((85., 75., 74.), (0, 0, 0))):
            metrics, _ = bench.trial(hardware, (0, 2), (0, 1), 3, "Optimized", 70, None, bursts=1,
                                     all_core_channels={0: 0, 2: 1, 4: 2}, profiled_channels={0: 0, 2: 1},
                                     topology=topology, minimum_rate=30000)
        hardware.pinned.assert_not_called()
        self.assertEqual(metrics["fallback_at_s"], 0)
        self.assertIsNone(metrics["initial_cpu"])

    def test_optimized_policy_places_before_existing_rest_without_extra_sleep(self):
        hardware = Mock()
        hardware.pinned.return_value = nullcontext()
        hardware.running_cpu.return_value = 0
        hardware.move_to.side_effect = lambda cpu: setattr(hardware.running_cpu, "return_value", cpu)
        topology = tuple(Processor(cpu, cpu, 1, True, False) for cpu in (0, 2, 4))
        hot = CoreTempTelemetry((64., 53., 51.), (60, 5, 5), (2000., 1600., 1500.), 10.)
        cool = CoreTempTelemetry((55., 53., 56.), (5, 5, 70), (1500., 1600., 2000.), 8.)
        hardware.sample_telemetry.side_effect = [hot] * 4 + [cool] * 4
        with patch.object(bench, "BURSTS", 2), patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench.time, "perf_counter", side_effect=[0, .3, .49, .65, .85, 1.2, 1.4, 1.65, 1.8, 1.92]), \
                patch.object(bench.time, "thread_time", side_effect=[0, .2, .4]), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(lambda: {0: .8, 2: .10, 4: .05})), \
                patch.object(bench, "settle", return_value=((51., 49., 50.), (0, 0, 0))), \
                patch.object(bench.time, "sleep") as rest:
            metrics, samples = bench.trial(hardware, (0, 2), (0, 1), 3, "Optimized", 70, None, guarded_handoff=True,
                                          all_core_channels={0: 0, 2: 1, 4: 2}, topology=topology)
        rest.assert_called_once_with(.30)
        hardware.move_to.assert_called_once_with(4)
        self.assertEqual(metrics["moves"], 1)
        self.assertEqual(samples[3]["action"], "MOVE")
        self.assertEqual(samples[4]["cpu_before"], 4)

    def test_start_matches_system_peak_and_each_candidate_core(self):
        reference = (57.5, 60.5, 59.5, 63.5)
        self.assertTrue(bench.matching_start((55., 59., 56.5, 64.), reference, (1, 2)))
        self.assertFalse(bench.matching_start((55., 57., 59., 63.5), reference, (1, 2)))
        self.assertFalse(bench.matching_start((55., 60., 59., 67.), reference, (1, 2)))

    def test_chip_matching_allows_hotspot_location_to_differ_but_checks_peak_and_mean(self):
        reference = (51., 58., 62.)
        self.assertTrue(bench.matching_start((62., 58., 51.), reference, range(3), match_chip=True))
        self.assertFalse(bench.matching_start((62., 62., 62.), reference, range(3), match_chip=True))
        self.assertFalse(bench.matching_start((49., 54., 66.), reference, range(3), match_chip=True))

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

    def test_direct_policy_uses_early_changed_frame_once_and_times_only_moves(self):
        hardware = Mock()
        hardware.pinned.return_value = nullcontext()
        hardware.running_cpu.return_value = 4

        def move_to(cpu):
            hardware.running_cpu.return_value = cpu

        hardware.move_to.side_effect = move_to
        hot = CoreTempTelemetry((65., 46.), (80, 5), (2000., 1600.), 10.)
        cool = CoreTempTelemetry((50., 48.), (5, 80), (1600., 2000.), 9.)
        hardware.sample_telemetry.side_effect = [hot, hot, cool, cool]
        with patch.object(bench, "BURSTS", 1), patch.object(bench, "BLOCKS_PER_BURST", 4), \
                patch.object(bench.time, "perf_counter", side_effect=[0, .35, .45, .85, .95, 1]), \
                patch.object(bench.time, "thread_time", side_effect=[0, .14, .34]), \
                patch.object(bench, "logical_cpu_loads", return_value=nullcontext(lambda: {4: .8, 2: .05})), \
                patch.object(bench, "settle", return_value=((49., 46.), (5, 5))):
            metrics, samples = bench.trial(hardware, (4, 2), (0, 1), 2, "ThermoShift", 55, None, guarded_handoff=True)
        self.assertEqual([s["action"] for s in samples], ["MOVE", "", "HOLD", ""])
        self.assertEqual(metrics["moves"], 1)
        self.assertGreaterEqual(samples[0]["decision_to_placement_us"], samples[0]["handoff_us"])
        self.assertTrue(all(s["handoff_us"] is None for s in samples[1:]))

    def test_two_core_and_all_core_arms_start_on_same_cpu_and_differ_in_destinations(self):
        def run_arm(mode):
            hardware = Mock()
            hardware.pinned.return_value = nullcontext()
            hardware.running_cpu.return_value = 4

            def move_to(cpu):
                hardware.running_cpu.return_value = cpu

            hardware.move_to.side_effect = move_to
            hardware.sample_telemetry.return_value = CoreTempTelemetry(
                (68., 47., 46., 39.), (80, 40, 5, 15), (2000., 1600., 1500., 1500.), 10.)
            mapping = {4: 0, 2: 1, 6: 2, 8: 3}
            with patch.object(bench, "BURSTS", 1), patch.object(bench, "BLOCKS_PER_BURST", 4), \
                    patch.object(bench.time, "perf_counter", side_effect=[0, .35, .45, .85, .95, 1]), \
                    patch.object(bench.time, "thread_time", side_effect=[0, .19]), \
                    patch.object(bench, "logical_cpu_loads",
                                 return_value=nullcontext(lambda: {4: .8, 2: .4, 6: .05})) as counters, \
                    patch.object(bench, "settle", return_value=((45., 46., 47., 48.), (5, 5, 5, 5))) as settle:
                metrics, _ = bench.trial(hardware, (4, 2), (0, 1), 4, mode, 55, None, guarded_handoff=True,
                                         all_core_channels=mapping)
            hardware.pinned.assert_called_once_with(4)
            counters.assert_called_once_with(tuple(mapping), omit_invalid=True)
            settle.assert_called_once_with(hardware, 4, None, tuple(mapping.values()))
            return metrics, hardware

        two, old_worker = run_arm("Two-core")
        all_cores, new_worker = run_arm("All-core")
        old_worker.move_to.assert_not_called()
        new_worker.move_to.assert_called_once_with(6)
        self.assertEqual(bench.paired_differences([dict(two, pair=1, mode="Two-core"),
                                                  dict(all_cores, pair=1, mode="All-core")]), [(0, 0)])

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
