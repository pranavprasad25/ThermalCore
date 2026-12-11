import os
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.multicore_migration_demo import heating_scenario, migration_scenario
from src.hardware.host import available_cpu_count
from src.hardware.linux import LinuxWorker, cpu_counters, sensor_cores, temperatures, utilization


class TestLaptopPortability(unittest.TestCase):
    def test_scenarios_resize_and_single_core_holds(self):
        for scenario in (heating_scenario, migration_scenario):
            for count in (1, 2, 12, 32):
                with self.subTest(scenario=scenario.__name__, cores=count):
                    sim = scenario(count)
                    cycle = sim.step()
                    self.assertEqual(set(cycle.temperature_after), set(range(count)))
                    if count == 1:
                        self.assertFalse(cycle.migrations)

    def test_cpu_count_honors_restricted_affinity_and_unknown_host(self):
        with patch.object(os, "sched_getaffinity", create=True, return_value={3, 5}):
            self.assertEqual(available_cpu_count(), 2)
        with patch.object(os, "sched_getaffinity", create=True, side_effect=OSError), \
                patch("sys.platform", "darwin"), patch.object(os, "cpu_count", return_value=None), \
                patch.object(os, "process_cpu_count", create=True, return_value=None):
            self.assertEqual(available_cpu_count(), 1)

    def test_terminal_launcher_without_site_packages_from_unrelated_directory(self):
        script = Path(__file__).resolve().parents[1] / "thermoshift.py"
        with TemporaryDirectory() as directory:
            run = subprocess.run([sys.executable, "-B", "-S", str(script), "simulate", "--cores", "2",
                                  "--trace", "--cycle", "0"], cwd=directory, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("2 modeled core(s)", run.stdout)
        self.assertIn("Core 1 |", run.stdout)
        self.assertNotIn("Core 2 |", run.stdout)

    def test_python_310_dashboard_points_to_supported_graphics(self):
        from examples.scheduling_dashboard_demo import main

        for option in (["--show"], ["--output", "dashboard.png"]):
            with self.subTest(option=option), patch.object(sys, "version_info", (3, 10)), redirect_stderr(StringIO()) as error:
                with self.assertRaises(SystemExit) as rejected:
                    main(option)
                self.assertEqual(rejected.exception.code, 2)
                self.assertIn("Python 3.11 or newer", error.getvalue())

    def test_linux_joins_sparse_core_ids_to_sensors_and_skips_siblings(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            hwmon = root / "class/hwmon/hwmon3"
            hwmon.mkdir(parents=True)
            (hwmon / "name").write_text("coretemp")
            for index, label in [(1, "Package id 1"), (2, "Core 7"), (5, "Core 3"), (8, "Core 11")]:
                (hwmon / f"temp{index}_label").write_text(label)
                (hwmon / f"temp{index}_input").write_text(str(40000 + index * 1000))
            for cpu, core in [(2, 3), (4, 3), (6, 7), (9, 11)]:
                topology = root / f"devices/system/cpu/cpu{cpu}/topology"
                topology.mkdir(parents=True)
                (topology / "core_id").write_text(str(core))
                (topology / "physical_package_id").write_text("1")
            self.assertEqual(temperatures(sensor_cores({2, 4, 6, 9}, root)), {2: 45, 6: 42, 9: 48})
            with self.assertRaisesRegex(ValueError, "two eligible"):
                sensor_cores({2, 4}, root)
            (hwmon / "temp2_label").unlink()
            with self.assertRaisesRegex(ValueError, "coretemp"):
                sensor_cores({2, 4, 6}, root)

    def test_linux_counter_interval_and_guest_exclusion(self):
        with TemporaryDirectory() as directory:
            stat = Path(directory) / "stat"
            stat.write_text("cpu7 10 0 0 10 0 0 0 0 10 0\n")
            before = cpu_counters({7}, stat)
            stat.write_text("cpu7 16 0 0 12 2 0 0 0 16 0\n")
            current = cpu_counters({7}, stat)
            self.assertEqual(utilization(before, current), {7: .6})
            with self.assertRaisesRegex(ValueError, "invalid"):
                utilization(current, current)
            with self.assertRaisesRegex(ValueError, "disappeared"):
                cpu_counters({6}, stat)

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux affinity")
    def test_linux_thread_pinning_restores_real_affinity_on_error(self):
        original = os.sched_getaffinity(0)
        cpu = min(original)
        worker = LinuxWorker()
        with self.assertRaisesRegex(RuntimeError, "stop"):
            with worker.pinned(cpu):
                self.assertEqual(worker.running_cpu(), cpu)
                self.assertEqual(os.sched_getaffinity(0), {cpu})
                raise RuntimeError("stop")
        self.assertEqual(os.sched_getaffinity(0), original)
