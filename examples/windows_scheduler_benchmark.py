"""Compare normal Windows placement and the live ThermoShift policy on identical work."""

import argparse
import csv
import hashlib
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from statistics import mean, median

from examples.hardware_migration_demo import run as verify_mapping
from src.hardware.live_scheduler import LiveWorkerScheduler
from src.hardware.windows import InvalidCounterInterval, WindowsHardware, core_temp_channels, logical_cpu_loads, select_pair
from src.scheduler import CoreTelemetry


CHUNK = bytes(64 * 1024)
BURSTS = 16
BLOCKS_PER_BURST = 16384


def settle(hardware, count, target):
    """Idle before every run, allowing extra time to match the second start of a pair."""
    start = time.monotonic()
    time.sleep(6)
    while True:
        frame = hardware.sample(count)
        if target is None or abs(max(frame[0]) - target) <= 3 or time.monotonic() - start >= 30:
            return frame
        time.sleep(1)


def trial(hardware, cpus, channels, count, mode, hot_c, target):
    active = mode == "ThermoShift"
    controller = LiveWorkerScheduler(hot_c) if active else None
    digest = hashlib.sha256()
    samples = []
    moves = 0
    owner = cpus[0]
    # Open and prime the same utilization counters in both arms, outside the timed work.
    with logical_cpu_loads(cpus) as read_loads:
        previous = settle(hardware, count, target)
        initial_peak = max(previous[0])
        start = time.perf_counter()
        changed_at = last_tick = start
        cpu_start = time.thread_time()
        last_decision_frame = previous
        placement = hardware.pinned(owner) if active else nullcontext()
        with placement:
            for burst in range(BURSTS):
                for quarter in range(4):
                    for _ in range(BLOCKS_PER_BURST // 4):
                        digest.update(CHUNK)
                    frame = hardware.sample(count)
                    now = time.perf_counter()
                    if frame != previous:
                        changed_at = now
                    elif now - changed_at > 3:
                        raise RuntimeError("Sensor frame stopped updating during the benchmark.")
                    previous = frame
                    temps, _ = frame
                    before = hardware.running_cpu()
                    action, reason = "", ""
                    if now - last_tick >= 1.05 and frame != last_decision_frame:
                        cpu_now = time.thread_time()
                        demand = min(1., (cpu_now - cpu_start) / (now - last_tick))
                        try:
                            loads = read_loads()
                        except InvalidCounterInterval as error:
                            loads = None
                            action, reason = "SKIP", str(error)
                        if active and loads is not None:
                            readings = {c: CoreTelemetry(temps[ch], loads[c], None) for c, ch in zip(cpus, channels)}
                            plan, reason = controller.decide(now - start, readings, owner, demand, hardware)
                            action = "MOVE" if plan.approved else "HOLD"
                            moves += bool(plan.approved)
                            owner = hardware.running_cpu()
                        last_tick, cpu_start, last_decision_frame = now, cpu_now, frame
                    samples.append(dict(elapsed_s=round(now - start, 4), cpu_before=before,
                                        cpu_after=hardware.running_cpu(), action=action, reason=reason,
                                        **{f"channel_{i}_C": t for i, t in enumerate(temps)}))
                if burst + 1 < BURSTS:
                    time.sleep(.30)
    duration = time.perf_counter() - start
    peak = max(max(row[f"channel_{i}_C"] for i in range(count)) for row in samples)
    return dict(start_peak_C=initial_peak, peak_C=peak, elapsed_s=round(duration, 5), moves=moves,
                bytes_hashed=BURSTS * BLOCKS_PER_BURST * len(CHUNK), sha256=digest.hexdigest()), samples


def paired_differences(results):
    pairs = {}
    for row in results:
        pairs.setdefault(row["pair"], {})[row["mode"]] = row
    differences = []
    for modes in pairs.values():
        win, shift = modes["Windows"], modes["ThermoShift"]
        if (win["sha256"], win["bytes_hashed"]) != (shift["sha256"], shift["bytes_hashed"]):
            raise ValueError("Work differed within a pair.")
        differences.append((shift["peak_C"] - win["peak_C"], 100 * (shift["elapsed_s"] / win["elapsed_s"] - 1)))
    return differences


def run(args):
    hardware = WindowsHardware()
    topology = hardware.processors()
    pair = select_pair(topology, args.cpus)
    cpus = tuple(p.logical for p in pair)
    mapping = core_temp_channels(topology)
    channels = tuple(mapping[p.physical] for p in pair)
    if verify_mapping(hardware, cpus, None):
        raise RuntimeError("Sensor mapping inconclusive. No timed trials started.")
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    with (args.output / "trials.csv").open("x", newline="", encoding="utf-8") as summary, (
        args.output / "samples.csv"
    ).open("x", newline="", encoding="utf-8") as raw:
        for index in range(args.pairs):
            modes = ("Windows", "ThermoShift") if index % 2 == 0 else ("ThermoShift", "Windows")
            target = None
            for position, mode in enumerate(modes, 1):
                metrics, samples = trial(hardware, cpus, channels, len(mapping), mode, args.hot_c, target)
                target = metrics["start_peak_C"]
                key = dict(pair=index + 1, position=position, mode=mode)
                row = dict(**key, **metrics)
                if not results:
                    trials_writer = csv.DictWriter(summary, fieldnames=row)
                    samples_writer = csv.DictWriter(raw, fieldnames=[*key, *samples[0]])
                    trials_writer.writeheader()
                    samples_writer.writeheader()
                trials_writer.writerow(row)
                samples_writer.writerows(dict(**key, **sample) for sample in samples)
                summary.flush()
                raw.flush()
                results.append(row)
                print(f"Pair {index+1} {mode}: start {target:.1f} C, peak {metrics['peak_C']:.1f} C, "
                      f"{metrics['elapsed_s']:.3f} s, moves {metrics['moves']}", flush=True)
    delta_t, delta_time = zip(*paired_differences(results))
    print(f"ThermoShift minus Windows: mean peak change {mean(delta_t):+.2f} C; "
          f"median paired runtime change {median(delta_time):+.2f}%.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the measured trial and sample CSVs.")
    parser.add_argument("--cpus", type=int, nargs=2, default=(4, 2))
    parser.add_argument("--hot-c", type=float, default=57)
    parser.add_argument("--pairs", type=int, default=6)
    args = parser.parse_args()
    if args.pairs < 2 or args.pairs % 2:
        parser.error("Choose a positive even number of pairs for balanced run order.")
    try:
        run(args)
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
