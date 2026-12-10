"""Rank safe migration destinations and reserve projected processing capacity."""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Mapping, Optional

from src.cpu import LinearDVFSMapper, OperatingConditionMapper
from src.power import PowerEstimator, PowerResult
from src.thermal import ThermalConfig, ThermalModel
from src.thermal.temperature_predictor import CoreId

from .hot_core_detector import HotCoreReport, peak_forecast
from .thermal_state import SchedulerCoreState, finite_number


class CoreOperatingModel:
    """Reuse Day 3 power/DVFS and transient temperatures for non-mutating projections."""

    def __init__(self, thermal_model: Optional[ThermalModel] = None, power_estimator: Optional[PowerEstimator] = None,
                 dvfs_mapper: Optional[OperatingConditionMapper] = None) -> None:
        self.thermal = thermal_model if thermal_model is not None else ThermalModel()
        self.power = power_estimator if power_estimator is not None else PowerEstimator()
        self.dvfs = dvfs_mapper if dvfs_mapper is not None else LinearDVFSMapper()

    def estimate_power(self, utilization: float, temperature: float) -> PowerResult:
        operating = self.dvfs.map_workload(utilization)
        return self.power.estimate(utilization, operating.voltage, operating.frequency, temperature,
                                   activity_factor=operating.activity_factor)

    def project(self, temperature: float, utilization: float, duration: float) -> float:
        power = self.estimate_power(utilization, temperature)
        return self.advance(temperature, power, duration)

    def advance(self, temperature: float, power: PowerResult, duration: float) -> float:
        return self.thermal.project_temperature(temperature, power, duration)


class CapacityReservations:
    """Track inbound and outbound demands for one proposal batch, without executing them."""

    def __init__(self) -> None:
        self._changes: dict[CoreId, float] = {}
        self._workloads: set[str] = set()

    def projected_load(self, core: SchedulerCoreState) -> Optional[float]:
        base = core.telemetry.utilization
        return None if base is None else base + self._changes.get(core.core_id, 0.0)

    def contains(self, workload_id: str) -> bool:
        return workload_id in self._workloads

    def reserve(self, source: CoreId, destination: CoreId, demand: float, workload_id: Optional[str] = None) -> None:
        if source == destination or not finite_number(demand) or not 0 < demand <= 1:
            raise ValueError("Reserve a positive utilization fraction between distinct cores.")
        if workload_id is not None:
            if self.contains(workload_id):
                raise ValueError(f"Workload {workload_id!r} already has a reservation.")
            self._workloads.add(workload_id)
        self._changes[source] = self._changes.get(source, 0.0) - demand
        self._changes[destination] = self._changes.get(destination, 0.0) + demand


@dataclass(frozen=True)
class DestinationConfig:
    max_utilization: float = 0.9
    projection_horizon: float = 10.0
    thermal_limit: Optional[float] = None
    temperature_reference: float = 30.0
    power_reference: float = 25.0
    suitability_weights: tuple[float, ...] = (.2, .25, .25, .2, .1)
    min_source_gap: float = 0.0

    def __post_init__(self) -> None:
        if not finite_number(self.max_utilization) or not 0 < self.max_utilization <= 1:
            raise ValueError("Destination utilization limit must be in (0, 1].")
        for value in (self.projection_horizon, self.temperature_reference, self.power_reference):
            if not finite_number(value) or value <= 0:
                raise ValueError("Projection horizon and score references must be positive and finite.")
        if self.thermal_limit is not None and not finite_number(self.thermal_limit):
            raise ValueError("Destination thermal limit must be finite.")
        if not finite_number(self.min_source_gap) or self.min_source_gap < 0:
            raise ValueError("Required temperature gap must be finite and non-negative.")
        object.__setattr__(self, "suitability_weights", normalize_weights(self.suitability_weights, 5))


def normalize_weights(weights: tuple[float, ...], count: int) -> tuple[float, ...]:
    if len(weights) != count or any(not finite_number(w) or w < 0 for w in weights) or not any(weights):
        raise ValueError(f"Provide {count} finite non-negative weights with at least one positive weight.")
    peak = max(weights)
    scaled = tuple(w / peak for w in weights)
    total = math.fsum(scaled)
    return tuple(w / total for w in scaled)


def unit_interval(value: float) -> float:
    return min(1.0, max(0.0, value))


class DestinationStatus(Enum):
    SELECTED = "SELECTED"
    NO_DESTINATION = "NO_DESTINATION"


@dataclass(frozen=True)
class DestinationCandidate:
    core: SchedulerCoreState
    utilization_after: float
    available_capacity: float
    projected_temperature: float
    thermal_headroom: float
    estimated_power: float
    suitability_score: float


@dataclass(frozen=True)
class DestinationRejection:
    core_id: CoreId
    reason: str


