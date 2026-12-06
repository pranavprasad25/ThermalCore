"""Step a multicore workload assignment through the existing Day 3 models."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from src.scheduler import (CoreOperatingModel, CoreTelemetry, DestinationSelector, HotCoreReport,
                           MigrationBenefitCalculator, SchedulableWorkload, SchedulingPlan,
                           ThermalAwareScheduler, ThermalStateAnalyzer, ThermalStateSnapshot)
from src.scheduler.migration_executor import MigrationExecutionConfig, MigrationExecutor, MigrationRecord, WorkloadPlacement
from src.scheduler.thermal_state import finite_number
from src.thermal import ThermalConfig, ThermalModel
from src.thermal.temperature_predictor import CoreId


@dataclass(frozen=True)
class MulticoreCycle:
    snapshot: ThermalStateSnapshot
    detection: HotCoreReport
    plan: Optional[SchedulingPlan]
    migrations: tuple[MigrationRecord, ...]
    assignments_before: Mapping[CoreId, tuple[str, ...]]
    assignments_after: Mapping[CoreId, tuple[str, ...]]
    workload_after: Mapping[CoreId, float]
    utilization_after: Mapping[CoreId, float]
    estimated_power_after: Mapping[CoreId, float]
    temperature_after: Mapping[CoreId, float]
    end_time: float


class MulticoreThermoShiftSimulation:
    """Run one shared clock with one RC temperature and workload aggregate per core."""

    def __init__(self, temperatures: Mapping[CoreId, float], assignments: Mapping[CoreId, Sequence[SchedulableWorkload]],
                 timestep: float = 1.0, *, thermal_config: Optional[ThermalConfig] = None,
                 scheduler: Optional[ThermalAwareScheduler] = None, execution_config: Optional[MigrationExecutionConfig] = None) -> None:
        if not temperatures or not finite_number(timestep) or timestep <= 0:
            raise ValueError("A multicore simulation needs initial temperatures and a positive timestep.")
        if scheduler is None:
            analyzer = ThermalStateAnalyzer(thermal_config)
            model = CoreOperatingModel(ThermalModel(config=analyzer.config))
            scheduler = ThermalAwareScheduler(analyzer, calculator=MigrationBenefitCalculator(DestinationSelector(analyzer.config, model=model)))
        elif thermal_config is not None and thermal_config != scheduler.analyzer.config:
            raise ValueError("The supplied scheduler must use the simulation thermal configuration.")
        self.scheduler = scheduler
        self.analyzer = scheduler.analyzer
        self.model = scheduler.selector.model
        self.executor = MigrationExecutor(scheduler, execution_config)
        self.timestep = timestep
        self._initial_temperatures = dict(temperatures)
        self._initial_assignments = {core: tuple(items) for core, items in assignments.items()}
        self.reset()

    def reset(self) -> None:
        self.placement = WorkloadPlacement(self._initial_temperatures, self._initial_assignments)
        self._temperatures = dict(self._initial_temperatures)
        self._availability = dict.fromkeys(self._temperatures, True)
        self.time = 0.0
        self._cycles: list[MulticoreCycle] = []
        self.analyzer.reset()
        self.scheduler.reset()
        self.executor.reset()

    @property
    def cycles(self) -> tuple[MulticoreCycle, ...]:
        return tuple(self._cycles)

    def set_core_available(self, core: CoreId, available: bool) -> None:
        if core not in self._availability or type(available) is not bool:
            raise ValueError("Set availability on a known simulation core using a boolean.")
        self._availability[core] = available

    def step(self, scheduling: bool = True) -> MulticoreCycle:
        time = self.time
        timestep = self.timestep
        measured = self.placement.loads_at(time)
        duty = self.executor.overhead_loads(self.placement.cores, time, timestep)
        before = self.placement.distribution()
        readings = {}
        for core, temperature in self._temperatures.items():
            utilization = min(1.0, measured[core] + duty[core])
            power = self.model.estimate_power(utilization, temperature).total_power
            readings[core] = CoreTelemetry(temperature, utilization, power, self._availability[core])
        snapshot = self.analyzer.analyze(time, readings)
        plan = self.scheduler.plan(snapshot, self.placement.assignments()) if scheduling else None
        detection = plan.detection if plan is not None else self.scheduler.detector.detect(snapshot)
        migrations = self.executor.execute(plan, snapshot, self.placement, timestep) if plan is not None else ()

        workloads = self.placement.loads_at(time)
        duty = self.executor.overhead_loads(self.placement.cores, time, timestep)
        utilization_after = {core: min(1.0, load + duty[core]) for core, load in workloads.items()}
        powers = {core: self.model.estimate_power(utilization_after[core], temperature)
                  for core, temperature in self._temperatures.items()}
        self._temperatures = {core: self.model.advance(temperature, powers[core], timestep)
                              for core, temperature in self._temperatures.items()}
        self.time = (snapshot.cycle + 1) * timestep
        migrations = self.executor.record_feedback(migrations, self._temperatures, self.time)
        result = MulticoreCycle(
            snapshot, detection, plan, migrations, before, self.placement.distribution(), MappingProxyType(workloads),
            MappingProxyType(utilization_after), MappingProxyType({core: power.total_power for core, power in powers.items()}),
            MappingProxyType(dict(self._temperatures)), self.time,
        )
        self._cycles.append(result)
        return result

    def run(self, steps: int, scheduling: bool = True) -> tuple[MulticoreCycle, ...]:
        if type(steps) is not int or steps < 0:
            raise ValueError("Step count must be a non-negative integer.")
        return tuple(self.step(scheduling) for _ in range(steps))
