from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from examples.multicore_migration_demo import migration_scenario
from src.analysis.scheduling_metrics import compare_scheduling, measure_cycle
from src.scheduler import MigrationStatus, SchedulableWorkload
from src.simulation.multicore import MulticoreThermoShiftSimulation
from src.visualization.scheduling_dashboard import SchedulingDashboard


class TestSchedulingDashboard(unittest.TestCase):
    def test_metrics_are_paired_and_handle_missing_measurements(self):
        scheduled = migration_scenario()
        baseline = migration_scenario()
        run = scheduled.run(4)
        control = baseline.run(4, scheduling=False)
        config = scheduled.analyzer.config
        report = compare_scheduling(run, config, .9, control)
        self.assertGreater(report.peak_reduction, 0)
        self.assertAlmostEqual(report.peak_reduction, max(control[-1].temperature_after.values()) - max(run[-1].temperature_after.values()))
        self.assertEqual(report.completed_migrations, 1)
        self.assertAlmostEqual(report.migration_efficiency, report.peak_reduction / report.overhead_seconds)
        self.assertAlmostEqual(report.energy_change, sum(sum(a.estimated_power_after.values()) - sum(b.estimated_power_after.values())
                                                         for a, b in zip(run, control)))
        with self.assertRaises(ValueError):
            compare_scheduling(run, config, .9, control[1:])
        self.assertIsNone(compare_scheduling((), config, .9))
        missing = replace(run[0], temperature_after={}, utilization_after={}, estimated_power_after={})
        measured = measure_cycle(missing, config, .9, after=True)
        self.assertIsNone(measured.peak_temperature)
        self.assertIsNone(measured.total_power)

    def test_dashboard_controls_and_real_png_export(self):
        dashboard = SchedulingDashboard(migration_scenario(), migration_scenario(), steps=3)
        self.addCleanup(plt.close, dashboard.figure)
        self.assertIsNone(dashboard.comparison)
        dashboard.start()
        self.assertTrue(dashboard.running)
        dashboard.advance()
        dashboard.pause()
        self.assertFalse(dashboard.running)
        self.assertEqual(dashboard.comparison.completed_migrations, 1)
        self.assertIn("COMPLETED", " ".join(item.get_text() for item in dashboard.migrations.texts))
        dashboard._switch_view()
        self.assertEqual(dashboard.temperature.get_ylabel(), "CPU utilization (%)")
        dashboard.slider.set_val(2)
        self.assertEqual(len(dashboard.simulation.cycles), 3)
        dashboard.slider.set_val(0)
        self.assertEqual(dashboard.selected, 0)
        self.assertEqual(len(dashboard.simulation.cycles), 3)
        dashboard._switch_baseline()
        self.assertIsNone(dashboard.comparison.baseline)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "dashboard.png"
            dashboard.figure.savefig(output)
            self.assertGreater(output.stat().st_size, 5000)
        dashboard.reset()
        self.assertEqual(dashboard.simulation.cycles, ())
        self.assertEqual(dashboard.baseline.cycles, ())
        dashboard.advance()
        self.assertEqual(dashboard.comparison.completed_migrations, 1)

    def test_failed_execution_and_no_migration_are_reported_separately(self):
        def scenario():
            from src.workload import WorkloadProfile
            rising = SchedulableWorkload("rising", .42, profile=WorkloadProfile.from_step([(0, .42), (5, .78)]))
            return MulticoreThermoShiftSimulation({0: 94, 1: 44}, {
                0: (rising, SchedulableWorkload("small", .18, migratable=False)),
                1: (SchedulableWorkload("receiver", .2),),
            })

        dashboard = SchedulingDashboard(scenario(), scenario(), steps=2)
        self.addCleanup(plt.close, dashboard.figure)
        dashboard.advance()
        view = dashboard.simulation.cycles[0]
        self.assertTrue(view.plan.approved)
        self.assertIs(view.migrations[0].status, MigrationStatus.CANCELLED)
        self.assertEqual(dashboard.comparison.completed_migrations, 0)
        self.assertIn("CANCELLED", " ".join(item.get_text() for item in dashboard.migrations.texts))
        control = dashboard.baseline.cycles[0]
        self.assertEqual(control.migrations, ())
        self.assertIsNone(dashboard.comparison.migration_efficiency)
