from datetime import datetime, timedelta, timezone
import math
import unittest

from src.thermal import (HotspotDetector, PredictionConfidence, TemperatureMonitor, TemperaturePredictionConfig,
                         TemperaturePredictor, ThermalClass, ThermalClassifier)


class TestTemperaturePredictor(unittest.TestCase):
    def setUp(self):
        self.monitor = TemperatureMonitor()
        self.predictor = TemperaturePredictor(ThermalClassifier(HotspotDetector(self.monitor)))

    def test_multiple_cores_horizons_states_and_trends(self):
        for time in range(4):
            for core, temperature in enumerate((64 + time, 68, 78 - time, 74 + time * 2)):
                self.monitor.update_temperature(core, temperature, time)
        rising, stable, cooling, rapid = self.predictor.predict_all_temperatures()
        self.assertEqual([p.horizon for p in rising.forecasts], [5, 10, 30])
        self.assertEqual([p.temperature for p in rising.forecasts], [72, 77, 97])
        self.assertEqual([p.temperature for p in stable.forecasts], [68, 68, 68])
        self.assertEqual([p.temperature for p in cooling.forecasts], [70, 65, 45])
        self.assertEqual([p.state for p in rapid.forecasts], [ThermalClass.CRITICAL, ThermalClass.SEVERE, ThermalClass.SEVERE])
        self.assertIs(rapid.confidence, PredictionConfidence.HIGH)
        self.assertEqual(rapid.sample_count, 4)
        self.assertEqual(self.predictor.predict_temperature(3, 1).forecasts[0].temperature, 82)

    def test_noisy_irregular_history_weights_recent_slopes(self):
        for time, temperature in ((0, 70), (1, 72), (3, 70), (4, 73)):
            self.monitor.update_temperature(0, temperature, time)
        result = self.predictor.predict_temperature(0, 6)
        self.assertAlmostEqual(result.estimated_rise_rate, 1.5)
        self.assertAlmostEqual(result.forecasts[0].temperature, 82)
        self.assertIs(result.confidence, PredictionConfidence.MEDIUM)
        self.monitor.update_temperature(0, 70, 5)
        self.assertLess(self.predictor.predict_temperature(0, 6).forecasts[0].temperature, 70)

    def test_insufficient_or_invalid_intervals(self):
        self.assertIsNone(self.predictor.predict_temperature(0))
        for time in (2.0, 2.0, 1.0, 1.00001):
            self.monitor.update_temperature(0, 72, time)
        result = self.predictor.predict_temperature(0)
        self.assertIs(result.confidence, PredictionConfidence.LOW)
        self.assertIsNone(result.estimated_rise_rate)
        self.assertTrue(all(item.temperature is None for item in result.forecasts))
        for horizon in (0, -1, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                self.predictor.predict_temperature(0, horizon)

    def test_evaluation_matches_targets_once_and_skips_missed_samples(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.monitor.update_temperature(0, 60, start)
        self.monitor.update_temperature(0, 61, start + timedelta(seconds=1))
        self.predictor.predict_all_temperatures((1, 2, 3))
        self.predictor.predict_all_temperatures((1, 2, 3))
        self.monitor.update_temperature(0, 60, start + timedelta(seconds=2))
        self.monitor.update_temperature(0, 65, start + timedelta(seconds=4))
        evaluations = self.predictor.get_evaluations(0)
        self.assertEqual([result.horizon for result in evaluations], [1, 3])
        self.assertEqual([result.error for result in evaluations], [2, -1])
        accuracy = self.predictor.get_accuracy()
        self.assertEqual(accuracy.sample_count, 2)
        self.assertEqual(accuracy.mae, 1.5)
        self.assertAlmostEqual(accuracy.rmse, math.sqrt(2.5))
        self.assertIsNone(self.predictor.get_accuracy("missing").mae)

    def test_configured_horizons_and_bounded_evaluations(self):
        predictor = TemperaturePredictor(self.predictor.classifier, TemperaturePredictionConfig(
            horizons=(2, 1, 2), evaluation_history_size=1,
        ))
        self.assertEqual(predictor.config.horizons, (1, 2))
        for time in range(5):
            self.monitor.update_temperature(0, 60 + time, time)
            predictor.predict_temperature(0, 1)
        self.assertEqual(predictor.get_accuracy().sample_count, 1)
        self.assertEqual(predictor.get_accuracy().rmse, 0.0)
