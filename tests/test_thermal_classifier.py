"""Coverage for the simulated per-core and CPU classification pipeline."""

from datetime import datetime, timezone
import unittest

from src.power import PowerConfig, PowerEstimator
from src.simulation import ThermoShiftSimulation
from src.thermal import (
    CoreTemperatureTrend,
    HotspotDetector,
    HotspotStatus,
    InvalidReadingError,
    TemperatureMonitor,
    ThermalClass,
    ThermalClassifier,
    ThermalConfig,
    ThermalModel,
)


class TestThermalClassifier(unittest.TestCase):
    def setUp(self) -> None:
        self.monitor = TemperatureMonitor()
        self.detector = HotspotDetector(self.monitor)
        self.classifier = ThermalClassifier(self.detector)

    def test_all_states_and_exact_temperature_boundaries(self) -> None:
        cases = (
            (59.99, ThermalClass.NORMAL),
            (60.0, ThermalClass.WARM),
            (69.99, ThermalClass.WARM),
            (70.0, ThermalClass.HOT),
            (79.99, ThermalClass.HOT),
            (80.0, ThermalClass.CRITICAL),
            (90.0, ThermalClass.CRITICAL),
            (90.01, ThermalClass.SEVERE),
        )
        for core_id, (temperature, expected) in enumerate(cases):
            with self.subTest(temperature=temperature):
                self.monitor.update_temperature(core_id, temperature)
                self.assertIs(self.classifier.get_core_state(core_id), expected)

    def test_custom_temperature_and_trend_thresholds(self) -> None:
        config = ThermalConfig(
            warm_temperature=55.0, warning_temperature=65.0,
            sustained_high_temperature=75.0, critical_temperature=85.0,
            trend_tolerance=0.25, rapid_rise_threshold=1.0,
        )
        classifier = ThermalClassifier(HotspotDetector(self.monitor, config))
        self.monitor.update_temperature(0, 74.0, 0)
        self.monitor.update_temperature(0, 74.125, 1)
        self.assertIs(classifier.classify_core(0).trend, CoreTemperatureTrend.STABLE)
        self.monitor.update_temperature(0, 75.125, 2.0)
        core = classifier.classify_core(0)
        self.assertIs(core.state, ThermalClass.CRITICAL)
        self.assertIs(core.trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertEqual(core.rise_rate, 1.0)

    def test_rejects_invalid_classification_thresholds(self) -> None:
        for config in (ThermalConfig(warm_temperature=70.0), ThermalConfig(warm_temperature=float("nan"))):
            with self.assertRaises(ValueError):
                ThermalClassifier(HotspotDetector(self.monitor, config))

    def test_cpu_state_counts_hottest_ties_and_cores_requiring_attention(self) -> None:
        for core_id, temperature in enumerate((40.0, 62.0, 76.0, 85.0, 95.0, 95.0)):
            self.monitor.update_temperature(core_id, temperature, 0)
        self.monitor.update_temperature(1, 65.0, 1)

        report = self.classifier.classify_cpu()
        self.assertIs(report.state, ThermalClass.SEVERE)
        self.assertEqual(report.state_counts, {
            ThermalClass.NORMAL: 1, ThermalClass.WARM: 1, ThermalClass.HOT: 1,
            ThermalClass.CRITICAL: 1, ThermalClass.SEVERE: 2,
        })
        self.assertEqual(report.hottest_core.core_id, 4)
        self.assertEqual([core.core_id for core in report.hottest_cores], [4, 5])
        self.assertEqual([core.core_id for core in report.attention_cores], [1, 2, 3, 4, 5])
        self.assertEqual(report.cores, self.classifier.classify_all_cores())

    def test_stable_and_rapid_warm_cores_retain_state_with_different_warnings(self) -> None:
        self.monitor.update_temperature("stable", 65.0, 0)
        self.monitor.update_temperature("stable", 65.0, 1)
        self.monitor.update_temperature("rapid", 62.5, 0)
        self.monitor.update_temperature("rapid", 65.0, 1)
        stable, rapid = self.classifier.classify_all_cores()
        self.assertIs(stable.state, ThermalClass.WARM)
        self.assertIs(rapid.state, ThermalClass.WARM)
        self.assertIs(stable.trend, CoreTemperatureTrend.STABLE)
        self.assertIs(rapid.trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertEqual(stable.rise_rate, 0.0)
        self.assertEqual(rapid.rise_rate, 2.5)
        self.assertIsNone(stable.warning)
        self.assertIn("rising rapidly", rapid.warning)

    def test_increasing_decreasing_and_spike_at_critical_temperature(self) -> None:
        for core_id, previous in (("increasing", 84.0), ("cooling", 88.0), ("spike", 75.0)):
            self.monitor.update_temperature(core_id, previous, datetime(2026, 1, 1))
            self.monitor.update_temperature(core_id, 85.0, datetime(2026, 1, 1, 0, 0, 1, tzinfo=timezone.utc))

        increasing, cooling, spike = self.classifier.classify_all_cores()
        self.assertTrue(all(core.state is ThermalClass.CRITICAL for core in (increasing, cooling, spike)))
        self.assertIs(increasing.trend, CoreTemperatureTrend.INCREASING)
        self.assertIs(cooling.trend, CoreTemperatureTrend.DECREASING)
        self.assertIs(spike.trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertEqual(cooling.rise_rate, -3.0)
        self.assertIn("Critical", cooling.warning)
        self.assertIn("High thermal warning", spike.warning)

    def test_missing_readings_and_missing_or_invalid_intervals(self) -> None:
        report = self.classifier.classify_cpu()
        self.assertIsNone(report.state)
        self.assertIsNone(report.hottest_core)
        self.assertEqual(report.state_counts, dict.fromkeys(ThermalClass, 0))
        self.assertEqual(report.attention_cores, ())
        self.assertIsNone(self.classifier.classify_core("unmonitored"))
        for timestamp in (2.0, 2.0, 1.0):
            self.monitor.update_temperature(1, 84.0, timestamp)
            core = self.classifier.classify_core(1)
            self.assertIs(core.state, ThermalClass.CRITICAL)
            self.assertIs(core.trend, CoreTemperatureTrend.UNKNOWN)
            self.assertIsNone(core.rise_rate)

    def test_invalid_updates_do_not_replace_a_valid_reading(self) -> None:
        self.monitor.update_temperature(1, 55.0, 0)
        for value in (None, float("nan"), float("inf"), True, 160.0):
            with self.subTest(value=value), self.assertRaises(InvalidReadingError):
                self.monitor.update_temperature(1, value, 1)
        self.assertIsNone(self.classifier.classify_core(True))
        self.assertIs(self.classifier.get_core_state(1), ThermalClass.NORMAL)
        self.assertEqual(self.detector.detect_hotspots(), ())

    def test_new_readings_and_reset_refresh_hotspots_and_classification(self) -> None:
        self.monitor.update_temperature(0, 55.0, 0)
        self.assertEqual(self.detector.get_thermal_snapshot().hotspot_count, 0)
        self.monitor.update_temperature(0, 82.0, 1)
        self.assertEqual(self.detector.get_thermal_snapshot().hotspot_count, 1)
        self.assertIs(self.classifier.classify_cpu().state, ThermalClass.CRITICAL)
        self.monitor.update_temperature(1, 95.0, 1)
        self.monitor.update_temperature(2, 95.0, 1)

        hotspots = self.detector.detect_hotspots()
        self.assertEqual([core.core_id for core in hotspots], [0, 1, 2])
        self.assertEqual([core.status for core in hotspots], [HotspotStatus.HOT, HotspotStatus.CRITICAL,
                                                            HotspotStatus.CRITICAL])
        self.assertIs(hotspots[0].trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertEqual(hotspots[0].rise_rate, 27.0)
        self.assertEqual(self.detector.get_hottest_core().core_id, 1)
        self.assertEqual([core.core_id for core in self.detector.get_hottest_cores()], [1, 2])

        self.monitor.reset(1)
        self.monitor.reset(2)
        self.monitor.update_temperature(0, 67.0, 2)
        self.assertIs(self.classifier.classify_cpu().state, ThermalClass.WARM)
        self.assertEqual(self.detector.detect_hotspots(), ())

    def test_workload_simulation_feeds_classification_as_cores_heat(self) -> None:
        config = PowerConfig(capacitance=1.5e-9, min_voltage=0.8, max_voltage=1.25,
                             min_frequency=1.0e9, max_frequency=3.5e9)
        simulation = ThermoShiftSimulation(
            power_estimator=PowerEstimator(config),
            thermal_model=ThermalModel(thermal_resistance=10.0, thermal_capacitance=2.0),
        )
        idle = simulation.run(0.0, duration=3, timestep=1, initial_temperature=50.0)
        busy = simulation.run(1.0, duration=3, timestep=1, initial_temperature=79.0)

        states = []
        for idle_step, busy_step in zip(idle, busy):
            self.monitor.update_temperature(0, idle_step.temperature, idle_step.time)
            self.monitor.update_temperature(1, busy_step.temperature, busy_step.time)
            states.append(self.classifier.classify_cpu().state)

        self.assertEqual(states, [ThermalClass.HOT] + [ThermalClass.CRITICAL] * 3)
        report = self.classifier.classify_cpu()
        self.assertEqual(report.hottest_core.core_id, 1)
        self.assertEqual(report.hottest_core.temperature, busy.final_temperature)
        self.assertAlmostEqual(report.hottest_core.rise_rate, busy[-1].temperature - busy[-2].temperature)
        self.assertIs(report.hottest_core.trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertEqual([hotspot.core_id for hotspot in self.detector.detect_hotspots()], [1])
        self.assertIs(self.classifier.get_core_state(0), ThermalClass.NORMAL)


if __name__ == "__main__":
    unittest.main()
