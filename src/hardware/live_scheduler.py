"""Apply Day 5 plans to a single owned worker using live core telemetry."""

import time

from src.scheduler import (DestinationConfig, DestinationSelector, MigrationBenefitCalculator,
                           SchedulableWorkload, ThermalAwareScheduler, ThermalStateAnalyzer)
from src.thermal import ThermalConfig


class LiveWorkerScheduler:
    def __init__(self, hot_c, *, guarded_handoff=False):
        config = ThermalConfig()
        if not 0 < hot_c <= config.warning_temperature:
            raise ValueError("Choose a positive demo threshold at or below the default HOT threshold (70 C).")
        config.warning_temperature = hot_c
        config.warm_temperature = min(config.warm_temperature, hot_c - 5)
        # Leave room for heating between sensor updates, including after the thread arrives.
        limits = DestinationConfig(thermal_limit=hot_c - 3.0, min_source_gap=8.0) if guarded_handoff else DestinationConfig()
        selector = DestinationSelector(config, limits)
        self.scheduler = ThermalAwareScheduler(ThermalStateAnalyzer(config),
                                              calculator=MigrationBenefitCalculator(selector))
        self.hot_c = hot_c
        self.last_handoff_us = None
        self.last_decision_to_placement_us = None

    def decide(self, now, readings, owner, demand, hardware):
        self.last_handoff_us = None
        self.last_decision_to_placement_us = None
        started = time.perf_counter_ns()
        if hardware.running_cpu() != owner:
            raise RuntimeError("Worker placement changed before scheduling.")
        snapshot = self.scheduler.analyzer.analyze(now, readings)
        hot = readings[owner].temperature >= self.hot_c
        job = SchedulableWorkload("hash", min(demand, readings[owner].utilization), migratable=hot)
        plan = self.scheduler.plan(snapshot, {owner: (job,)})
        reason = "No hot core requires a move"
        if plan.approved:
            move, = plan.approved
            assessment = move.assessment
            destination = assessment.destination_core
            if not hot or assessment.source_core != owner or destination not in readings or destination == owner:
                raise RuntimeError("Invalid live migration proposal.")
            requested = time.perf_counter_ns()
            hardware.move_to(destination)
            if hardware.running_cpu() != destination:
                raise RuntimeError("The operating system did not confirm the planned placement.")
            confirmed = time.perf_counter_ns()
            self.last_handoff_us = (confirmed - requested) / 1000
            self.last_decision_to_placement_us = (confirmed - started) / 1000
            self.scheduler.record_completion(job.workload_id, now)
            reason = assessment.reasons[0]
        elif not hot:
            reason = "Worker below the measured HOT threshold"
        elif plan.rejected:
            reason = plan.rejected[0].reasons[0]
        return plan, reason


def next_frame(hardware, count, previous):
    """Core Temp exposes no sequence number. Require a changed published payload."""
    deadline = time.monotonic() + 3
    while True:
        frame = hardware.sample(count)
        if frame != previous:
            return frame
        if time.monotonic() >= deadline:
            raise RuntimeError("Core Temp frame did not change; live feedback is inconclusive.")
        time.sleep(.1)
