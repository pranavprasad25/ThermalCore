import unittest
from unittest.mock import patch

import thermoshift
from src.hardware.thermal_placement import ThermalPlacement
from src.hardware.windows import Processor


class Worker:
    def __init__(self):
        self.cpu = 0

    def running_cpu(self):
        return self.cpu

    def move_to(self, cpu):
        self.cpu = cpu


class TestThermalPlacement(unittest.TestCase):
    def test_live_launcher_passes_the_opt_in_policy_to_windows(self):
        with patch("thermoshift.sys.platform", "win32"), \
                patch("src.hardware.windows.WindowsHardware") as hardware, \
                patch("examples.live_scheduler_demo.run", return_value=0) as run:
            self.assertEqual(thermoshift.main(["live", "--thermal-placement", "--cycles", "3"]), 0)
        run.assert_called_once_with(hardware.return_value, None, 70, 3, None,
                                    full_window=False, thermal_placement=True)

    def setUp(self):
        topology = [Processor(cpu, cpu, 1 if cpu < 3 else 0, True, False) for cpu in range(5)]
        self.policy = ThermalPlacement(topology, {cpu: cpu for cpu in range(5)}, topology[0], 70, (56, 50, 51, 50, 50))
        self.worker = Worker()

    def test_chooses_idle_same_class_core_and_respects_cooldown(self):
        action, _ = self.policy.decide(1, 0, (68, 50, 53, 45, 48), {0: .9, 1: .60, 2: .1, 3: .01}, self.worker)
        self.assertEqual(action, "MOVE")
        self.assertEqual(self.worker.running_cpu(), 2)
        self.assertGreaterEqual(self.policy.last_decision_to_placement_us, self.policy.last_handoff_us)
        action, _ = self.policy.decide(1.5, 2, (51, 52, 68, 45, 48), {0: .05, 1: .04, 2: .9}, self.worker)
        self.assertEqual(action, "HOLD")
        self.assertIsNone(self.policy.last_handoff_us)

    def test_holds_when_the_worker_is_cooler_than_the_chip_peak(self):
        action, _ = self.policy.decide(1, 0, (64, 50, 52, 71, 48), {0: .9, 1: .03, 2: .05}, self.worker)
        self.assertEqual(action, "HOLD")

    def test_cool_start_allows_an_earlier_intervention(self):
        self.assertEqual(self.policy.trigger_c, 59)
        action, _ = self.policy.decide(1, 0, (59, 49, 52, 50, 48),
                                       {0: .85, 1: .02, 2: .01}, self.worker)
        self.assertEqual(action, "MOVE")
        self.assertEqual(self.worker.running_cpu(), 1)

    def test_warming_penalty_prefers_stable_destination(self):
        loads = {0: .9, 1: .05, 2: .05}
        self.policy.decide(1, 0, (58, 45, 56, 45, 48), loads, self.worker)
        action, _ = self.policy.decide(2, 0, (69, 54, 56, 45, 48), loads, self.worker)
        self.assertEqual(action, "MOVE")
        self.assertEqual(self.worker.running_cpu(), 2)
