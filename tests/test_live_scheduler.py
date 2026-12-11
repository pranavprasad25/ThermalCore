import unittest
from unittest.mock import Mock, patch

from src.hardware.live_scheduler import LiveWorkerScheduler, next_frame
from src.scheduler import CoreTelemetry


class Worker:
    def __init__(self):
        self.cpu = 2
        self.moves = []

    def running_cpu(self):
        return self.cpu

    def move_to(self, cpu):
        self.moves.append(cpu)
        self.cpu = cpu


class TestLiveWorkerScheduler(unittest.TestCase):
    def test_chooses_best_eligible_destination_beyond_the_original_pair(self):
        worker = Worker()
        controller = LiveWorkerScheduler(55, guarded_handoff=True)
        plan, _ = controller.decide(0, {
            2: CoreTelemetry(68, .8, None),
            4: CoreTelemetry(47, .40, None),
            6: CoreTelemetry(46, .25, None),
            8: CoreTelemetry(39, None, None),
            10: CoreTelemetry(44, .05, None),
        }, 2, .55, worker)
        self.assertTrue(plan.approved)
        self.assertEqual(worker.moves, [10])

    def test_measured_heat_triggers_move_then_next_plan_uses_new_owner_and_temperatures(self):
        controller = LiveWorkerScheduler(55)
        worker = Worker()
        for cycle, (first, second) in enumerate(((52, 48), (60, 47), (49, 53))):
            loads = (.7, .1) if cycle < 2 else (.1, .7)
            readings = {2: CoreTelemetry(first, loads[0], None), 4: CoreTelemetry(second, loads[1], None)}
            plan, reason = controller.decide(cycle, readings, worker.cpu, .45, worker)
            self.assertEqual(bool(plan.approved), cycle == 1)
            self.assertEqual(worker.cpu, 2 if cycle == 0 else 4)
            self.assertEqual(controller.last_handoff_us is not None, cycle == 1)
            if cycle == 1:
                assessment = plan.approved[0].assessment
                self.assertEqual(assessment.source_before, 60)
                self.assertEqual(assessment.destination_before, 47)
                self.assertGreater(assessment.marginal_source_power, 0)
                self.assertGreater(assessment.pair_peak_reduction, 0)
                self.assertLess(assessment.destination_after, 55)
        self.assertEqual(worker.moves, [4])
        self.assertEqual(plan.cycle, 2)
        self.assertEqual(plan.detection.snapshot.cores[1].telemetry.temperature, 53)
        self.assertIn("below", reason)

    def test_hot_source_without_destination_capacity_holds(self):
        worker = Worker()
        plan, _ = LiveWorkerScheduler(55).decide(0, {
            2: CoreTelemetry(65, .8, None), 4: CoreTelemetry(47, .8, None)
        }, 2, .45, worker)
        self.assertFalse(plan.approved)
        self.assertEqual(worker.moves, [])

    def test_near_threshold_destination_is_held_even_with_idle_capacity(self):
        controller = LiveWorkerScheduler(55, guarded_handoff=True)
        worker = Worker()
        plan, _ = controller.decide(0, {2: CoreTelemetry(68, .8, None),
                                        4: CoreTelemetry(52, .05, None)}, 2, .45, worker)
        self.assertFalse(plan.approved)
        self.assertEqual(worker.moves, [])
        self.assertIsNone(controller.last_handoff_us)

    def test_observed_hotspot_transfer_is_blocked_by_source_margin(self):
        controller = LiveWorkerScheduler(57, guarded_handoff=True)
        worker = Worker()
        plan, _ = controller.decide(0, {2: CoreTelemetry(57.5, .8, None),
                                        4: CoreTelemetry(50.5, .05, None)}, 2, .45, worker)
        self.assertFalse(plan.approved)
        self.assertEqual(worker.moves, [])
        self.assertIn("margin", plan.evaluations[0].selection.rejected[0].reason)

    def test_unconfirmed_move_does_not_record_completion(self):
        worker = Worker()
        worker.move_to = Mock()
        controller = LiveWorkerScheduler(55)
        with patch.object(controller.scheduler, "record_completion") as complete:
            with self.assertRaisesRegex(RuntimeError, "confirm"):
                controller.decide(0, {2: CoreTelemetry(65, .85, None), 4: CoreTelemetry(45, .1, None)},
                                  2, .45, worker)
            complete.assert_not_called()

    def test_unchanged_sensor_frame_cannot_drive_a_followup_decision(self):
        hardware = Mock()
        hardware.sample.return_value = ((55., 52.), (49, 10))
        with patch("src.hardware.live_scheduler.time.monotonic", side_effect=[1, 5]):
            with self.assertRaisesRegex(RuntimeError, "did not change"):
                next_frame(hardware, 2, hardware.sample.return_value)
