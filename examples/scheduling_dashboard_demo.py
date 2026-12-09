"""Launch or export the Day 5 dashboard from a real multicore simulation."""

import argparse
from pathlib import Path


def print_trace(cycles, baseline) -> None:
    for cycle, control in zip(cycles, baseline):
        print(f"\n{cycle.snapshot.time:g} to {cycle.end_time:g} s | {cycle.plan.system_status.value}")
        for record in cycle.migrations:
            move = record.planned.assessment
            print(f"  {record.status.name} {move.workload.workload_id}: core {move.source_core} -> {move.destination_core}")
        for detection in cycle.detection.cores:
            core = detection.core_id
            reading = detection.core.telemetry
            jobs = ", ".join(cycle.assignments_after[core]) or "idle"
            print(f"  Core {core} | {detection.status.name} at {reading.temperature:.2f} C"
                  f" | {reading.power:.2f} -> {cycle.estimated_power_after[core]:.2f} W"
                  f" | end {cycle.temperature_after[core]:.2f} C (migration off {control.temperature_after[core]:.2f} C)"
                  f" | {jobs}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("migration", "heating"), default="migration",
                        help="Start with a critical core or watch a fully loaded core heat up.")
    parser.add_argument("--steps", type=int, help="Number of cycles (default 3 for heating, 12 for migration).")
    parser.add_argument("--trace", action="store_true", help="Print per-core decisions and measurements through the selected cycle.")
    parser.add_argument("--cycle", type=int, help="Zero-based cycle to inspect, including when exporting.")
    parser.add_argument("--output", type=Path, help="Optional dashboard image path.")
    parser.add_argument("--show", action="store_true", help="Open the interactive dashboard.")
    parser.add_argument("--performance", action="store_true", help="Start with the utilization timeline.")
    args = parser.parse_args()
    steps = args.steps if args.steps is not None else (3 if args.scenario == "heating" else 12)
    if steps < 1 or (args.cycle is not None and not 0 <= args.cycle < steps):
        parser.error("Select a valid cycle within a positive step count.")

    import matplotlib
    if not args.show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from examples.multicore_migration_demo import heating_scenario, migration_scenario
    from src.visualization.scheduling_dashboard import SchedulingDashboard

    scenario = heating_scenario if args.scenario == "heating" else migration_scenario
    dashboard = SchedulingDashboard(scenario(), scenario(), steps)
    dashboard.figure.canvas.manager.set_window_title("ThermoShift")
    if args.performance:
        dashboard._switch_view()
    if args.cycle is not None or not args.show or args.output or args.trace:
        dashboard.select(args.cycle if args.cycle is not None else steps - 1)
        if args.trace:
            print_trace(dashboard.simulation.cycles, dashboard.baseline.cycles)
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
