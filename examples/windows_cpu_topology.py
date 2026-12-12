"""Show physical sensor channels, Windows logical CPU loads, and Day 5 utilization headroom."""

import argparse
import sys
import time
from collections import defaultdict
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO

from examples.hardware_migration_demo import run as verify_mapping
from src.hardware.windows import WindowsHardware, core_temp_channels, logical_cpu_loads, physical_representatives
from src.scheduler import DestinationConfig


def verification_pairs(processors):
    """Cover eligible physical cores with pairs from the same efficiency class."""
    classes = defaultdict(list)
    for cpu in physical_representatives(processors):
        classes[cpu.efficiency].append(cpu)
    for group in classes.values():
        if len(group) < 2:
            continue
        for index in range(0, len(group), 2):
            yield group[index], group[(index + 1) % len(group)]


def calibrated_cpus(hardware, topology, pair, *, all_cores, require_initial=True, on_probe=None,
                    same_class_only=False, hash_rates=None):
    """Return calibrated logical lanes and their ThermalCore channel ordinals."""
    def confirm(first, second):
        options = {"on_probe": on_probe} if on_probe else {}
        if hash_rates is not None:
            options["hash_rates"] = hash_rates
        for a, b in ((first, second), (second, first)):
            if verify_mapping(hardware, (a.logical, b.logical), None, same_class=same_class_only, **options) == 0:
                return True
        return False

    verified = {p.physical for p in pair} if confirm(*pair) else set()
    if require_initial and not verified:
        raise RuntimeError("Initial ThermalCore mapping inconclusive.")
    candidates = topology
    if same_class_only:
        candidates = tuple(cpu for cpu in topology if cpu.efficiency == pair[0].efficiency)
    representatives = physical_representatives(candidates, pair) if all_cores else pair
    if all_cores:
        for a, b in verification_pairs(representatives):
            if not {a.physical, b.physical} <= verified and confirm(a, b):
                verified.update((a.physical, b.physical))
        # Use a corroborated core as a reference for singleton classes or noisy probes.
        reference = next((cpu for cpu in representatives if cpu.physical in verified), None)
        for cpu in representatives:
            if reference is not None and cpu.physical not in verified and confirm(reference, cpu):
                verified.add(cpu.physical)
    if len(verified) < 2:
        raise RuntimeError("ThermalCore calibration did not confirm two physical cores.")
    mapping = core_temp_channels(topology)
    channels = {p.logical: mapping[p.physical] for p in representatives if p.physical in verified}
    print(f"Calibrated {len(channels)}/{len(representatives)} eligible physical cores. "
          f"Logical CPU to ThermalCore channel: {channels}", flush=True)
    return channels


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
