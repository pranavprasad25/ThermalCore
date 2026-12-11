"""Read two real CPU temperatures and move one hashing thread on Windows."""

import argparse
import csv
import hashlib
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from src.hardware.windows import WindowsHardware, core_temp_channels, select_pair


def check_sensor_mapping(source_loads, destination_loads, source_channel, destination_channel):
    """Require opposite, distinctive load changes on the two proposed sensor channels."""
    changes = [median(before) - median(after)
               for before, after in zip(zip(*source_loads), zip(*destination_loads))]
    source = changes[source_channel]
    destination = changes[destination_channel]
    return (source >= 15 and destination <= -15
            and all(source - change >= 5 for i, change in enumerate(changes) if i != source_channel)
            and all(change - destination >= 5 for i, change in enumerate(changes) if i != destination_channel))


def run(hardware, requested, output, *, same_class=True, on_probe=None, hash_rates=None):
    cpus = hardware.processors()
    source, destination = select_pair(cpus, requested, same_class=same_class)
    # Windows CoreIndex can be sparse. Check these proposed Core Temp channel ordinals
    # against the measured load transfer before concluding that the mapping is valid.
    physical = core_temp_channels(cpus)
    a, b = physical[source.physical], physical[destination.physical]
    print(f"Windows CPU {source.logical} (physical {source.physical}) -> "
          f"CPU {destination.logical} (physical {destination.physical})")
    print(f"Checking Core Temp channels {a} and {b}. Times are elapsed seconds; temperatures are Celsius.")

    start = time.monotonic()
    blocks = 0
    digest = hashlib.sha256()
    chunk = bytes(64 * 1024)
    writer = None

    def record(event, target=None):
        nonlocal writer
        temps, loads = hardware.sample(len(physical))
        observed = hardware.running_cpu()
        if target is not None and target.logical != observed:
            raise RuntimeError(f"Windows observed CPU {observed}, expected {target.logical}.")
        elapsed = time.monotonic() - start
        row = dict(utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), elapsed_s=round(elapsed, 3),
                   event=event, thread_id=threading.get_native_id(), target_cpu=target.logical if target else "",
                   physical_core=target.physical if target else "", observed_cpu=observed, blocks_done=blocks,
                   source_channel=a, destination_channel=b)
        for i, (temp, load) in enumerate(zip(temps, loads)):
            row[f"channel_{i}_C"] = round(temp, 2)
            row[f"channel_{i}_load_pct"] = load
        if on_probe and target is not None:
            on_probe(dict(phase="probe", source=source.logical, destination=destination.logical,
                          owner=observed, source_row=a, destination_row=b, temps=(temps[a], temps[b]),
                          tid=row["thread_id"]))
        if output:
            if writer is None:
                writer = csv.DictWriter(output, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            output.flush()
        print(f"{elapsed:5.2f}s {event:12} TID {row['thread_id']} CPU {observed:2}  "
              f"ch{a} {temps[a]:5.1f} C ({loads[a]:2}%)  ch{b} {temps[b]:5.1f} C ({loads[b]:2}%)  "
              f"blocks {blocks}", flush=True)
        return loads

    record("baseline")
    batch_sizes = []
    source_loads, destination_loads = [], []
    measured_rates = {source.logical: [], destination.logical: []}
    with hardware.pinned(source.logical):
        record("source_start", source)
        for target, samples, phase in ((source, source_loads, "source"), (destination, destination_loads, "destination")):
            if target == destination:
                hardware.move_to(destination.logical)
                record("move", destination)
            for i in range(5):
                tick = time.monotonic()
                if target == source:
                    count = 0
                    while time.monotonic() - tick < 0.90:
                        digest.update(chunk)
                        count += 1
                    batch_sizes.append(count)
                else:
                    count = batch_sizes[i]
                    for _ in range(count):
                        digest.update(chunk)
                blocks += count
                active_seconds = time.monotonic() - tick
                if hash_rates is not None and count:
                    measured_rates[target.logical].append(count / active_seconds)
                time.sleep(max(0, 1.1 - active_seconds))
                samples.append(record(phase, target))

    print(f"Placement verified. Both phases hashed {sum(batch_sizes)} blocks on the same thread. "
          f"Original affinity restored. SHA-256 {digest.hexdigest()}")
    # Drop the first sample after each move to allow for the provider's polling interval.
    if not check_sensor_mapping(source_loads[1:], destination_loads[1:], a, b):
        print("Sensor mapping inconclusive. Set Core Temp polling to 1000 ms or faster, "
              "close competing CPU workloads, and rerun.", file=sys.stderr)
        return 2
    if hash_rates is not None:
        for cpu, rates in measured_rates.items():
            hash_rates.setdefault(cpu, []).extend(rates[1:])
    print(f"Temperature channels corroborated by load: Windows CPU {source.logical} = Core Temp #{a}, "
          f"Windows CPU {destination.logical} = Core Temp #{b}.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpus", type=int, nargs=2, metavar=("SOURCE", "DESTINATION"),
                        help="Windows logical CPU numbers on two distinct same-class physical cores.")
    parser.add_argument("--csv", type=Path, help="Create a new CSV containing every sample.")
    args = parser.parse_args()
    try:
        hardware = WindowsHardware()
        if args.csv:
            with args.csv.open("x", encoding="utf-8", newline="") as output:
                return run(hardware, args.cpus, output)
        return run(hardware, args.cpus, None)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Hardware run could not complete: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
