import unittest

from src.thermal import (FutureHotspotPredictor, HotspotDetector, InvalidReadingError, TemperatureMonitor,
                         TemperaturePredictor, ThermalClassifier, ThermalEventConfig, ThermalEventDetector,
                         ThermalEventSeverity, ThermalEventStatus, ThermalEventType)


class TestThermalEventDetector(unittest.TestCase):
    def setUp(self):
        self.monitor = TemperatureMonitor()
        self.hotspots = HotspotDetector(self.monitor)
        self.classifier = ThermalClassifier(self.hotspots)
        self.future = FutureHotspotPredictor(TemperaturePredictor(self.classifier))
        self.detector = ThermalEventDetector(self.future)

    def feed(self, time, temperature, core=0):
        self.monitor.update_temperature(core, temperature, time)
        return {event.event_type for event in self.detector.detect_events()}

    def test_events_from_heating_through_recovery(self):
        kind = ThermalEventType
        self.assertEqual(self.feed(0, 65), set())
        self.assertEqual(self.feed(1, 66), {kind.TEMPERATURE_RISING, kind.FUTURE_HOTSPOT_WARNING, kind.PREDICTED_OVERHEATING})
        self.assertEqual(self.feed(2, 78), {kind.RAPID_HEATING, kind.TEMPERATURE_SPIKE, kind.HOT_THRESHOLD_CROSSED})
        self.assertEqual(self.feed(3, 81), {kind.HOTSPOT_DETECTED, kind.CRITICAL_THRESHOLD_CROSSED})
        self.assertEqual(self.feed(4, 93), {kind.SEVERE_THRESHOLD_CROSSED, kind.TEMPERATURE_SPIKE})
        self.assertEqual(self.feed(5, 87), {kind.COOLING_DETECTED, kind.PREDICTED_OVERHEATING})
        self.assertNotIn(kind.THERMAL_RECOVERY, self.feed(6, 68))
        self.assertNotIn(kind.THERMAL_RECOVERY, self.feed(7, 71))
        self.assertNotIn(kind.THERMAL_RECOVERY, self.feed(8, 69))
        self.assertEqual(self.feed(9, 68), {kind.THERMAL_RECOVERY})
        self.assertIn(kind.HOTSPOT_DETECTED, self.feed(10, 82))

        events = self.detector.get_events(core_id=0)
        self.assertEqual(set(ThermalEventType), {event.event_type for event in events})
        self.assertEqual([event.event_id for event in events], list(range(1, len(events) + 1)))
        warning, = self.detector.get_events(event_type=kind.FUTURE_HOTSPOT_WARNING)
        self.assertEqual(warning.timestamp, 1)
        self.assertEqual(warning.predicted_temperature, 96)
        self.assertEqual(warning.time_to_hotspot, 14)
        self.assertEqual(warning.previous_temperature, 65)
        self.assertEqual(warning.temperature_difference, 1)
        self.assertIsNotNone(warning.risk_score)
        self.assertIs(warning.status, ThermalEventStatus.RESOLVED)
        self.assertEqual(warning.resolved_at, 3)

    def test_hysteresis_duplicate_prevention_and_new_activation(self):
        kind = ThermalEventType.HOTSPOT_DETECTED
        self.assertIn(kind, self.feed(0, 81))
        self.assertEqual(self.detector.detect_events(), ())
        self.assertNotIn(kind, self.feed(1, 79.5))
        self.assertNotIn(kind, self.feed(2, 80.2))
        self.feed(3, 78)
        self.assertIn(kind, self.feed(4, 80))
        events = self.detector.get_events(event_type=kind)
        self.assertEqual([event.status for event in events], [ThermalEventStatus.RESOLVED, ThermalEventStatus.ACTIVE])

    def test_history_limits_summary_severity_and_independent_cores(self):
        kind = ThermalEventType.HOTSPOT_DETECTED
        self.detector = ThermalEventDetector(self.future, config=ThermalEventConfig(
            history_size=2, severities={kind: ThermalEventSeverity.WARNING},
        ))
        self.monitor.update_temperature(0, 82, 0)
        self.monitor.update_temperature("other", 84, 0)
        events = self.detector.detect_events(core_id="other")
        self.assertTrue(all(event.core_id == "other" for event in events))
        self.detector.detect_events()
        self.assertEqual(len(self.detector.get_events()), 2)
        self.assertEqual(len(self.detector.get_active_events()), 6)
        filtered = self.detector.get_events(core_id=0, event_type=kind, severity=ThermalEventSeverity.WARNING)
        self.assertEqual(len(filtered), 1)
        summary = self.detector.summarize()
        self.assertEqual(summary.total_events, 2)
        self.assertEqual(summary.active_events, 6)
        self.assertEqual(summary.most_affected_core, 0)
        self.assertEqual(self.detector.get_recent_events(1)[0], summary.most_recent_event)
        self.assertEqual(self.detector.get_recent_events(0), ())
        self.monitor.reset("other")
        self.detector.detect_events()
        self.assertEqual(self.detector.get_active_events("other"), ())

    def test_missing_data_and_same_timestamp_are_safe(self):
        self.assertEqual(self.detector.detect_events(), ())
        with self.assertRaises(InvalidReadingError):
            self.monitor.update_temperature(0, float("inf"), 0)
        self.monitor.update_temperature(0, 82, 1)
        snapshot = self.hotspots.get_thermal_snapshot()
        events = self.detector.process_snapshot(snapshot, self.classifier.classify_cpu(snapshot))
        self.assertTrue(all(event.risk_score is None and event.predicted_temperature is None for event in events))
        self.assertTrue(all(event.rise_rate is None for event in events))
        self.assertNotIn(ThermalEventType.THERMAL_RECOVERY, self.feed(2, 67))
        self.assertNotIn(ThermalEventType.THERMAL_RECOVERY, self.feed(2, 66))
        self.assertIn(ThermalEventType.THERMAL_RECOVERY, self.feed(3, 66))
