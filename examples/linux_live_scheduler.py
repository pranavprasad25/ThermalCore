"""Run a bounded hashing worker with Linux per-core telemetry."""

import hashlib
import os
import time

from src.hardware.linux import LinuxWorker, cpu_counters, sensor_pair, temperatures, utilization
from src.hardware.live_scheduler import LiveWorkerScheduler
from src.scheduler import CoreTelemetry


def run(hot_c, cycles):
    controller = LiveWorkerScheduler(hot_c, guarded_handoff=True)
    sensors = sensor_pair(os.sched_getaffinity(0))
    temperatures(sensors)
    worker = LinuxWorker()
    owner = next(iter(sensors))
    print(f"Linux live worker on logical CPUs {tuple(sensors)}. Measured HOT threshold {hot_c:g} C.")
    digest = hashlib.sha256()
    block = bytes(64 * 1024)
    start = time.monotonic()
    with worker.pinned(owner):
        for tick in range(cycles):
            before = cpu_counters(sensors)
            begin = time.monotonic()
            cpu_start = time.thread_time()
            while time.monotonic() - begin < .5:
                digest.update(block)
            time.sleep(max(0, 1 - (time.monotonic() - begin)))
            elapsed = time.monotonic()
            demand = min(1., (time.thread_time() - cpu_start) / (elapsed - begin))
            loads = utilization(before, cpu_counters(sensors))
            temps = temperatures(sensors)
            readings = {cpu: CoreTelemetry(temp, loads[cpu], None) for cpu, temp in temps.items()}
            plan, reason = controller.decide(elapsed - start, readings, owner, demand, worker)
            owner = worker.running_cpu()
            measurements = " | ".join(f"CPU {cpu}: {temp:.1f} C" for cpu, temp in temps.items())
            print(f"Cycle {tick} | {measurements} | {'MOVE' if plan.approved else 'HOLD'} | CPU {owner} | {reason}",
                  flush=True)
    return 0
