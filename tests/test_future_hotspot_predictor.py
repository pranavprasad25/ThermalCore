import unittest
from unittest.mock import patch

from src.thermal import (FutureHotspotPredictor, FutureHotspotStatus, HotspotDetector, PredictionConfidence,
                         TemperatureMonitor, TemperaturePredictor, ThermalClass, ThermalClassifier, ThermalConfig)


class TestFutureHotspotPredictor(unittest.TestCase):
    def setUp(self):
        self.monitor = TemperatureMonitor()
        self.detector = HotspotDetector(self.monitor)
        self.predictor = TemperaturePredictor(ThermalClassifier(self.detector))
        self.future = FutureHotspotPredictor(self.predictor)

    def feed(self, core, previous, current):
        self.monitor.update_temperature(core, previous, 0)
        self.monitor.update_temperature(core, current, 1)

    def test_all_statuses_and_aggregate(self):
        for core, readings in enumerate(((63, 64), (72, 73), (74, 75), (87, 84), (85, 85))):
            self.feed(core, *readings)
        report = self.future.analyze((5,))
        self.assertEqual([core.status for core in report.cores], list(FutureHotspotStatus))
        self.assertEqual((report.current_hotspot_count, report.future_hotspot_count,
                          report.approaching_hotspot_count, report.persistent_hotspot_count), (2, 1, 1, 1))
        self.assertEqual(report.earliest_new_hotspot.core_id, 2)
        self.assertEqual(report.earliest_new_hotspot.time_to_hotspot, 5)
        self.assertEqual(report.earliest_new_hotspot.first_hotspot_forecast.temperature, 80)
        self.assertIs(report.earliest_new_hotspot.predicted_severity, ThermalClass.CRITICAL)
        self.assertEqual(report.highest_predicted_temperature, 85)

    def test_hottest_core_can_change_at_the_requested_horizon(self):
        self.feed(1, 81.5, 82)
        self.feed(2, 73, 76)
        short = self.future.predict_hottest_core(1)
        long = self.future.predict_hottest_core(5)
        self.assertEqual(short.predicted_hottest_cores[0].core_id, 1)
        self.assertEqual(long.current_hottest_cores[0].core_id, 1)
        self.assertEqual(long.predicted_hottest_cores[0].core_id, 2)
        self.assertEqual(long.highest_predicted_temperature, 91)
        self.assertEqual(long.horizons, (5,))
        self.assertEqual(long.future_hotspot_count, 1)

    def test_missing_history_invalid_rates_and_reuse_of_existing_predictions(self):
        self.monitor.update_temperature(0, 78)
        snapshot = self.detector.get_thermal_snapshot()
        predictions = self.predictor.predict_all_temperatures((5,), snapshot)
        with patch.object(self.predictor, "predict_all_temperatures", side_effect=AssertionError("recomputed")):
            report = self.future.analyze(snapshot=snapshot, predictions=predictions)
        self.assertIs(report.cores[0].confidence, PredictionConfidence.LOW)
        self.assertTrue(report.cores[0].uncertain)
        self.assertIsNone(report.cores[0].peak_forecast)
        self.assertIsNone(self.future.predict_core("missing"))
        for rate in (0, -1, None, float("nan"), float("inf")):
            self.assertIsNone(self.future.estimate_time_to_hotspot(75, rate))
        self.assertEqual(self.future.estimate_time_to_hotspot(80, -1), 0)

    def test_custom_hotspot_threshold_and_earliest_supported_horizon(self):
        detector = HotspotDetector(self.monitor, ThermalConfig(sustained_high_temperature=82))
        predictor = FutureHotspotPredictor(TemperaturePredictor(ThermalClassifier(detector)))
        self.feed(0, 76, 77)
        report = predictor.analyze((1, 5, 10))
        future = report.earliest_new_hotspot
        self.assertEqual(future.threshold, 82)
        self.assertEqual(future.first_hotspot_forecast.horizon, 5)
        self.assertEqual(future.peak_forecast.temperature, 87)
        self.assertTrue(future.uncertain)
