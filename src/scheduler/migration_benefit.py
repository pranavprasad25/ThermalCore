"""Evaluate temperature, capacity, and overhead before approving a proposal."""

from dataclasses import dataclass
from enum import IntEnum
import math
from typing import Iterable, Optional

from src.thermal.temperature_predictor import CoreId
from src.workload import WorkloadProfile

from .destination import (CapacityReservations, DestinationCandidate, DestinationSelection, DestinationSelector,
                          normalize_weights, unit_interval)
from .hot_core_detector import HotCoreReport, HotCoreStatus, peak_forecast
from .thermal_state import finite_number


@dataclass(frozen=True)
class SchedulableWorkload:
    workload_id: str
    utilization: float
    priority: int = 0
    migratable: bool = True
    migration_scale: float = 1.0
    profile: Optional[WorkloadProfile] = None

    def __post_init__(self) -> None:
        if not isinstance(self.workload_id, str) or not self.workload_id.strip():
            raise ValueError("Workload ID must be a nonempty string.")
        if not finite_number(self.utilization) or not 0 <= self.utilization <= 1:
            raise ValueError("Workload utilization must be in [0, 1].")
        if type(self.priority) is not int or self.priority < 0 or type(self.migratable) is not bool:
            raise ValueError("Provide a non-negative integer priority and boolean migration eligibility.")
        if not finite_number(self.migration_scale) or self.migration_scale < 0:
            raise ValueError("Migration scale must be finite and non-negative.")
        if self.profile is not None and not isinstance(self.profile, WorkloadProfile):
            raise ValueError("Workload profile must be a Day 3 WorkloadProfile.")

    def demand_at(self, time: float) -> float:
        return self.profile.get_workload(time) if self.profile is not None else self.utilization


@dataclass(frozen=True)
class MigrationBenefitConfig:
    min_temperature_reduction: float = .15
    thermal_reference: float = 2.0
    minimum_score: float = .5
    conditional_score: float = .35
    soft_utilization_limit: float = .7
    scheduling_seconds: float = .015
    context_switch_seconds: float = .01
    cache_warmup_seconds: float = .025
    max_overhead_fraction: float = .1
    weights: tuple[float, ...] = (.4, .15, .15, .1, .1, .1)

    def __post_init__(self) -> None:
        values = (self.min_temperature_reduction, self.thermal_reference, self.minimum_score, self.conditional_score,
                  self.soft_utilization_limit, self.scheduling_seconds, self.context_switch_seconds,
                  self.cache_warmup_seconds, self.max_overhead_fraction)
        if any(not finite_number(value) or value < 0 for value in values) or self.thermal_reference == 0:
            raise ValueError("Benefit configuration must be finite and non-negative, with a positive thermal reference.")
        if not 0 <= self.conditional_score <= self.minimum_score <= 1:
            raise ValueError("Benefit score thresholds must be ordered in [0, 1].")
        if not 0 < self.max_overhead_fraction <= 1 or self.soft_utilization_limit > 1:
            raise ValueError("Overhead and utilization limits must be valid fractions.")
        object.__setattr__(self, "weights", normalize_weights(self.weights, 6))


class MigrationDecision(IntEnum):
    NO_ACTION = 0
    REJECTED = 1
    CONDITIONAL = 2
    APPROVED = 3


@dataclass(frozen=True)
class MigrationAssessment:
    workload: Optional[SchedulableWorkload]
    source_core: CoreId
    destination: Optional[DestinationCandidate]
    demand: Optional[float]
    decision: MigrationDecision
    reasons: tuple[str, ...]
    score: Optional[float] = None
    source_before: Optional[float] = None
    destination_before: Optional[float] = None
    source_after: Optional[float] = None
    destination_after: Optional[float] = None
    source_reduction: Optional[float] = None
    pair_peak_reduction: Optional[float] = None
    thermal_risk_reduction: Optional[float] = None
    performance_impact: Optional[float] = None
    overhead_seconds: Optional[float] = None
    marginal_source_power: Optional[float] = None

    @property
    def destination_core(self) -> Optional[CoreId]:
        return self.destination.core.core_id if self.destination is not None else None


