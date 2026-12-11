"""Run a bounded hashing worker with Linux per-core telemetry."""

import hashlib
import csv
import os
import time

from src.hardware.linux import LinuxWorker, cpu_counters, sensor_cores, temperatures, utilization
from src.hardware.live_scheduler import LiveWorkerScheduler
from src.scheduler import CoreTelemetry


def run(hot_c, cycles, output=None):
    controller = LiveWorkerScheduler(hot_c, guarded_handoff=True)
    sensors = sensor_cores(os.sched_getaffinity(0))
    worker = LinuxWorker()
    owner = next(iter(sensors))
    print(f"Linux live worker on logical CPUs {tuple(sensors)}. Measured HOT threshold {hot_c:g} C.")
    digest = hashlib.sha256()
    block = bytes(64 * 1024)
    start = time.monotonic()
    writer = None
    with worker.pinned(owner):
        for tick in range(cycles):
            before = cpu_counters(sensors, omit_invalid=True)
            begin = time.monotonic()
            cpu_start = time.thread_time()
            while time.monotonic() - begin < .5:
                digest.update(block)
            time.sleep(max(0, 1 - (time.monotonic() - begin)))
            elapsed = time.monotonic()
            demand = min(1., (time.thread_time() - cpu_start) / (elapsed - begin))
            loads = utilization(before, cpu_counters(sensors, omit_invalid=True), omit_invalid=True)
            temps = temperatures(sensors)
            if owner not in temps or owner not in loads:
                print(f"Cycle {tick} | SKIP | Worker CPU {owner} telemetry unavailable", flush=True)
                continue
            readings = {cpu: CoreTelemetry(temps.get(cpu), loads.get(cpu), None) for cpu in sensors}
            source = owner
            plan, reason = controller.decide(elapsed - start, readings, owner, demand, worker)
            owner = worker.running_cpu()
            if output is not None:
                move = plan.approved[0].assessment if plan.approved else None
                row = dict(cycle=tick, elapsed_s=elapsed - start, hot_c=hot_c, owner_before=source,
                           observed_after=owner, action="MOVE" if move else "HOLD", reason=reason,
                           handoff_us=controller.last_handoff_us, decision_to_placement_us=controller.last_decision_to_placement_us,
                           projection_horizon_s=controller.scheduler.selector.config.projection_horizon if move else None,
                           projected_source_C=move.source_after if move else None,
                           projected_destination_C=move.destination_after if move else None)
                row.update({f"cpu{cpu}_C": temps.get(cpu) for cpu in sensors})
                if writer is None:
                    writer = csv.DictWriter(output, fieldnames=row)
                    writer.writeheader()
                writer.writerow(row)
                output.flush()
            measurements = " | ".join(f"CPU {cpu}: {temp:.1f} C" for cpu, temp in temps.items())
            print(f"Cycle {tick} | {measurements} | {'MOVE' if plan.approved else 'HOLD'} | CPU {owner} | {reason}",
                  flush=True)
    return 0
