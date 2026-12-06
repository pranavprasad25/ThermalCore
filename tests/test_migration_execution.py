import unittest
from unittest.mock import patch

from examples.multicore_migration_demo import migration_scenario
from src.scheduler import (CoreTelemetry, MigrationExecutor, MigrationStatus, SchedulableWorkload,
                           ThermalAwareScheduler, WorkloadPlacement)
from src.workload import WorkloadProfile


class TestMigrationExecution(unittest.TestCase):
    def setUp(self):
        self.scheduler = ThermalAwareScheduler()
        self.executor = MigrationExecutor(self.scheduler)
        self.assignments = {0: (SchedulableWorkload("a", .4), SchedulableWorkload("pinned", .4, migratable=False)),
                            1: (SchedulableWorkload("b", .2),)}

    def prepare(self, assignments=None):
        placement = WorkloadPlacement((0, 1), assignments or self.assignments)
        live = self.scheduler.analyzer.analyze(0, {0: CoreTelemetry(94, .8, 15), 1: CoreTelemetry(45, .2, 5)})
        return placement, live, self.scheduler.plan(live, placement.assignments())

    def test_completed_transfer_overhead_and_next_thermal_readings(self):
        simulation = migration_scenario()
        baseline = migration_scenario()
        normal = baseline.step(scheduling=False)
        first = simulation.step()
        completed, = first.migrations
        self.assertIs(completed.status, MigrationStatus.COMPLETED)
        self.assertEqual([phase.status for phase in completed.phases], [MigrationStatus.PENDING,
                         MigrationStatus.VALIDATING, MigrationStatus.IN_PROGRESS, MigrationStatus.COMPLETED])
        self.assertIn("encoder", first.assignments_after[1])
        self.assertNotIn("encoder", first.assignments_after[0])
        self.assertGreater(first.utilization_after[1], first.workload_after[1])
        self.assertGreater(completed.overhead_core_seconds, 0)
        self.assertLess(first.estimated_power_after[0], normal.estimated_power_after[0])
        self.assertLess(first.temperature_after[0], normal.temperature_after[0])
        next_tick = simulation.step()
        self.assertEqual(next_tick.snapshot.cores[0].telemetry.temperature, completed.temperatures_after[0])
        self.assertEqual(simulation.executor.history()[0], completed)

    def test_replay_and_restart_do_not_move_work_twice(self):
        placement, live, plan = self.prepare()
        first, = self.executor.execute(plan, live, placement, 1)
        self.assertIs(first.status, MigrationStatus.COMPLETED)
        duplicate, = self.executor.execute(plan, live, placement, 1)
        self.assertIs(duplicate.status, MigrationStatus.CANCELLED)
        self.assertEqual(first.distribution_after, duplicate.distribution_after)
        self.scheduler.analyzer.reset()
        restarted = self.scheduler.analyzer.analyze(0, {0: CoreTelemetry(94, .8, 15), 1: CoreTelemetry(45, .2, 5)})
        rejected, = self.executor.execute(plan, restarted, placement, 1)
        self.assertIn("stale", rejected.reason)

    def test_revalidates_unavailable_hot_or_stale_destination(self):
        for time, dest in ((.5, CoreTelemetry(45, .2, 5, False)), (.5, CoreTelemetry(85, .2, 5)), (3, CoreTelemetry(45, .2, 5))):
            self.scheduler.analyzer.reset()
            placement, _, plan = self.prepare()
            live = self.scheduler.analyzer.analyze(time, {0: CoreTelemetry(94, .8, 15), 1: dest})
            rejected, = self.executor.execute(plan, live, placement, 1)
            self.assertIs(rejected.status, MigrationStatus.CANCELLED)
            self.assertEqual(rejected.distribution_before, rejected.distribution_after)

    def test_profile_capacity_and_failed_validation_leave_owner_unchanged(self):
        workload = SchedulableWorkload("a", .4, profile=WorkloadProfile.from_step([(0, .4), (5, .78)]))
        placement, live, plan = self.prepare({0: (workload,), 1: (SchedulableWorkload("b", .2),)})
        cancelled, = self.executor.execute(plan, live, placement, 1)
        self.assertIn("profile", cancelled.reason)
        self.assertEqual(placement.distribution()[0], ("a",))

        self.scheduler.analyzer.reset()
        placement, live, plan = self.prepare()
        with patch.object(self.scheduler.calculator, "evaluate", side_effect=RuntimeError("model unavailable")):
            failed, = self.executor.execute(plan, live, placement, 1)
        self.assertIs(failed.status, MigrationStatus.FAILED)
        self.assertEqual(failed.distribution_before, failed.distribution_after)

    def test_batch_keeps_first_success_when_second_revalidation_fails(self):
        a, b = SchedulableWorkload("a", .42), SchedulableWorkload("b", .4)
        placement = WorkloadPlacement((0, 1, 2, 3), {0: (a,), 1: (b,)})
        live = self.scheduler.analyzer.analyze(0, {0: CoreTelemetry(96, .82, 15), 1: CoreTelemetry(91, .8, 14),
                                                   2: CoreTelemetry(45, 0, 5), 3: CoreTelemetry(49, 0, 5)})
        plan = self.scheduler.plan(live, placement.assignments())
        destination = plan.approved[1].assessment.destination_core
        # Mark the second source unavailable, even if both proposed the same receiver.
        revised = self.scheduler.analyzer.analyze(.25, {0: CoreTelemetry(96, .82, 15), 1: CoreTelemetry(91, .8, 14, False),
                                                        2: CoreTelemetry(45, 0, 5), 3: CoreTelemetry(49, 0, 5)})
        first, second = self.executor.execute(plan, revised, placement, 1)
        self.assertIs(first.status, MigrationStatus.COMPLETED)
        self.assertIs(second.status, MigrationStatus.CANCELLED)
        self.assertIn("b", placement.distribution()[1])
        self.assertIn(destination, placement.distribution())
