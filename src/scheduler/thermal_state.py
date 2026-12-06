"""Join measured CPU telemetry with Day 4 intelligence for each simulation tick."""

from dataclasses import dataclass, field
import math
from typing import Mapping, Optional

from src.simulation.result import SimulationStepResult
from src.thermal import CoreThermalIntelligence, ThermalConfig, ThermalIntelligenceEngine
from src.thermal.temperature_predictor import CoreId


def finite_number(value: float) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def valid_core_id(core_id: CoreId) -> bool:
    return ((type(core_id) is int and core_id >= 0)
            or (isinstance(core_id, str) and bool(core_id) and core_id == core_id.strip()))


@dataclass(frozen=True)
class CoreTelemetry:
    """Day 3 measurements in Celsius, normalized utilization, and watts."""

    temperature: Optional[float]
    utilization: Optional[float]
    power: Optional[float]
    available: bool = True

    def __post_init__(self) -> None:
        if self.temperature is not None and not finite_number(self.temperature):
            raise ValueError("Temperature must be a finite Celsius reading.")
        if self.utilization is not None and (not finite_number(self.utilization) or not 0 <= self.utilization <= 1):
            raise ValueError("Utilization must be a finite fraction from 0 to 1.")
        if self.power is not None and (not finite_number(self.power) or self.power < 0):
            raise ValueError("Measured power must be finite and non-negative.")
        if type(self.available) is not bool:
            raise ValueError("Core availability must be boolean.")

    @classmethod
    def from_step(cls, step: SimulationStepResult) -> "CoreTelemetry":
        return cls(step.temperature, step.workload, step.total_power)


@dataclass(frozen=True)
class SchedulerCoreState:
    core_id: CoreId
    telemetry: CoreTelemetry
    thermal: Optional[CoreThermalIntelligence]


@dataclass(frozen=True)
class ThermalStateSnapshot:
    cycle: int
    time: float
    cores: tuple[SchedulerCoreState, ...]
    failures: Mapping[str, str]
    run_id: object = field(default_factory=object, repr=False, compare=False)


class ThermalStateAnalyzer:
    """Produce one scheduling snapshot from the actual measurements at each tick."""

    def __init__(self, config: Optional[ThermalConfig] = None) -> None:
        self.config = config if config is not None else ThermalConfig()
        self.reset()

    def reset(self) -> None:
        self.intelligence = ThermalIntelligenceEngine(config=self.config)
        self.latest: Optional[ThermalStateSnapshot] = None
        self._run_id = object()

    def analyze_steps(self, steps: Mapping[CoreId, SimulationStepResult]) -> ThermalStateSnapshot:
        times = {step.time for step in steps.values()}
        if len(times) != 1:
            raise ValueError("Supply at least one Day 3 result and use the same time for every core.")
        return self.analyze(times.pop(), {core: CoreTelemetry.from_step(step) for core, step in steps.items()})

    def analyze(self, time: float, readings: Mapping[CoreId, CoreTelemetry]) -> ThermalStateSnapshot:
        if not finite_number(time) or time < 0 or (self.latest is not None and time <= self.latest.time):
            raise ValueError("Simulation time must be finite, non-negative, and strictly increasing until reset.")
        for core_id, reading in readings.items():
            if not valid_core_id(core_id) or not isinstance(reading, CoreTelemetry):
                raise ValueError("Supply valid core IDs and CoreTelemetry readings.")

        temperatures = {core: data.temperature for core, data in readings.items() if data.temperature is not None}
        report = self.intelligence.process_temperatures(temperatures, float(time))
        by_id = {core.core_id: core for core in report.cores if core.core_id in temperatures}
        snapshot = ThermalStateSnapshot(
            0 if self.latest is None else self.latest.cycle + 1, float(time),
            tuple(SchedulerCoreState(core, data, by_id.get(core)) for core, data in readings.items()), report.failures,
            self._run_id,
        )
        self.latest = snapshot
        return snapshot