class MigrationBenefitCalculator:
    """Compare no-move and with-move Day 3 projections on the same horizon."""

    def __init__(self, selector: DestinationSelector, config: Optional[MigrationBenefitConfig] = None) -> None:
        self.selector = selector
        self.config = config if config is not None else MigrationBenefitConfig()

    def assess_options(self, report: HotCoreReport, selection: DestinationSelection,
                       workload: Optional[SchedulableWorkload], reservations: Optional[CapacityReservations] = None
                       ) -> tuple[MigrationAssessment, ...]:
        candidates = selection.candidates or (None,)
        return tuple(self.evaluate(report, selection, workload, candidate, reservations) for candidate in candidates)

    def evaluate(self, report: HotCoreReport, selection: DestinationSelection, workload: Optional[SchedulableWorkload],
                 candidate: Optional[DestinationCandidate] = None, reservations: Optional[CapacityReservations] = None
                 ) -> MigrationAssessment:
        source_id = selection.source_core
        source = next((item for item in report.cores if item.core_id == source_id), None)
        target = candidate if candidate is not None else selection.selected
        ledger = reservations if reservations is not None else CapacityReservations()
        demand = workload.demand_at(report.snapshot.time) if workload is not None else None

        def decline(reason: str, status: MigrationDecision = MigrationDecision.REJECTED) -> MigrationAssessment:
            return MigrationAssessment(workload, source_id, target, demand, status, (reason,))

        if source is None or source.status is None:
            return decline("Source thermal data is unavailable")
        if not source.is_hot_core:
            return decline("Source does not require thermal intervention", MigrationDecision.NO_ACTION)
        if workload is None or not workload.migratable or demand is None or demand <= 0:
            return decline("Workload is missing, inactive, or ineligible for migration")
        if ledger.contains(workload.workload_id):
            return decline("Workload already has an approved reservation")
        if target is None or target not in selection.candidates:
            return decline(selection.failure_reason or "Destination is unavailable")
        destination = next((item for item in report.cores if item.core_id == target.core.core_id), None)
        source_load = ledger.projected_load(source.core)
        target_load = ledger.projected_load(target.core)
        max_utilization = self.selector.config.max_utilization
        if (destination is None or destination.is_hot_core or destination.status is None or destination.core is not target.core
                or target.core.core_id == source_id or source_load is None or source_load + 1e-9 < demand
                or target_load is None or target_load + demand > max_utilization + 1e-9
                or not math.isclose(target_load + demand, target.utilization_after, abs_tol=1e-9)):
            return decline("Proposal is stale or violates current thermal or capacity limits")

        config = self.config
        horizon = self.selector.config.projection_horizon
        source_temperature = source.core.telemetry.temperature
        destination_temperature = target.core.telemetry.temperature
        forecast = peak_forecast(source.core, horizon)
        hot = self.selector.thermal_config.warning_temperature
        if (source.status != HotCoreStatus.CRITICAL and source.rise_rate is not None
                and source.rise_rate < 0 and forecast is not None and forecast < hot):
            return decline("Source is cooling and forecast below the HOT threshold", MigrationDecision.NO_ACTION)

        model = self.selector.model
        remaining = max(0.0, source_load - demand)
        try:
            baseline = model.project(source_temperature, source_load, horizon)
            projected = model.project(source_temperature, remaining, horizon)
            target_baseline = model.project(destination_temperature, target_load, horizon)
            watts = (model.estimate_power(source_load, source_temperature).total_power
                     - model.estimate_power(remaining, source_temperature).total_power)
        except ValueError as error:
            return decline(f"Thermal or power projection failed: {error}")
        reduction = baseline - projected
        if forecast is not None:
            baseline = max(baseline, forecast)
            projected = baseline - reduction
        prior_target = peak_forecast(target.core, horizon)
        if prior_target is not None:
            target_baseline = max(target_baseline, prior_target)
        target_after = target.projected_temperature
        peak_reduction = max(baseline, target_baseline) - max(projected, target_after)
        critical_span = self.selector.thermal_config.critical_temperature - hot
        risk_reduction = (unit_interval((baseline - hot) / critical_span)
                          - unit_interval((projected - hot) / critical_span))
        balance = (abs(source_load - target_load) - abs(remaining - target.utilization_after) + 1) / 2
        overhead = config.scheduling_seconds + config.context_switch_seconds + config.cache_warmup_seconds * workload.migration_scale
        overhead_ratio = overhead / (config.max_overhead_fraction * horizon)
        contention = unit_interval((target.utilization_after - config.soft_utilization_limit)
                                   / max(1e-9, max_utilization - config.soft_utilization_limit))
        performance = max(contention, unit_interval(overhead / horizon))
        factors = (unit_interval(min(reduction, peak_reduction) / config.thermal_reference), unit_interval(risk_reduction),
                   unit_interval(target.thermal_headroom / self.selector.config.temperature_reference), unit_interval(balance),
                   1 - performance, 1 - unit_interval(overhead_ratio))
        score = math.fsum(weight * factor for weight, factor in zip(config.weights, factors))
        if target_after >= self.selector.thermal_limit or reduction <= 0 or peak_reduction <= 0:
            decision, reason = MigrationDecision.REJECTED, "Projection moves the hotspot or provides no thermal improvement"
        elif overhead_ratio > 1 or performance >= 1:
            decision, reason = MigrationDecision.REJECTED, "Projected contention or migration overhead exceeds the limit"
        elif score >= config.minimum_score and min(reduction, peak_reduction) >= config.min_temperature_reduction:
            decision, reason = MigrationDecision.APPROVED, "Thermal improvement meets the configured benefit and capacity limits"
        elif score >= config.conditional_score:
            decision, reason = MigrationDecision.CONDITIONAL, "Projected improvement needs additional validation"
        else:
            decision, reason = MigrationDecision.REJECTED, "Benefit score is below the configured threshold"
        return MigrationAssessment(workload, source_id, target, demand, decision, (reason,), score, source_temperature,
                                   destination_temperature, projected, target_after, reduction, peak_reduction,
                                   risk_reduction, performance, overhead, watts)

    def evaluate_batch(self, report: HotCoreReport, proposals: Iterable[tuple[CoreId, SchedulableWorkload]]) -> tuple[MigrationAssessment, ...]:
        ledger = CapacityReservations()
        priority = {core.core_id: core.priority for core in report.prioritized_cores}
        results = []
        for source_id, workload in sorted(proposals, key=lambda item: priority.get(item[0], math.inf)):
            selection = self.selector.select(report, source_id, workload.demand_at(report.snapshot.time), ledger)
            options = self.assess_options(report, selection, workload, ledger)
            best = max(options, key=lambda item: (item.decision, item.score if item.score is not None else -1))
            results.append(best)
            if best.decision is MigrationDecision.APPROVED:
                ledger.reserve(source_id, best.destination_core, best.demand, workload.workload_id)
        return tuple(results)
