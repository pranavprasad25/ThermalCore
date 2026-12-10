from contextlib import redirect_stdout
import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.analysis.performance_report import live_report, main, sample_report, trial_report


class TestPerformanceReport(unittest.TestCase):
    def test_optimized_benchmark_reports_both_paired_comparisons(self):
        rows = self.trials()
        for row in rows:
            if row["mode"] == "ThermoShift":
                row["mode"] = "All-core"
        rows.extend(dict(row, mode="Optimized", peak_C=59, elapsed_s=7) for row in rows[:2] if row["mode"] == "Windows")
        rows.append(dict(rows[2], mode="Optimized", peak_C=58, elapsed_s=10))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "trials.csv"
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(rows)
            output = self.summary(main, [str(path)])
        self.assertIn("Optimized vs Windows", output)
        self.assertIn("Optimized vs All-core", output)
        self.assertEqual(output.count("2 equal-work pairs"), 2)
    def test_linux_live_csv_can_be_analyzed_with_the_portable_command(self):
        from examples import linux_live_scheduler as linux
        from contextlib import nullcontext

        worker = Mock()
        worker.pinned.return_value = nullcontext()
        worker.running_cpu.return_value = 4
        trace = StringIO()
        with patch.object(linux.os, "sched_getaffinity", create=True, return_value={4, 8}), \
                patch.object(linux, "sensor_cores", return_value={4: "a", 8: "b"}), \
                patch.object(linux, "LinuxWorker", return_value=worker), \
                patch.object(linux, "temperatures", return_value={4: 50, 8: 45}), \
                patch.object(linux, "cpu_counters", side_effect=[{4: (10, 2), 8: (10, 9)}, {4: (20, 4), 8: (20, 18)}]), \
                patch.object(linux.time, "monotonic", side_effect=[0, 0, .6, .7, 1]), \
                patch.object(linux.time, "sleep"), redirect_stdout(StringIO()):
            self.assertEqual(linux.run(70, 1, trace), 0)
        trace.seek(0)
        self.assertIn("0 moves in 1 recorded decisions", self.summary(live_report, list(csv.DictReader(trace))))

    def summary(self, function, *args):
        output = StringIO()
        with redirect_stdout(output):
            function(*args)
        return output.getvalue()

    def trials(self):
        rows = []
        for pair, windows, shift, moves in [(1, 8, 10, 1), (2, 12, 20, 0)]:
            for mode, seconds, count in [("Windows", windows, 0), ("ThermoShift", shift, moves)]:
                rows.append(dict(pair=pair, mode=mode, sha256="equal", bytes_hashed=1024,
                                 elapsed_s=seconds, peak_C=60, moves=count))
        return rows

    def test_elapsed_weighted_rate_includes_zero_move_trials(self):
        rows = self.trials()
        result = self.summary(trial_report, rows)
        self.assertIn("2.00/min", result)
        self.assertIn("1/2 trials with zero", result)
        for invalid in (rows[:-1], rows + rows[:1]):
            with self.assertRaises(ValueError):
                self.summary(trial_report, invalid)

    def test_energy_keeps_unsampled_tails_out_and_missing_power_unknown(self):
        rows = self.trials()
        samples = []
        for row in rows:
            for t in (1, 3):
                samples.append(dict(pair=row["pair"], mode=row["mode"], elapsed_s=t,
                                    package_watts="10" if row["mode"] == "Windows" else "",
                                    action="MOVE" if row["moves"] and t == 1 else ""))
        result = self.summary(sample_report, rows, samples)
        self.assertIn("Windows package energy, first to last sample: mean 20.00 J/trial (20.0%", result)
        self.assertNotIn("ThermoShift package energy", result)
        with self.assertRaisesRegex(ValueError, "counts disagree"):
            self.summary(sample_report, rows, samples[:2] + samples[3:])

    def test_forecast_scored_at_horizon_and_censored_on_new_move_or_late_sample(self):
        first = dict(elapsed_s=1, action="MOVE", owner_before="4", observed_after="2", projection_horizon_s="10",
                     projected_source_C=60, projected_destination_C=55, hot_c=60, cpu4_C=64, cpu2_C=53)
        hold = dict(elapsed_s=2, action="HOLD", owner_before="2", observed_after="2", cpu4_C=59, cpu2_C=56)
        last = dict(hold, elapsed_s=11.2, cpu4_C=52, cpu2_C=60)
        scored = self.summary(live_report, [first, hold, last])
        self.assertIn("sample +10.200 s", scored)
        self.assertIn("source -8.00 C, destination +5.00 C", scored)
        self.assertIn("median among observed recoveries 1.000 s", scored)
        self.assertIn("Horizon observations: 0/1", self.summary(live_report, [first, hold, dict(last, elapsed_s=15)]))
        intervening = dict(first, elapsed_s=8, owner_before="2", observed_after="4")
        self.assertIn("Horizon observations: 0/2", self.summary(live_report, [first, hold, intervening, last]))
