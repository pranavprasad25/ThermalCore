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
