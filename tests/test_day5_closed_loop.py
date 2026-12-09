"""Exercise all seven Day 5 tasks through the dashboard's real simulation loop."""

import math
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from examples.multicore_migration_demo import heating_scenario
from src.scheduler import HotCoreStatus, MigrationDecision, MigrationStatus, SchedulingStatus
from src.visualization.scheduling_dashboard import SchedulingDashboard


class TestDay5ClosedLoop(unittest.TestCase):
    def test_overheating_migration_changes_the_next_scheduling_decision(self):
        scheduled, control = heating_scenario(), heating_scenario()
        dashboard = SchedulingDashboard(scheduled, control, steps=3)
        self.addCleanup(plt.close, dashboard.figure)
        dashboard.select(1)
        warmup, intervention = scheduled.cycles
        config = scheduled.analyzer.config

        self.assertTrue(all(core.status is HotCoreStatus.SAFE for core in warmup.detection.cores))
        self.assertIs(warmup.plan.system_status, SchedulingStatus.NORMAL)
        self.assertEqual(warmup.migrations, ())
        self.assertEqual(warmup.temperature_after, control.cycles[0].temperature_after)
        source, = intervention.detection.prioritized_cores
        self.assertEqual(source.core_id, 0)
        self.assertEqual(source.core.telemetry.temperature, warmup.temperature_after[0])
        self.assertGreater(source.core.telemetry.temperature, config.overheating_temperature)
        self.assertIs(source.status, HotCoreStatus.CRITICAL)

        self.assertIs(intervention.plan.system_status, SchedulingStatus.INTERVENTION_REQUIRED)
        move, = intervention.plan.approved
        assessment = move.assessment
        evaluation = next(e for e in intervention.plan.evaluations if e.workload_id == "encoder")
        self.assertEqual(evaluation.selection.selected.core.core_id, 1)
        self.assertEqual([r.core_id for r in evaluation.selection.rejected], [2])
        self.assertIn(assessment, evaluation.assessments)
        self.assertIs(assessment.decision, MigrationDecision.APPROVED)
        self.assertGreater(assessment.pair_peak_reduction, 0)
        record, = intervention.migrations
        self.assertEqual(record.planned, move)
        self.assertIs(record.status, MigrationStatus.COMPLETED)
        self.assertEqual(intervention.assignments_before, control.cycles[1].assignments_after)
        self.assertEqual(intervention.assignments_after[0], ("service",))
        self.assertCountEqual(intervention.assignments_after[1], ("encoder", "indexer"))
        self.assertEqual(intervention.assignments_after[2], ("background",))

        # Check the interval's watts and analytical RC result against the new loads.
        decay = math.exp(-scheduled.timestep / (config.thermal_resistance * config.thermal_capacitance))
        for core, load in ((0, .55), (1, .50)):
            with self.subTest(core=core):
                start = warmup.temperature_after[core]
                self.assertAlmostEqual(intervention.workload_after[core], load)
                utilization = intervention.utilization_after[core]
                self.assertGreater(utilization, load)  # Both ends pay migration overhead.
                watts = scheduled.model.estimate_power(utilization, start).total_power
                self.assertAlmostEqual(intervention.estimated_power_after[core], watts)
                steady = config.ambient_temperature + config.thermal_resistance * watts
                self.assertAlmostEqual(intervention.temperature_after[core], steady + (start - steady) * decay)
        no_move = control.cycles[1]
        self.assertLess(intervention.estimated_power_after[0], no_move.estimated_power_after[0])
        self.assertGreater(intervention.estimated_power_after[1], no_move.estimated_power_after[1])
        self.assertGreater(intervention.temperature_after[1], no_move.temperature_after[1])
        self.assertEqual(record.temperatures_after, intervention.temperature_after)
        self.assertAlmostEqual(dashboard.comparison.peak_reduction,
                               no_move.temperature_after[0] - intervention.temperature_after[0])

        dashboard.advance()
        response = scheduled.cycles[2]
        self.assertEqual(response.snapshot.time, intervention.end_time)
        self.assertEqual(response.assignments_before, intervention.assignments_after)
        for core in response.snapshot.cores:
            self.assertEqual(core.telemetry.temperature, intervention.temperature_after[core.core_id])
            self.assertAlmostEqual(core.telemetry.utilization, intervention.workload_after[core.core_id])
        self.assertIn((0, HotCoreStatus.WARNING), [(c.core_id, c.status) for c in response.detection.transitions])
        self.assertIs(response.plan.system_status, SchedulingStatus.NORMAL)
        self.assertEqual(response.plan.approved, ())
        self.assertEqual(response.migrations, ())
        still_hot, = control.cycles[2].detection.prioritized_cores
        self.assertEqual((still_hot.core_id, still_hot.status), (0, HotCoreStatus.CRITICAL))
        self.assertEqual(dashboard.comparison.completed_migrations, 1)
        line = next(line for line in dashboard.temperature.lines if line.get_label() == "Core 0")
        self.assertEqual(list(line.get_ydata()), [59, *(c.temperature_after[0] for c in scheduled.cycles)])
