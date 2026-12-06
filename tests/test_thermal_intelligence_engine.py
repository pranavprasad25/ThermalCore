import unittest
from unittest.mock import patch

from examples.thermal_simulation_inputs import simulated_core_readings
from src.thermal import (FutureHotspotPredictor, FutureHotspotStatus, HotspotDetector, InvalidReadingError,
                         RecommendationLevel, TemperatureMonitor, TemperaturePredictor, ThermalClass,
                         ThermalClassifier, ThermalEventDetector, ThermalEventType, ThermalIntelligenceEngine,
                         ThermalRecommendationConfig)


class TestThermalIntelligenceEngine(unittest.TestCase):
    def test_empty_report_and_component_injection(self):
        monitor = TemperatureMonitor()
        classifier = ThermalClassifier(HotspotDetector(monitor))
        events = ThermalEventDetector(FutureHotspotPredictor(TemperaturePredictor(classifier)))
        engine = ThermalIntelligenceEngine(event_detector=events)
        report = engine.analyze_cpu()
        self.assertIs(engine.monitor, monitor)
        self.assertIs(engine.classifier, classifier)
        self.assertIs(engine.risk_scorer, events.risk_scorer)
        self.assertIs(engine.latest_snapshot, report)
        self.assertEqual(report.core_count, 0)
        self.assertIsNone(report.overall_recommendation)
        self.assertIsNone(report.average_temperature)
        self.assertIsNone(engine.analyze_core(0))
        with self.assertRaises(ValueError):
            ThermalIntelligenceEngine(TemperatureMonitor(), event_detector=events)

    def test_each_stage_uses_the_same_update_and_returns_its_results(self):
        engine = ThermalIntelligenceEngine()
        engine.process_temperatures({1: 82, 2: 72}, 0)
        with patch.object(engine.hotspot_detector, "get_thermal_snapshot", wraps=engine.hotspot_detector.get_thermal_snapshot) as detector, \
             patch.object(engine.classifier, "classify_cpu", wraps=engine.classifier.classify_cpu) as classifier, \
             patch.object(engine.risk_scorer, "analyze_cpu", wraps=engine.risk_scorer.analyze_cpu) as scorer, \
             patch.object(engine.predictor, "predict_all_temperatures", wraps=engine.predictor.predict_all_temperatures) as predictor, \
             patch.object(engine.future_predictor, "analyze", wraps=engine.future_predictor.analyze) as future:
            report = engine.process_temperatures({1: 83, 2: 76}, 1)
        for stage in (detector, classifier, scorer, predictor, future):
            self.assertEqual(stage.call_count, 1)
        self.assertIs(classifier.call_args.args[0], report.hotspot_snapshot)
        self.assertIs(scorer.call_args.args[1], report.classification)
        self.assertIs(predictor.call_args.kwargs["snapshot"], report.hotspot_snapshot)
        self.assertEqual(report.hottest_core_id, 1)
        self.assertEqual(report.future_hotspots.predicted_hottest_cores[0].core_id, 2)
        self.assertEqual(report.predicted_hotspot_count, 1)
        core = report.cores[1]
        self.assertEqual(core.previous_temperature, 72)
        self.assertEqual(core.latest_timestamp, 1)
        self.assertEqual(core.temperature_history, ((0, 72), (1, 76)))
        self.assertEqual(core.reading.rise_rate, 4)
        self.assertIs(core.future_hotspot.status, FutureHotspotStatus.FUTURE_HOTSPOT)
        self.assertIn(ThermalEventType.FUTURE_HOTSPOT_WARNING, {event.event_type for event in core.active_events})
        self.assertIn(ThermalEventType.FUTURE_HOTSPOT_WARNING, {event.event_type for event in report.new_events})
        self.assertEqual(engine.analyze_cpu().new_events, ())

    def test_recommendations_cpu_priority_and_cooling_without_downgrade(self):
        engine = ThermalIntelligenceEngine()
        engine.process_temperatures({0: 55, 1: 99, 2: 85, 3: 68, 4: 70}, 0)
        report = engine.process_temperatures({0: 55, 1: 96, 2: 85, 3: 68, 4: 70}, 1)
        normal, severe, hotspot, near_warning, hot = report.cores
        self.assertIs(normal.recommendation.level, RecommendationLevel.NORMAL)
        self.assertIs(severe.recommendation.level, RecommendationLevel.CRITICAL)
        self.assertIs(hotspot.recommendation.level, RecommendationLevel.HIGH_RISK)
        self.assertIs(near_warning.recommendation.level, RecommendationLevel.MONITOR)
        self.assertIs(hot.recommendation.level, RecommendationLevel.WARNING)
        self.assertIs(report.overall_state, ThermalClass.SEVERE)
        self.assertIs(report.overall_recommendation.level, RecommendationLevel.CRITICAL)
        self.assertEqual(report.current_hotspot_count, 2)
        self.assertEqual(report.highest_risk_core_id, 1)
        self.assertEqual(report.priority_order, (1, 2, 4, 3, 0))
        self.assertEqual([core.core_id for core in engine.rank_cores()], list(report.priority_order))
        self.assertEqual(report.maximum_temperature, 96)
        self.assertEqual(report.average_temperature, (55 + 96 + 85 + 68 + 70) / 5)
        self.assertGreater(report.critical_event_count, 0)
        self.assertIn("SEVERE", report.explanation)

    def test_prediction_and_risk_failure_preserve_current_analysis_and_events(self):
        engine = ThermalIntelligenceEngine()
        engine.process_temperature(0, 66, 0)
        with patch.object(engine.risk_scorer, "analyze_cpu", side_effect=RuntimeError("risk unavailable")), \
             patch.object(engine.predictor, "predict_all_temperatures", side_effect=RuntimeError("prediction unavailable")):
            report = engine.process_temperature(0, 86, 1)
        self.assertEqual(set(report.failures), {"risk_scoring", "temperature_prediction"})
        self.assertIs(report.overall_state, ThermalClass.CRITICAL)
        self.assertIsNone(report.risk)
        self.assertIsNone(report.predicted_hotspot_count)
        self.assertIsNone(report.cores[0].prediction)
        self.assertEqual(report.current_hotspot_count, 1)
        self.assertTrue(report.new_events)
        self.assertTrue(all(event.risk_score is None for event in report.new_events))
        self.assertIsNotNone(engine.process_temperature(0, 88, 2).risk)

    def test_hotspot_failure_preserves_temperature_and_classification(self):
        engine = ThermalIntelligenceEngine()
        with patch.object(engine.hotspot_detector, "get_thermal_snapshot", side_effect=RuntimeError("snapshot unavailable")):
            report = engine.process_temperature(0, 84, 0)
        self.assertIn("hotspot_detection", report.failures)
        self.assertEqual(report.cores[0].reading.temperature, 84)
        self.assertIs(report.overall_state, ThermalClass.CRITICAL)
        self.assertIsNone(report.current_hotspot_count)
        self.assertIsNone(report.cores[0].is_hottest)

    def test_invalid_batch_leaves_all_cores_and_latest_snapshot_unchanged(self):
        engine = ThermalIntelligenceEngine()
        first = engine.process_temperatures({"core": 50, 1: 65}, 0)
        for readings in ({"core": 52, 1: float("nan")}, {"core": 52, " core ": 53}, None):
            with self.assertRaises(InvalidReadingError):
                engine.process_temperatures(readings, 1)
            self.assertEqual(engine.monitor.get_current_temperature("core"), 50)
            self.assertIs(engine.latest_snapshot, first)

    def test_forecast_omits_intervals_after_an_out_of_order_reading(self):
        engine = ThermalIntelligenceEngine()
        for timestamp, temperature in ((0, 50), (1, 51), (5, 80), (2, 52)):
            report = engine.process_temperature(0, temperature, timestamp)
        forecast = report.cores[0].prediction
        self.assertEqual(forecast.estimated_rise_rate, 1)
        self.assertEqual(forecast.forecasts[0].temperature, 57)

    def test_real_multicore_simulation_propagates_prediction_hotspot_and_events(self):
        engine = ThermalIntelligenceEngine(recommendation_config=ThermalRecommendationConfig(recent_events_per_core=2))
        reports = {}
        for time, readings in simulated_core_readings():
            reports[time] = engine.process_temperatures(readings, time)
            self.assertFalse(reports[time].failures)
        self.assertEqual(reports[1].hottest_core_id, 1)
        self.assertEqual(reports[1].future_hotspots.earliest_new_hotspot.core_id, 2)
        self.assertGreater(reports[2].current_hotspot_count, 1)
        self.assertIs(reports[5].overall_state, ThermalClass.SEVERE)
        self.assertIs(reports[5].overall_recommendation.level, RecommendationLevel.CRITICAL)
        self.assertIs(engine.latest_snapshot, reports[60])
        self.assertTrue(all(len(core.recent_events) <= 2 for core in reports[60].cores))
        self.assertGreater(engine.predictor.get_accuracy().sample_count, 0)
