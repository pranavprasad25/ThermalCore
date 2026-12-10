import unittest
from unittest.mock import Mock

from src.hardware.cooler_core_hints import CoolerCoreHints
from src.hardware.windows import Processor, WindowsHardware


class TestCoolerCoreHints(unittest.TestCase):
    def setUp(self):
        self.set_preferred = Mock()
        self.hints = CoolerCoreHints([
            Processor(0, 0, 1, True, False),
            Processor(1, 0, 1, True, False),
            Processor(4, 4, 1, True, False),
            Processor(5, 4, 1, True, False),
            Processor(8, 8, 0, True, False),
        ], {0: 0, 4: 1, 8: 2}, 51, self.set_preferred)

    def test_hint_uses_same_class_and_confirms_target_sibling(self):
        temperatures = (57., 52., 47.)
        action, _ = self.hints.decide(1, 1, temperatures, temperatures, 1,
                                      {0: 0, 4: .1, 5: .2, 8: 0})
        self.assertEqual(action, "HINT")
        self.set_preferred.assert_called_once_with(4)
        self.assertEqual(self.hints.observe(1.4, 8)[0], "")
        self.assertEqual(self.hints.observe(1.5, 5)[0], "OBSERVED")
        self.set_preferred.assert_called_with(None)
        self.assertEqual(self.hints.observe(1.6, 4)[0], "")

    def test_missing_or_warming_target_cannot_get_hint(self):
        temperatures = (56., 53., 45.)
        self.assertEqual(self.hints.decide(1, 0, temperatures, temperatures, 1, {8: 0})[0], "HOLD")
        self.assertEqual(self.hints.decide(1, 0, temperatures, (56., 50., 45.), 1, {4: .1})[0], "HOLD")
        self.set_preferred.assert_not_called()

    def test_expired_hint_is_cleared_without_counting_placement(self):
        temperatures = (57., 52., 47.)
        self.assertEqual(self.hints.decide(1, 0, temperatures, temperatures, 1, {4: .1})[0], "HINT")
        self.assertEqual(self.hints.observe(3.3, 4)[0], "EXPIRED")
        self.set_preferred.assert_called_with(None)

    def test_windows_restores_original_preference_after_failure(self):
        hardware = WindowsHardware.__new__(WindowsHardware)
        hardware._set_ideal_cpu = Mock(return_value=7)
        with self.assertRaises(RuntimeError):
            with hardware.preferred_cpu() as prefer:
                prefer(4)
                raise RuntimeError("sampling failed")
        self.assertEqual([call.args[0] for call in hardware._set_ideal_cpu.call_args_list], [64, 4, 7])
