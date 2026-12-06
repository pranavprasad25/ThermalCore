import unittest

from src.scheduler import (CoreOperatingModel, CoreTelemetry, DestinationConfig, DestinationSelector,
                           DestinationStatus, HotCoreDetector, ThermalStateAnalyzer)
from src.thermal import ThermalModel


class TestDestinationSelector(unittest.TestCase):
    def report(self, readings):
        snapshot = ThermalStateAnalyzer().analyze(0, {i: CoreTelemetry(*reading) for i, reading in enumerate(readings)})
        return HotCoreDetector().detect(snapshot)

    def test_capacity_outweighs_coldest_core_and_preserves_alternatives(self):
        report = self.report([(84, .65, 12), (39, .85, 13), (52, .2, 6), (57, .3, 7)])
        selection = DestinationSelector().select(report, 0, .2)
        self.assertIs(selection.status, DestinationStatus.SELECTED)
        self.assertEqual(selection.selected.core.core_id, 2)
        self.assertEqual(selection.alternatives[0].core.core_id, 3)
        self.assertIn("capacity", selection.rejected[0].reason)
        self.assertGreater(selection.selected.thermal_headroom, 0)

    def test_unsafe_projection_and_missing_or_inactive_measurements(self):
        model = CoreOperatingModel(ThermalModel(thermal_resistance=10, thermal_capacitance=1))
        selector = DestinationSelector(model=model, config=DestinationConfig(projection_horizon=20))
        report = self.report([(84, .8, 15), (65, .2, 5), (50, None, 4), (50, .2, 4, False)])
        selection = selector.select(report, 0, .6)
        self.assertIs(selection.status, DestinationStatus.NO_DESTINATION)
        self.assertIn("Projected temperature", selection.rejected[0].reason)
        self.assertEqual(len(selection.rejected), 3)
        self.assertIsNone(selector.select(report, 0, None).selected)

    def test_prioritized_sources_cannot_reuse_capacity_and_new_batch_resets(self):
        report = self.report([(93, .8, 17), (84, .7, 12), (44, .3, 5), (50, .3, 6)])
        selector = DestinationSelector()
        for _ in range(2):
            first, second = selector.recommend_all(report, {0: .4, 1: .4})
            self.assertEqual((first.source_core, second.source_core), (0, 1))
            self.assertEqual((first.selected.core.core_id, second.selected.core.core_id), (2, 3))
            self.assertAlmostEqual(first.selected.available_capacity, .2)
