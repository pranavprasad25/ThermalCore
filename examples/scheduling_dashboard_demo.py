"""Launch or export the Day 5 dashboard from a real multicore simulation."""

import argparse
import sys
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


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("migration", "heating"), default="migration",
                        help="Start with a critical core or watch a fully loaded core heat up.")
    parser.add_argument("--steps", type=int, help="Number of cycles (default 3 for heating, 12 for migration).")
    parser.add_argument("--cores", type=int, help="Simulated core count (default: available logical CPU count).")
    parser.add_argument("--trace", action="store_true", help="Print per-core decisions and measurements through the selected cycle.")
    parser.add_argument("--cycle", type=int, help="Zero-based cycle to inspect, including when exporting.")
    parser.add_argument("--output", type=Path, help="Optional dashboard image path.")
    parser.add_argument("--show", action="store_true", help="Open the interactive dashboard.")
    parser.add_argument("--performance", action="store_true", help="Start with the utilization timeline.")
    args = parser.parse_args(argv)
    if (args.show or args.output is not None) and sys.version_info < (3, 11):
        parser.error("Graphics require Python 3.11 or newer for Pillow 13. Use --trace or the portable dashboard.")
    steps = args.steps if args.steps is not None else (3 if args.scenario == "heating" else 12)
    if steps < 1 or (args.cycle is not None and not 0 <= args.cycle < steps):
        parser.error("Select a valid cycle within a positive step count.")

    from examples.multicore_migration_demo import heating_scenario, migration_scenario
    from src.hardware.host import available_cpu_count

    scenario = heating_scenario if args.scenario == "heating" else migration_scenario
    count = available_cpu_count() if args.cores is None else args.cores
    if count < 1:
        parser.error("Choose at least one simulated core.")
    print(f"Simulation with {count} modeled core(s). Temperatures and power are model estimates.")
    simulation, baseline = scenario(count), scenario(count)
    if not args.show and not args.output:
        from src.analysis.scheduling_metrics import compare_scheduling
        ticks = steps if args.cycle is None else args.cycle + 1
        run = simulation.run(ticks)
        control = baseline.run(ticks, scheduling=False)
        if args.trace:
            print_trace(run, control)
        report = compare_scheduling(run, simulation.analyzer.config, simulation.scheduler.selector.config.max_utilization, control)
        print_comparison(report, run[-1].end_time)
        return

    try:
        import matplotlib
        if not args.show:
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from src.visualization.scheduling_dashboard import SchedulingDashboard
    except ImportError as exc:
        parser.error(f"Plotting needs Matplotlib ({exc}). Install requirements.txt with this Python or run with --trace.")

    dashboard = SchedulingDashboard(simulation, baseline, steps)
    dashboard.figure.canvas.manager.set_window_title("ThermoShift")
    if args.performance:
        dashboard._switch_view()
    if args.cycle is not None or not args.show or args.output or args.trace:
        dashboard.select(args.cycle if args.cycle is not None else steps - 1)
        if args.trace:
            print_trace(dashboard.simulation.cycles, dashboard.baseline.cycles)
        print_comparison(dashboard.comparison, dashboard.simulation.cycles[dashboard.selected].end_time)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        dashboard.figure.savefig(args.output, dpi=145, facecolor=dashboard.figure.get_facecolor())
    if args.show:
        plt.show()
    else:
        plt.close(dashboard.figure)


def print_comparison(report, end_time):
    print(f"Compared at {end_time:g}s | "
          f"Peak {report.after.peak_temperature:.2f} C versus {report.baseline.peak_temperature:.2f} C | "
          f"Completed {report.completed_migrations} | Modeled overhead {report.overhead_seconds:.3f}s | "
          f"Energy change {report.energy_change:+.2f} J")


if __name__ == "__main__":
    main()
