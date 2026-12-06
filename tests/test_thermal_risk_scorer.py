import unittest

from src.thermal import (HotspotDetector, InvalidReadingError, TemperatureMonitor, ThermalClassifier,
                         ThermalRiskConfig, ThermalRiskLevel, ThermalRiskScorer)


class TestThermalRiskScorer(unittest.TestCase):
    def setUp(self):
        self.monitor = TemperatureMonitor()
        self.classifier = ThermalClassifier(HotspotDetector(self.monitor))
        self.scorer = ThermalRiskScorer(self.classifier)

    def test_levels_exact_boundaries_and_clamping(self):
        scorer = ThermalRiskScorer(self.classifier, ThermalRiskConfig(
            temperature_weight=1, rise_rate_weight=0, classification_weight=0, trend_weight=0, hotspot_weight=0,
        ))
        for core, temp in enumerate((35, 58, 66, 74, 82, 90, 130)):
            self.monitor.update_temperature(core, temp)
        risks = scorer.calculate_all_core_risks()
        self.assertEqual([risk.risk_score for risk in risks], [0, 20, 40, 60, 80, 100, 100])
        self.assertEqual([risk.risk_level for risk in risks], [
            ThermalRiskLevel.LOW, *ThermalRiskLevel, ThermalRiskLevel.CRITICAL,
        ])

    def test_temperature_trend_and_hotspot_contributions(self):
        for core, previous in enumerate((90, 88, 87, 84, 65, 65)):
            self.monitor.update_temperature(core, previous, 0)
            self.monitor.update_temperature(core, 88 if core < 4 else 65, 1)
        cooling, stable, rising, rapid, warm, _ = self.scorer.calculate_all_core_risks()
        self.assertEqual(cooling.risk_score, stable.risk_score)
        self.assertGreater(cooling.risk_score, 50)
        self.assertGreater(rising.risk_score, stable.risk_score)
        self.assertGreater(rapid.risk_score, rising.risk_score)
        self.assertIs(rapid.risk_level, ThermalRiskLevel.CRITICAL)
        self.assertTrue(rapid.is_hotspot)
        self.assertFalse(warm.is_hotspot)
        self.assertAlmostEqual(sum(f.contribution for f in rapid.factors), rapid.risk_score)

    def test_cpu_summary_and_refresh(self):
        for core in range(5):
            self.monitor.update_temperature(core, 55, 0)
        self.monitor.update_temperature(3, 94, 1)
        report = self.scorer.analyze_cpu()
        self.assertIs(report.risk_level, ThermalRiskLevel.CRITICAL)
        self.assertEqual(report.highest_risk_core.core_id, 3)
        self.assertEqual(report.maximum_risk_score, 100)
        self.assertEqual(report.average_risk_score, 24)
        self.assertEqual(report.level_counts[ThermalRiskLevel.LOW], 4)
        self.assertEqual([core.core_id for core in self.scorer.get_cores_above_risk(80)], [3])
        self.monitor.update_temperature(3, 52, 2)
        self.assertIs(self.scorer.get_risk_level(3), ThermalRiskLevel.LOW)

    def test_missing_invalid_and_custom_configuration(self):
        self.assertIsNone(self.scorer.analyze_cpu().risk_level)
        self.assertIsNone(self.scorer.calculate_thermal_risk("missing"))
        with self.assertRaises(InvalidReadingError):
            self.monitor.update_temperature(0, float("nan"))
        self.monitor.update_temperature(0, 72)
        self.assertIsNone(self.scorer.calculate_thermal_risk(0).rise_rate)
        custom = ThermalRiskScorer(self.classifier, ThermalRiskConfig(level_thresholds=(1, 2, 3, 4)))
        self.assertIs(custom.get_risk_level(0), ThermalRiskLevel.CRITICAL)
        with self.assertRaises(ValueError):
            ThermalRiskConfig(trend_weight=-1)
        with self.assertRaises(ValueError):
            ThermalRiskConfig(level_thresholds=(20, 20, 60, 80))
