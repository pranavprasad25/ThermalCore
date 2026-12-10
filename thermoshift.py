"""Run ThermoShift using the Python interpreter selected on this laptop."""

import argparse
import os
import platform
import sys
from contextlib import nullcontext
from importlib.util import find_spec
from pathlib import Path


def check():
    from src.hardware.host import available_cpu_count

    print(f"Python {platform.python_version()} at {sys.executable}")
    print(f"{platform.system()} {platform.machine()} | {available_cpu_count()} logical CPU(s) available for simulation")
    print("Terminal simulation ready.")
    if sys.version_info < (3, 11):
        print("For graphics, use Python 3.11 or newer or the portable dashboard.")
    else:
        print("Matplotlib installed." if find_spec("matplotlib") else "For graphics, install requirements.txt.")
    try:
        if sys.platform == "win32":
            from src.hardware.windows import WindowsHardware, core_temp_channels, logical_cpu_loads, physical_representatives
            hardware = WindowsHardware()
            topology = hardware.processors()
            cpus = [p.logical for p in physical_representatives(topology)]
            if len(cpus) < 2:
                raise ValueError("Two eligible physical cores are required.")
            hardware.sample(len(core_temp_channels(topology)))
            with logical_cpu_loads(cpus):
                pass
            print(f"Windows sensors and counters opened for CPUs {cpus}. The live run verifies sensor mapping.")
        elif sys.platform.startswith("linux"):
            from src.hardware.linux import cpu_counters, sensor_cores, temperatures
            sensors = sensor_cores(os.sched_getaffinity(0))
            temps = temperatures(sensors)
            if len(temps) < 2:
                raise ValueError("Two eligible physical cores with temperatures are required.")
            cpu_counters(temps)
            print(f"Linux sensors and counters available for CPUs {list(temps)}.")
        else:
            print("Live worker unavailable on this OS. Use simulate.")
    except (AttributeError, OSError, ValueError) as exc:
        print(f"Live worker unavailable: {exc} Use simulate.")


def main(argv=None):
    if sys.version_info < (3, 10):
        sys.exit("ThermoShift needs Python 3.10 or newer. Select a newer interpreter and run this file again.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("simulate", "check", "live", "stats"), nargs="?", default="simulate",
                        help="Simulate, inspect this laptop, schedule a test worker, or analyze a recorded CSV.")
    argv = sys.argv[1:] if argv is None else argv
    command = parser.parse_args(argv[:1]).command
    if command == "stats":
        from src.analysis.performance_report import main as stats
        return stats(argv[1:])
    if command == "simulate":
        from examples.scheduling_dashboard_demo import main as simulate
        return simulate(argv[1:])
    if command == "check":
        argparse.ArgumentParser(prog="thermoshift.py check", description="Inspect this laptop without running a workload.").parse_args(argv[1:])
        return check()

    live = argparse.ArgumentParser(prog="thermoshift.py live", description="Schedule one test worker on eligible physical cores.")
    live.add_argument("--cycles", type=int, default=12, help="Number of decision cycles (1-60).")
    live.add_argument("--hot-c", type=float, default=70, help="Measured HOT threshold in Celsius (default 70).")
    live.add_argument("--csv", type=Path, help="Save decisions and forecast values to a new CSV.")
    live.add_argument("--full-window", action="store_true", help="Observe every configured interval after moves (always enabled on Linux).")
    live.add_argument("--thermal-placement", action="store_true", help="Use experimental Windows thermal placement between bursts.")
    args = live.parse_args(argv[1:])
    if not 1 <= args.cycles <= 60 or not 0 < args.hot_c <= 70:
        live.error("Choose 1 to 60 cycles and a HOT threshold greater than 0 and at most 70 C.")
    if args.thermal_placement and sys.platform != "win32":
        live.error("Experimental thermal placement requires Windows.")
    try:
        if sys.platform != "win32" and not sys.platform.startswith("linux"):
            raise ValueError("This OS supports simulation only.")
        with (args.csv.open("x", newline="", encoding="utf-8") if args.csv else nullcontext()) as output:
            if sys.platform == "win32":
                from examples.live_scheduler_demo import run
                from src.hardware.windows import WindowsHardware
                return run(WindowsHardware(), None, args.hot_c, args.cycles, output, full_window=args.full_window,
                           thermal_placement=args.thermal_placement)
            from examples.linux_live_scheduler import run
            return run(args.hot_c, args.cycles, output)
    except (AttributeError, OSError, RuntimeError, ValueError) as exc:
        print(f"Live run unavailable: {exc} Run thermoshift.py simulate to use the model.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
