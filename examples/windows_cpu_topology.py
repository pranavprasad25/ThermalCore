"""Show physical sensor channels, Windows logical CPU loads, and Day 5 utilization headroom."""

import argparse
import sys
import time
from collections import defaultdict
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO

from examples.hardware_migration_demo import run as verify_mapping
from src.hardware.windows import WindowsHardware, core_temp_channels, logical_cpu_loads
from src.scheduler import DestinationConfig


def verification_pairs(processors):
    """Cover eligible physical cores with pairs from the same efficiency class."""
    representatives = {}
    for cpu in sorted(processors, key=lambda p: (p.parked, p.logical)):
        if cpu.eligible:
            representatives.setdefault(cpu.physical, cpu)
    classes = defaultdict(list)
    for cpu in representatives.values():
        classes[cpu.efficiency].append(cpu)
    for group in classes.values():
        if len(group) < 2:
            continue
        for index in range(0, len(group), 2):
            yield group[index], group[(index + 1) % len(group)]


def report(hardware, verify):
    topology = hardware.processors()
    channels = core_temp_channels(topology)
    verified = set()
    if verify:
        for a, b in verification_pairs(topology):
            for pair in ((a.logical, b.logical), (b.logical, a.logical)):
                print(f"Checking logical CPUs {pair[0]} and {pair[1]} (class {a.efficiency}) ...", flush=True)
                with redirect_stdout(StringIO()):
                    result = verify_mapping(hardware, pair, None)
                if result == 0:
                    verified.update((a.physical, b.physical))
                    print("Confirmed", flush=True)
                    break
                print("Inconclusive", flush=True)
    limit = DestinationConfig().max_utilization
    with logical_cpu_loads([p.logical for p in topology]) as read_loads:
        time.sleep(1.1)
        loads = read_loads()
        temperatures, physical_loads = hardware.sample(len(channels))
    print(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} | {len(channels)} physical cores, "
          f"{len(topology)} logical CPUs | Day 5 utilization limit {limit:.0%}")
    print("Sensor  Mapping    Phys  Class  CPU   Temp C   Core load   CPU load   Headroom")
    for p in sorted(topology, key=lambda p: p.logical):
        channel = channels[p.physical]
        status = "confirmed" if p.physical in verified else "candidate"
        room = f"{max(0, limit - loads[p.logical]):.1%}" if p.eligible else "ineligible"
        print(f"{channel:6}  {status:9}  {p.physical:4}  {p.efficiency:5}  {p.logical:3}  "
              f"{temperatures[channel]:7.1f}  {physical_loads[channel]:9}%  "
              f"{loads[p.logical]:9.1%}  {room:>9}")
    print("Headroom is additional logical CPU load before the utilization limit. Siblings share a sensor.")
    if verify and len(verified) != len(channels):
        print("Some channels could not be corroborated in this run.", file=sys.stderr)
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Probe each available same-class pair before sampling.")
    args = parser.parse_args()
    try:
        return report(WindowsHardware(), args.verify)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Topology check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
