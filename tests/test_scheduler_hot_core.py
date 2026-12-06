import unittest

from src.scheduler import CoreTelemetry, HotCoreConfig, HotCoreDetector, HotCoreStatus, ThermalStateAnalyzer


class TestHotCoreDetector(unittest.TestCase):
    def setUp(self):
        self.analyzer = ThermalStateAnalyzer()
        self.detector = HotCoreDetector()

    def feed(self, time, *temperatures):
        return self.detector.detect(self.analyzer.analyze(time, {
            core: CoreTelemetry(temperature, .3, 5) for core, temperature in enumerate(temperatures)
        }))

    def test_ranking_current_forecast_and_rapid_conditions(self):
        self.assertEqual(self.feed(0, 55, 69, 55, 52, None).prioritized_cores, ())
        report = self.feed(1, 82, 71, 56.5, 52, None)
        self.assertEqual([item.status for item in report.cores], [
            HotCoreStatus.CRITICAL, HotCoreStatus.HOT, HotCoreStatus.HOT, HotCoreStatus.SAFE, None,
        ])
        self.assertEqual([item.core_id for item in report.prioritized_cores], [0, 1, 2])
        self.assertTrue(any("Forecast" in reason for reason in report.cores[2].reasons))
        self.assertTrue(any("rapidly" in reason for reason in report.cores[0].reasons))
        self.assertEqual(report.status_counts[HotCoreStatus.HOT], 2)
        self.assertEqual(self.detector.detect(report.snapshot).transitions, ())

    def test_hysteresis_cooling_duration_and_reset(self):
        self.assertIs(self.feed(0, 70).cores[0].status, HotCoreStatus.HOT)
        held = self.feed(1, 69.5)
        self.assertIs(held.cores[0].status, HotCoreStatus.HOT)
        self.assertEqual(held.cores[0].hot_duration, 1)
        self.assertEqual(held.transitions, ())
        self.assertIs(self.feed(2, 68).cores[0].status, HotCoreStatus.WARNING)
        self.analyzer.reset()
        self.assertIs(self.feed(0, 55).cores[0].status, HotCoreStatus.SAFE)

    def test_critical_bypasses_detection_interval(self):
        self.detector = HotCoreDetector(config=HotCoreConfig(detection_interval=10))
        self.feed(0, 54, 52)
        self.assertIs(self.feed(1, 71, 55).cores[0].status, HotCoreStatus.SAFE)
        report = self.feed(2, 82, 94)
        self.assertEqual(report.status_counts[HotCoreStatus.CRITICAL], 2)
