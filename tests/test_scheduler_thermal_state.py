import unittest

from src.scheduler import CoreTelemetry, ThermalStateAnalyzer
from src.simulation import ThermoShiftSimulation
from src.thermal import CoreTemperatureTrend, ThermalClass


class TestThermalStateAnalyzer(unittest.TestCase):
    def test_analysis_joins_measured_utilization_power_and_shared_classification(self):
        analyzer = ThermalStateAnalyzer()
        first = analyzer.analyze(0, {0: CoreTelemetry(80, .65, 12), 1: CoreTelemetry(55, .2, 4)})
        self.assertIsNone(first.cores[0].thermal.reading.rise_rate)
        next_tick = analyzer.analyze(2, {0: CoreTelemetry(86, .7, 14), 1: CoreTelemetry(55, .2, 4)})
        hot, stable = next_tick.cores
        self.assertEqual(hot.telemetry.utilization, .7)
        self.assertEqual(hot.telemetry.power, 14)
        self.assertEqual(hot.thermal.previous_temperature, 80)
        self.assertEqual(hot.thermal.temperature_difference, 6)
        self.assertEqual(hot.thermal.reading.rise_rate, 3)
        self.assertIs(hot.thermal.reading.trend, CoreTemperatureTrend.RAPIDLY_INCREASING)
        self.assertIs(hot.thermal.classification.state, ThermalClass.CRITICAL)
        self.assertIsNotNone(hot.thermal.current_hotspot)
        self.assertIsNotNone(hot.thermal.risk)
        self.assertIs(stable.thermal.reading.trend, CoreTemperatureTrend.STABLE)

    def test_missing_sample_invalid_telemetry_and_restart(self):
        analyzer = ThermalStateAnalyzer()
        analyzer.analyze(0, {1: CoreTelemetry(85, .4, 10)})
        missing = analyzer.analyze(1, {1: CoreTelemetry(None, None, None)})
        self.assertIsNone(missing.cores[0].thermal)
        for temperature, utilization, power in ((float('nan'), .1, 3), (50, -.1, 3), (50, .1, -3)):
            with self.assertRaises(ValueError):
                CoreTelemetry(temperature, utilization, power)
        with self.assertRaises(ValueError):
            analyzer.analyze(0, {})
        analyzer.reset()
        snapshot = analyzer.analyze(0, {1: CoreTelemetry(-5, .1, 2)})
        self.assertEqual(snapshot.cycle, 0)
        self.assertIsNone(snapshot.cores[0].thermal.previous_temperature)

    def test_day3_results_use_measured_values_and_preserve_ties(self):
        analyzer = ThermalStateAnalyzer()
        run = ThermoShiftSimulation().run(0.0, duration=2, timestep=1)
        for step in run:
            snapshot = analyzer.analyze_steps({0: step, 'peer': step})
            self.assertTrue(all(core.thermal.is_hottest for core in snapshot.cores))
        self.assertEqual(snapshot.cores[0].telemetry.power, run[-1].total_power)
        self.assertEqual(snapshot.cores[0].telemetry.temperature, run.final_temperature)
