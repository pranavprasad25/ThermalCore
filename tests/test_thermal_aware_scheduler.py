import unittest

from src.scheduler import (CoreTelemetry, MigrationDecision, SchedulerConfig, SchedulerPolicy, SchedulingStatus,
                           SchedulableWorkload, ThermalAwareScheduler)


class TestThermalAwareScheduler(unittest.TestCase):
    def feed(self, scheduler, time, profiles):
        return scheduler.analyzer.analyze(time, {i: CoreTelemetry(t, u, 10) for i, (t, u) in enumerate(profiles)})

    def test_multiple_sources_select_safe_destinations_without_executing(self):
        scheduler = ThermalAwareScheduler()
        snapshot = self.feed(scheduler, 0, [(96, .8), (91, .8), (43, .3), (50, .3)])
        placements = {0: [SchedulableWorkload("a", .4)], 1: [SchedulableWorkload("b", .4)]}
        plan = scheduler.plan(snapshot, placements)
        self.assertIs(plan.system_status, SchedulingStatus.INTERVENTION_REQUIRED)
        self.assertEqual([move.assessment.source_core for move in plan.approved], [0, 1])
        self.assertEqual([move.priority for move in plan.approved], [1, 2])
        self.assertEqual({move.assessment.destination_core for move in plan.approved}, {2, 3})
        self.assertTrue(all(move.assessment.decision is MigrationDecision.APPROVED for move in plan.approved))
        self.assertEqual(placements[0][0].workload_id, "a")
        self.assertIs(scheduler.plan(snapshot, placements), plan)

    def test_policies_preserve_high_priority_work_and_cooldown(self):
        scheduler = ThermalAwareScheduler(config=SchedulerConfig(policy=SchedulerPolicy.PERFORMANCE_AWARE))
        placements = {0: [SchedulableWorkload("protected", .35, priority=4), SchedulableWorkload("flexible", .35),
                          SchedulableWorkload("pinned", .1, migratable=False)]}
        observations = [(94, .8), (42, .1)]
        first = scheduler.plan(self.feed(scheduler, 0, observations), placements)
        self.assertEqual(first.approved[0].assessment.workload.workload_id, "flexible")
        self.assertTrue(any(item.workload.workload_id == "pinned" for item in first.rejected))
        second = scheduler.plan(self.feed(scheduler, 1, observations), placements)
        self.assertTrue(all(item.assessment.workload.workload_id != "flexible" for item in second.approved))
        self.assertTrue(any("cooldown" in item.reasons[0] for item in second.rejected))
        scheduler.analyzer.reset()
        restarted = scheduler.plan(self.feed(scheduler, 0, observations), placements)
        self.assertEqual(restarted.approved[0].assessment.workload.workload_id, "flexible")

    def test_no_migration_for_normal_or_all_critical_cores(self):
        scheduler = ThermalAwareScheduler()
        task = SchedulableWorkload("a", .4)
        normal = scheduler.plan(self.feed(scheduler, 0, [(55, .6), (52, .3)]), {0: [task]})
        self.assertIs(normal.system_status, SchedulingStatus.NORMAL)
        critical = scheduler.plan(self.feed(scheduler, 1, [(88, .6), (90, .3)]), {0: [task]})
        self.assertIs(critical.system_status, SchedulingStatus.NO_APPROVED_MIGRATION)
        self.assertEqual(set(critical.unresolved_cores), {0, 1})
        self.assertEqual(critical.approved, ())

    def test_bad_placements_are_rejected(self):
        scheduler = ThermalAwareScheduler()
        snapshot = self.feed(scheduler, 0, [(88, .6), (52, .3)])
        task = SchedulableWorkload("dup", .3)
        with self.assertRaises(ValueError):
            scheduler.plan(snapshot, {0: [task], 1: [task]})
