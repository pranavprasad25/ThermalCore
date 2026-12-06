"""Compute measured thermal, power, and utilization changes for scheduling runs."""

from dataclasses import dataclass
import math
from statistics import mean, pstdev
from typing import Optional, Sequence

from src.scheduler import MigrationStatus
from src.simulation.multicore import MulticoreCycle
from src.thermal import ThermalConfig


@dataclass(frozen=True)
class CycleMetrics:
    core_count: int
    average_temperature: Optional[float]
    peak_temperature: Optional[float]
    thermal_imbalance: Optional[float]
    hot_cores: int
    hotspots: int
    critical_cores: int
    average_utilization: Optional[float]
    peak_utilization: Optional[float]
    utilization_imbalance: Optional[float]
    available_capacity: Optional[float]
    workload_count: int
    total_power: Optional[float]


@dataclass(frozen=True)
class SchedulingComparison:
    before: CycleMetrics
    after: CycleMetrics
    baseline: Optional[CycleMetrics]
    peak_reduction: Optional[float]
    average_temperature_change: Optional[float]
    thermal_imbalance_reduction: Optional[float]
    hotspot_reduction: Optional[int]
    utilization_imbalance_reduction: Optional[float]
    capacity_change: Optional[float]
    power_change: Optional[float]
    energy_change: Optional[float]
    completed_migrations: int
    overhead_seconds: float
    overhead_core_seconds: float
    migration_efficiency: Optional[float]


def _difference(a: Optional[float], b: Optional[float]) -> Optional[float]:
    return a - b if a is not None and b is not None else None


def measure_cycle(cycle: MulticoreCycle, config: ThermalConfig, utilization_limit: float, *, after: bool) -> CycleMetrics:
    reads = {core.core_id: core.telemetry for core in cycle.snapshot.cores}
    temperatures = cycle.temperature_after if after else {core: data.temperature for core, data in reads.items()}
    utilizations = cycle.utilization_after if after else {core: data.utilization for core, data in reads.items()}
    powers = cycle.estimated_power_after if after else {core: data.power for core, data in reads.items()}
    assignments = cycle.assignments_after if after else cycle.assignments_before
    measured = [value for value in temperatures.values() if value is not None]
    loads = [value for value in utilizations.values() if value is not None]
    power = [value for value in powers.values() if value is not None]
    eligible_capacity = [max(0.0, utilization_limit - value) for core, value in utilizations.items()
                         if value is not None and core in reads and reads[core].available]
    hotspot_limit = min(config.sustained_high_temperature, config.critical_temperature)
    return CycleMetrics(
        len(reads), mean(measured) if measured else None, max(measured, default=None),
        pstdev(measured) if measured else None, sum(t >= config.warning_temperature for t in measured),
        sum(t >= hotspot_limit for t in measured), sum(t >= config.sustained_high_temperature for t in measured),
        mean(loads) if loads else None, max(loads, default=None), pstdev(loads) if loads else None,
        sum(eligible_capacity) if loads else None, sum(map(len, assignments.values())),
        math.fsum(power) if power and len(power) == len(reads) else None,
    )


def compare_scheduling(run: Sequence[MulticoreCycle], config: ThermalConfig, utilization_limit: float,
                       baseline: Optional[Sequence[MulticoreCycle]] = None) -> Optional[SchedulingComparison]:
    """Compare the selected final tick and optionally a matched no-scheduling run.

    Reductions are baseline minus scheduled; changes are scheduled minus baseline.
    Efficiency is measured peak reduction divided by completed migration seconds.
    """
    if not run:
        return None
    before = measure_cycle(run[-1], config, utilization_limit, after=False)
    after = measure_cycle(run[-1], config, utilization_limit, after=True)
    reference = None
    energy_change = None
    if baseline is not None:
        if len(run) != len(baseline) or any(
            (actual.snapshot.time, actual.end_time, actual.temperature_after.keys()) !=
            (control.snapshot.time, control.end_time, control.temperature_after.keys())
            for actual, control in zip(run, baseline)
        ):
            raise ValueError("Baseline and scheduled cycles need matching times and core IDs.")
        reference = measure_cycle(baseline[-1], config, utilization_limit, after=True)
        if all(len(cycle.estimated_power_after) == len(cycle.snapshot.cores) for cycle in (*run, *baseline)):
            scheduled_energy = math.fsum(sum(cycle.estimated_power_after.values()) * (cycle.end_time - cycle.snapshot.time) for cycle in run)
            baseline_energy = math.fsum(sum(cycle.estimated_power_after.values()) * (cycle.end_time - cycle.snapshot.time) for cycle in baseline)
            energy_change = scheduled_energy - baseline_energy
    control = reference if reference is not None else before
    completed = [record for cycle in run for record in cycle.migrations if record.status is MigrationStatus.COMPLETED]
    overhead = math.fsum(record.overhead_seconds for record in completed)
    reduction = _difference(control.peak_temperature, after.peak_temperature)
    return SchedulingComparison(
        before, after, reference, reduction, _difference(after.average_temperature, control.average_temperature),
        _difference(control.thermal_imbalance, after.thermal_imbalance),
        control.hotspots - after.hotspots if control.peak_temperature is not None and after.peak_temperature is not None else None,
        _difference(control.utilization_imbalance, after.utilization_imbalance),
        _difference(after.available_capacity, control.available_capacity), _difference(after.total_power, control.total_power),
        energy_change, len(completed), overhead, math.fsum(record.overhead_core_seconds for record in completed),
        reduction / overhead if overhead and reduction is not None else None,
    )