@dataclass(frozen=True)
class DestinationSelection:
    source_core: CoreId
    source_temperature: Optional[float]
    workload_demand: Optional[float]
    candidates: tuple[DestinationCandidate, ...]
    rejected: tuple[DestinationRejection, ...]
    failure_reason: Optional[str] = None

    @property
    def selected(self) -> Optional[DestinationCandidate]:
        return self.candidates[0] if self.candidates else None

    @property
    def alternatives(self) -> tuple[DestinationCandidate, ...]:
        return self.candidates[1:]

    @property
    def status(self) -> DestinationStatus:
        return DestinationStatus.SELECTED if self.candidates else DestinationStatus.NO_DESTINATION


class DestinationSelector:
    def __init__(self, thermal_config: Optional[ThermalConfig] = None, config: Optional[DestinationConfig] = None,
                 model: Optional[CoreOperatingModel] = None) -> None:
        self.thermal_config = thermal_config if thermal_config is not None else ThermalConfig()
        self.config = config if config is not None else DestinationConfig()
        self.model = model if model is not None else CoreOperatingModel(ThermalModel(config=self.thermal_config))

    @property
    def thermal_limit(self) -> float:
        limit = self.config.thermal_limit
        return self.thermal_config.warning_temperature if limit is None else limit

    def select(self, report: HotCoreReport, source_id: CoreId, demand: Optional[float],
               reservations: Optional[CapacityReservations] = None) -> DestinationSelection:
        source = next((item for item in report.cores if item.core_id == source_id), None)
        temperature = source.core.telemetry.temperature if source else None
        if source is None or not source.is_hot_core:
            return DestinationSelection(source_id, temperature, demand, (), (), "Source does not require intervention")
        if demand is None or not finite_number(demand) or not 0 < demand <= 1:
            return DestinationSelection(source_id, temperature, demand, (), (), "Workload demand is missing or invalid")
        ledger = reservations if reservations is not None else CapacityReservations()
        source_load = ledger.projected_load(source.core)
        if source_load is None or demand > source_load + 1e-9:
            return DestinationSelection(source_id, temperature, demand, (), (), "Workload demand exceeds the available source load")
        candidates = []
        rejected = []
        for item in report.cores:
            if item.core_id == source_id:
                continue
            if item.is_hot_core or item.status is None:
                rejected.append(DestinationRejection(item.core_id, "Core is hot, unavailable, or missing thermal data"))
                continue
            candidate, reason = self._evaluate(item.core, demand, ledger)
            if (candidate is not None and self.config.min_source_gap > 0
                    and candidate.projected_temperature > temperature - self.config.min_source_gap):
                reason = "Projected destination leaves too little margin below the measured source"
                candidate = None
            if candidate is not None:
                candidates.append(candidate)
            else:
                rejected.append(DestinationRejection(item.core_id, reason))
        candidates.sort(key=lambda item: item.suitability_score, reverse=True)
        return DestinationSelection(source_id, temperature, demand, tuple(candidates), tuple(rejected),
                                    None if candidates else "No destination meets thermal and capacity limits")

    def recommend_all(self, report: HotCoreReport, demands: Mapping[CoreId, float]) -> tuple[DestinationSelection, ...]:
        reservations = CapacityReservations()
        selections = []
        for source in report.prioritized_cores:
            result = self.select(report, source.core_id, demands.get(source.core_id), reservations)
            selections.append(result)
            if result.selected is not None:
                reservations.reserve(source.core_id, result.selected.core.core_id, result.workload_demand)
        return tuple(selections)

    def _evaluate(self, core: SchedulerCoreState, demand: float,
                  reservations: CapacityReservations) -> tuple[Optional[DestinationCandidate], str]:
        load = reservations.projected_load(core)
        temperature = core.telemetry.temperature
        if load is None or temperature is None or not 0 <= load <= 1:
            return None, "Temperature or utilization is unavailable"
        config = self.config
        new_load = load + demand
        if new_load > config.max_utilization + 1e-9:
            return None, "Insufficient processing capacity after reservations"
        limit = self.thermal_limit
        forecast = peak_forecast(core, config.projection_horizon)
        if temperature >= limit or (forecast is not None and forecast >= limit):
            return None, "Current temperature or forecast reaches the destination limit"
        try:
            baseline = self.model.project(temperature, core.telemetry.utilization, config.projection_horizon)
            loaded = self.model.project(temperature, min(new_load, 1.0), config.projection_horizon)
            additional_heat = max(0.0, loaded - baseline)
            projected = max(temperature, loaded, forecast + additional_heat if forecast is not None else loaded)
            estimated_power = self.model.estimate_power(min(new_load, 1.0), temperature).total_power
        except ValueError as error:
            return None, f"Power or thermal projection failed: {error}"
        if not finite_number(projected) or projected >= limit:
            return None, "Projected temperature with added workload reaches the destination limit"

        headroom = limit - projected
        capacity = max(0.0, config.max_utilization - new_load)
        projected = float(projected)
        values = ((limit - temperature) / config.temperature_reference, headroom / config.temperature_reference,
                  capacity / config.max_utilization, 1.0 - load, 1.0 - estimated_power / config.power_reference)
        score = math.fsum(weight * unit_interval(value) for weight, value in zip(config.suitability_weights, values))
        return DestinationCandidate(core, new_load, capacity, projected, headroom, estimated_power, score), ""
