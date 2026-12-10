import struct
import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from examples.hardware_migration_demo import check_sensor_mapping
from examples.windows_cpu_topology import calibrated_cpus, report, verification_pairs
from src.hardware.windows import (
    CoreTempData, CoreTempExtendedData, Processor, WindowsHardware,
    _decode_cpu_sets, core_temp_channels, select_pair,
)


class TestHardwareMigration(unittest.TestCase):
    def test_calibration_includes_other_efficiency_classes_and_excludes_unverified_cores(self):
        source = Processor(0, 0, 1, True, False)
        sibling = Processor(1, 0, 1, True, False)
        partner = Processor(2, 2, 1, True, False)
        efficient = Processor(4, 4, 0, True, False)
        noisy = Processor(6, 6, 0, True, False)
        excluded = Processor(8, 8, 0, False, False)
        topology = (source, sibling, partner, efficient, noisy, excluded)
        successful = ({0, 2}, {0, 4})
        with patch("examples.windows_cpu_topology.verify_mapping",
                   side_effect=lambda _hw, pair, _file, **_opts: int(set(pair) not in successful)) as verify:
            self.assertEqual(calibrated_cpus(Mock(), topology, (source, partner), all_cores=True),
                             {0: 0, 2: 1, 4: 2})
        self.assertTrue(all(1 not in call.args[1] and 8 not in call.args[1] for call in verify.call_args_list))

    def test_cpu_set_fields_stay_within_their_record(self):
        known = struct.pack("<IIIH6B", 20, 0, 42, 0, 3, 1, 0, 0, 2, 1)
        unknown = struct.pack("<II", 8, 99)
        self.assertEqual(_decode_cpu_sets(unknown + known, 1 << 3), [Processor(3, 1, 2, True, True)])
        for data in (known[:-1], known + b"\0", struct.pack("<II", 0, 99), struct.pack("<II", 8, 0) + known):
            with self.subTest(data=data), self.assertRaises(ValueError):
                _decode_cpu_sets(data, 1 << 3)

    def test_extended_packet_reports_clocks_and_optional_power(self):
        packet = bytearray(4740)
        struct.pack_into("<IIff", packet, 1536, 2, 1, 49, 52)
        struct.pack_into("<f", packet, 2576, 100)
        struct.pack_into("<BBBBI", packet, 2684, 0, 0, 1, 1, 2)
        struct.pack_into("<f", packet, 3204, 14.5)
        struct.pack_into("<ff", packet, 3716, 31, 0)
        data = CoreTempExtendedData.from_buffer_copy(packet)
        telemetry = data.telemetry(2)
        self.assertEqual(telemetry.clock_mhz, (3100, None))
        self.assertEqual(telemetry.package_watts, 14.5)
        data.power = 0
        self.assertIsNone(data.telemetry(2).package_watts)

    def test_report_uses_logical_load_for_sibling_headroom(self):
        hardware = Mock()
        hardware.processors.return_value = [Processor(0, 0, 1, True, False), Processor(1, 0, 1, True, False),
                                            Processor(2, 2, 1, True, False)]
        hardware.sample.return_value = ((51., 45.), (50, 12))
        output = StringIO()
        with patch("examples.windows_cpu_topology.time.sleep"), redirect_stdout(output), patch(
            "examples.windows_cpu_topology.logical_cpu_loads",
            return_value=nullcontext(lambda: {0: .8, 1: .2, 2: .12}),
        ):
            self.assertEqual(report(hardware, False), 0)
        rows = [line.split() for line in output.getvalue().splitlines() if "candidate" in line]
        self.assertEqual([row[0] for row in rows], ["0", "0", "1"])
        self.assertEqual([row[-1] for row in rows], ["10.0%", "70.0%", "78.0%"])

    def test_sensor_ordinals_group_siblings_and_preserve_ineligible_core_slot(self):
        cpus = [Processor(5, 4, 0, True, False), Processor(0, 0, 1, False, False),
                Processor(2, 2, 1, True, False), Processor(1, 0, 1, False, False),
                Processor(4, 4, 0, True, False)]
        self.assertEqual(core_temp_channels(cpus), {0: 0, 2: 1, 4: 2})
        self.assertEqual(list(verification_pairs(cpus)), [])

    def test_mapping_probes_cover_odd_class_sizes_with_distinct_eligible_cores(self):
        cpus = [Processor(i, i // 2, 1, True, False) for i in range(6)]
        cpus += [Processor(i, i, 0, True, False) for i in (6, 7)]
        pairs = list(verification_pairs(cpus))
        self.assertEqual({p.physical for pair in pairs for p in pair}, {0, 1, 2, 6, 7})
        for a, b in pairs:
            self.assertNotEqual(a.physical, b.physical)
            self.assertEqual(a.efficiency, b.efficiency)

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
