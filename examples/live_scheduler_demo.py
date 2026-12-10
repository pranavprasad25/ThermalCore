"""Run the live scheduler across calibrated Windows cores of one efficiency class."""

import argparse
import csv
import hashlib
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path

from examples.windows_cpu_topology import calibrated_cpus
from src.hardware.live_scheduler import LiveWorkerScheduler, next_frame
from src.hardware.thermal_placement import ThermalPlacement
from src.hardware.windows import (
    InvalidCounterInterval, WindowsHardware, core_temp_channels, live_migration_processors, logical_cpu_loads,
    select_pair,
)
from src.scheduler import CoreTelemetry


def run(hardware, cpus, hot_c, cycles, output=None, *, full_window=False, on_sample=None, thermal_placement=False):
    topology = hardware.processors()
    scan_class = cpus is None
    migration_pool = live_migration_processors(topology)
    if cpus and any(cpu.logical in cpus for cpu in topology if cpu not in migration_pool):
        raise ValueError("Live scheduling skips the highest efficiency class on systems with three or more classes.")
    pair = select_pair(migration_pool, cpus)
    physical = core_temp_channels(topology)
    print("Phase 1: verify the sensor mapping with directed placement tests.", flush=True)
    channels = calibrated_cpus(hardware, topology, pair, all_cores=scan_class, require_initial=not scan_class,
                               on_probe=on_sample, same_class_only=True)

    label = "thermal placement" if thermal_placement else "guarded scheduling"
    print(f"Phase 2: live {label}. Measured HOT threshold {hot_c:g} C. "
          f"Considering {len(channels)} physical cores in Windows efficiency class {pair[0].efficiency}.", flush=True)
    start = time.monotonic()
    chunk = bytes(64 * 1024)
    digest = hashlib.sha256()
    source, destination, *_ = channels
    owner = source
    previous = hardware.sample(len(physical))
    if thermal_placement:
        source_processor = next(p for p in topology if p.logical == owner)
        controller = ThermalPlacement(topology, channels, source_processor, hot_c, previous[0])
    else:
        controller = LiveWorkerScheduler(hot_c, guarded_handoff=True)
    writer = None
    first_move = None
    decisions = 0
    peak_before_move = None

    def publish(phase, observed, temps, **details):
        if on_sample:
            on_sample(dict(phase=phase, owner=observed, source=source, destination=destination,
                           source_row=channels[source], destination_row=channels[destination],
                           temps=(temps[channels[source]], temps[channels[destination]]),
                           tid=threading.get_native_id(), **details))

    with hardware.pinned(owner), logical_cpu_loads(channels, omit_invalid=True) as read_loads:
        publish("hash", hardware.running_cpu(), previous[0])
        # Allow up to three fresh samples for feedback if Windows skips a rate interval.
        for cycle in range(cycles if full_window else cycles + 3):
            if not full_window and ((first_move is None and cycle >= cycles)
                                    or (first_move is not None and cycle > first_move + 3)):
                break
            tick = time.monotonic()
            cpu_start = time.thread_time()
            while time.monotonic() - tick < .80:
                digest.update(chunk)
            cpu_seconds = time.thread_time() - cpu_start
            frame = next_frame(hardware, len(physical), previous)
            try:
                logical_loads = read_loads()
                if owner not in logical_loads:
                    raise InvalidCounterInterval(f"Worker CPU {owner} utilization unavailable.")
            except InvalidCounterInterval as error:
                print(f"Cycle {cycle:02} | SKIP | {error}", flush=True)
                previous = frame
                time.sleep(max(0, 1.1 - (time.monotonic() - tick)))
                continue
            elapsed = time.monotonic()
            # Preserve the burst's planned duty cycle when the decision precedes its rest.
            demand = min(1., cpu_seconds / max(1.1, elapsed - tick))
            temps, loads = frame
            plan = None
            if thermal_placement:
                action, reason = controller.decide(elapsed - start, owner, temps, logical_loads, hardware)
                states = {}
                measured_peak = max(temps)
            else:
                readings = {cpu: CoreTelemetry(temps[ch], logical_loads.get(cpu), None)
                            for cpu, ch in channels.items()}
                plan, reason = controller.decide(elapsed - start, readings, owner, demand, hardware)
                action = "MOVE" if plan.approved else "HOLD"
                states = {item.core_id: item.status.name if item.status is not None else "UNAVAILABLE"
                          for item in plan.detection.cores}
                measured_peak = max(temps[ch] for ch in channels.values())
            decisions += 1
            observed = hardware.running_cpu()
            moved = action == "MOVE"
            row = dict(cycle=cycle, elapsed_s=round(elapsed - start, 3), thread_id=threading.get_native_id(),
                       hot_c=hot_c, owner_before=owner, observed_after=observed, worker_demand_pct=round(demand * 100, 1))
            for cpu, channel in channels.items():
                row[f"cpu{cpu}_C"] = temps[channel]
                row[f"cpu{cpu}_logical_load_pct"] = round(logical_loads[cpu] * 100, 1) if cpu in logical_loads else None
                row[f"cpu{cpu}_physical_load_pct"] = loads[channels[cpu]]
                row[f"cpu{cpu}_state"] = states.get(cpu, "")
            row.update(plan=plan.system_status.name if plan else "THERMAL_PLACEMENT", action=action, reason=reason,
                       handoff_us=controller.last_handoff_us, decision_to_placement_us=controller.last_decision_to_placement_us,
                       projection_horizon_s="", projected_source_C="", projected_destination_C="",
                       projected_pair_peak_reduction_C="", estimated_source_power_reduction_W="")
            if moved and plan is not None:
                assessment = plan.approved[0].assessment
                row.update(
                    projection_horizon_s=controller.scheduler.selector.config.projection_horizon,
                    projected_source_C=round(assessment.source_after, 2),
                    projected_destination_C=round(assessment.destination_after, 2),
                    projected_pair_peak_reduction_C=round(assessment.pair_peak_reduction, 2),
                    estimated_source_power_reduction_W=round(assessment.marginal_source_power, 2),
                )
            if output:
                if writer is None:
                    writer = csv.DictWriter(output, fieldnames=row)
                    writer.writeheader()
                writer.writerow(row)
                output.flush()
            if on_sample:
                if moved:
                    source, destination = owner, observed
                    move_time = elapsed
                    publish("move", observed, temps, handoff_us=controller.last_handoff_us)
                elif first_move is not None:
                    publish("feedback", observed, temps, delay=elapsed - move_time)
                else:
                    publish("hold", observed, temps, reason=reason)
            status_line = " | ".join(f"CPU {c}: {temps[ch]:.1f} C {states.get(c, '')}" for c, ch in channels.items())
            print(f"Cycle {cycle:02} | {status_line} | {row['plan']} | {action} {owner}->{observed} | {reason}",
                  flush=True)
            if moved:
                print(f"  Confirmed Windows handoff in {controller.last_handoff_us:.1f} microseconds.", flush=True)
            if moved and plan is not None:
                print(f"  Model projection at +{row['projection_horizon_s']:g} s | "
                      f"source {row['projected_source_C']:.2f} C, destination {row['projected_destination_C']:.2f} C | "
                      f"pair peak reduction {row['projected_pair_peak_reduction_C']:.2f} C | "
                      f"estimated source power reduction {row['estimated_source_power_reduction_W']:.2f} W", flush=True)
            owner = observed
            if not full_window and first_move is not None and cycle > first_move:
                print(f"Verified feedback: cycle {first_move} moved the worker. On the next decision "
                      f"the measured peak changed from {peak_before_move:.1f} to {measured_peak:.1f} C "
                      f"({measured_peak - peak_before_move:+.1f} C).")
                return 0
            if moved:
                first_move = cycle
                peak_before_move = measured_peak
            previous = hardware.sample(len(physical)) if moved else frame
            time.sleep(max(0, 1.1 - (time.monotonic() - tick)))
    if full_window:
        print(f"Finished {cycles} intervals with {decisions} valid decisions. Original worker affinity restored.")
        return 0 if decisions else 2
    if first_move is not None:
        print("Placement confirmed. Windows utilization was unavailable for the follow-up decision.")
    else:
        print("No approved migration during this run. Inspect the temperatures and planner reasons.")
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpus", type=int, nargs=2, metavar=("SOURCE", "DESTINATION"),
                        help="Restrict the live run to two same-class physical cores.")
    parser.add_argument("--hot-c", type=float, default=70, help="Measured HOT threshold in Celsius (default 70).")
    parser.add_argument("--cycles", type=int, default=24, help="Maximum cycles to await the first move (1-60).")
    parser.add_argument("--csv", type=Path, help="Create a new CSV of scheduler decisions after calibration.")
    parser.add_argument("--full-window", action="store_true", help="Continue observing after a move for forecast scoring.")
    args = parser.parse_args()
    if not 1 <= args.cycles <= 60:
        parser.error("Choose 1 to 60 cycles.")
    try:
        with (args.csv.open("x", encoding="utf-8", newline="") if args.csv else nullcontext()) as output:
            return run(WindowsHardware(), args.cpus, args.hot_c, args.cycles, output, full_window=args.full_window)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Live scheduling stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
