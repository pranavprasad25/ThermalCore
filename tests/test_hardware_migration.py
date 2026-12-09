import struct
import unittest
from unittest.mock import Mock

from examples.hardware_migration_demo import check_sensor_mapping
from src.hardware.windows import CoreTempData, Processor, WindowsHardware, select_pair


class TestHardwareMigration(unittest.TestCase):
    def test_core_temp_layout_and_units(self):
        # Build an SDK-layout packet independently of the decoder, including non-zero
        # surrounding fields so an offset error cannot yield two plausible readings.
        packet = bytearray(2692)
        struct.pack_into("<II", packet, 0, 85, 12)
        struct.pack_into("<IIff", packet, 1536, 2, 1, 104, 122)
        struct.pack_into("<BBBBI", packet, 2684, 1, 0, 1, 1, 2)
        data = CoreTempData.from_buffer_copy(packet)
        self.assertEqual(data.readings(2), ((40, 50), (85, 12)))
        with self.assertRaises(ValueError):
            data.readings(3)
        data.delta = 1
        with self.assertRaises(ValueError):
            data.readings(2)

    def test_pair_excludes_siblings_and_unavailable_processors(self):
        cpus = [Processor(0, 0, 1, True, False), Processor(1, 0, 1, True, False),
                Processor(2, 2, 1, False, False), Processor(3, 3, 0, True, False),
                Processor(4, 4, 1, True, True)]
        self.assertEqual(select_pair(cpus), (cpus[0], cpus[4]))
        for pair in ((0, 1), (0, 2), (0, 3)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                select_pair(cpus, pair)

    def test_mapping_requires_two_distinct_load_responses(self):
        before, after = [(60, 5, 12)] * 4, [(10, 55, 10)] * 4
        self.assertTrue(check_sensor_mapping(before, after, 0, 1))
        self.assertFalse(check_sensor_mapping(before, after, 1, 0))
        self.assertFalse(check_sensor_mapping(before, before, 0, 1))
        self.assertFalse(check_sensor_mapping([(60, 5, 59)] * 4, after, 0, 1))

    def test_failure_after_move_restores_original_thread_mask(self):
        hardware = WindowsHardware.__new__(WindowsHardware)
        hardware._set_mask = Mock(side_effect=[0b1111, 0b1, 0b100])
        with self.assertRaises(RuntimeError):
            with hardware.pinned(0):
                hardware.move_to(2)
                raise RuntimeError("sensor disappeared")
        self.assertEqual([call.args[0] for call in hardware._set_mask.call_args_list],
                         [0b1, 0b100, 0b1111])
