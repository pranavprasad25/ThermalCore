import unittest

from src.scheduler import (CoreTelemetry, DestinationSelector, HotCoreDetector, MigrationBenefitCalculator,
                           MigrationBenefitConfig, MigrationDecision, SchedulableWorkload, ThermalStateAnalyzer)
from src.workload import WorkloadProfile


class TestMigrationBenefit(unittest.TestCase):
    def setUp(self):
        self.analyzer = ThermalStateAnalyzer()
        self.detector = HotCoreDetector()
        self.selector = DestinationSelector()
        self.calculator = MigrationBenefitCalculator(self.selector)

    def feed(self, time, temperatures):
        readings = {i: CoreTelemetry(temp, util, 10) for i, (temp, util) in enumerate(temperatures)}
        return self.detector.detect(self.analyzer.analyze(time, readings))

    def test_approved_projection_and_rejected_or_conditional_costs(self):
        report = self.feed(0, [(90, .8), (45, .15)])
        selection = self.selector.select(report, 0, .4)
        workload = SchedulableWorkload("hot", .4)
        result = self.calculator.evaluate(report, selection, workload)
        self.assertIs(result.decision, MigrationDecision.APPROVED)
        self.assertGreater(result.source_reduction, 0)
        self.assertGreater(result.pair_peak_reduction, 0)
        self.assertGreater(result.marginal_source_power, 0)
        self.assertLess(result.destination_after, self.selector.thermal_limit)
        self.assertEqual(report.cores[0].core.telemetry.temperature, 90)

        burden = SchedulableWorkload("expensive", .4, migration_scale=100)
        self.assertIs(self.calculator.evaluate(report, selection, burden).decision, MigrationDecision.REJECTED)
        strict = MigrationBenefitCalculator(self.selector, MigrationBenefitConfig(min_temperature_reduction=99))
        self.assertIs(strict.evaluate(report, selection, workload).decision, MigrationDecision.CONDITIONAL)

    def test_batch_keeps_capacity_and_rejects_repeated_workload(self):
        report = self.feed(0, [(96, .8), (91, .8), (42, .3)])
        a, b = SchedulableWorkload("a", .4), SchedulableWorkload("b", .4)
        results = self.calculator.evaluate_batch(report, [(1, b), (0, a), (0, a)])
        self.assertEqual([result.decision for result in results], [MigrationDecision.APPROVED,
                         MigrationDecision.REJECTED, MigrationDecision.REJECTED])
        self.assertIn("already", results[1].reasons[0])
        self.assertIn("No destination", results[2].reasons[0])

    def test_no_action_for_cooling_and_stale_candidate_rejected(self):
        first = self.feed(0, [(79, .8), (45, .15)])
        selection = self.selector.select(first, 0, .4)
        next_tick = self.feed(1, [(73, .8), (45, .15)])
        workload = SchedulableWorkload("a", .4, profile=WorkloadProfile.from_step([(0, .4), (5, .2)]))
        self.assertIs(self.calculator.evaluate(next_tick, selection, workload).decision, MigrationDecision.REJECTED)
        refreshed = self.selector.select(next_tick, 0, .4)
        self.assertIs(self.calculator.evaluate(next_tick, refreshed, workload).decision, MigrationDecision.NO_ACTION)
        self.assertIs(self.calculator.evaluate(next_tick, refreshed, None).decision, MigrationDecision.REJECTED)
