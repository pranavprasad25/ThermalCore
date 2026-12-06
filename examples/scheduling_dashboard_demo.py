"""Launch or export the Day 5 dashboard from a real multicore simulation."""

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=12)
    parser.add_argument("--cycle", type=int, help="Zero-based cycle to inspect, including when exporting.")
    parser.add_argument("--output", type=Path, help="Optional dashboard image path.")
    parser.add_argument("--show", action="store_true", help="Open the interactive dashboard.")
    parser.add_argument("--performance", action="store_true", help="Start with the utilization timeline.")
    args = parser.parse_args()
    if args.steps < 1 or (args.cycle is not None and not 0 <= args.cycle < args.steps):
        parser.error("Select a valid cycle within a positive step count.")

    import matplotlib
    if not args.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from examples.multicore_migration_demo import migration_scenario
    from src.visualization.scheduling_dashboard import SchedulingDashboard

    dashboard = SchedulingDashboard(migration_scenario(), migration_scenario(), args.steps)
    if args.performance:
        dashboard._switch_view()
    if args.cycle is not None or not args.show or args.output:
        dashboard.select(args.cycle if args.cycle is not None else args.steps - 1)
        report = dashboard.comparison
        print(f"Compared at {dashboard.simulation.cycles[dashboard.selected].end_time:g}s | "
              f"Peak {report.after.peak_temperature:.2f} °C versus {report.baseline.peak_temperature:.2f} °C | "
              f"Completed {report.completed_migrations} | Modeled overhead {report.overhead_seconds:.3f}s | "
              f"Energy change {report.energy_change:+.2f} J")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        dashboard.figure.savefig(args.output, dpi=145, facecolor=dashboard.figure.get_facecolor())
    if args.show:
        plt.show()
    else:
        plt.close(dashboard.figure)


if __name__ == "__main__":
    main()
