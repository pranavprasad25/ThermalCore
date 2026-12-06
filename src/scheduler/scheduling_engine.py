"""Coordinate thermal analysis, destination selection, and migration approval."""

from dataclasses import dataclass, replace
from enum import Enum
import math
from typing import Mapping, Optional, Sequence

from src.thermal.temperature_predictor import CoreId

from .destination import CapacityReservations, DestinationSelection, DestinationSelector, normalize_weights, unit_interval
from .hot_core_detector import HotCoreDetector, HotCoreReport
from .migration_benefit import MigrationAssessment, MigrationBenefitCalculator, MigrationDecision, SchedulableWorkload
from .thermal_state import ThermalStateAnalyzer, ThermalStateSnapshot, finite_number


class SchedulerPolicy(Enum):
    THERMAL_FIRST = "THERMAL_FIRST"
    BALANCED = "BALANCED"
    PERFORMANCE_AWARE = "PERFORMANCE_AWARE"


class SchedulingStatus(Enum):
    NORMAL = "NORMAL"
    INTERVENTION_REQUIRED = "INTERVENTION_REQUIRED"
    NO_APPROVED_MIGRATION = "NO_APPROVED_MIGRATION"
    INCOMPLETE_TELEMETRY = "INCOMPLETE_TELEMETRY"


@dataclass(frozen=True)
class PolicyRules:
    weights: tuple[float, ...]
    max_performance_impact: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "weights", normalize_weights(self.weights, 4))
        if not finite_number(self.max_performance_impact) or not 0 <= self.max_performance_impact <= 1:
            raise ValueError("Policy performance limit must be in [0, 1].")


_POLICIES = {
    SchedulerPolicy.THERMAL_FIRST: PolicyRules((.65, .25, .05, .05), .95),
    SchedulerPolicy.BALANCED: PolicyRules((.35, .4, .15, .1), .85),
    SchedulerPolicy.PERFORMANCE_AWARE: PolicyRules((.15, .3, .35, .2), .55),
}


@dataclass(frozen=True)
class SchedulerConfig:
    policy: SchedulerPolicy = SchedulerPolicy.BALANCED
    policy_rules: Optional[PolicyRules] = None
    max_migrations_per_cycle: int = 4
    max_migrations_per_source: int = 1
    workload_cooldown: float = 5.0

    def __post_init__(self) -> None:
        if self.policy not in _POLICIES:
            raise ValueError("Choose a supported scheduling policy.")
        if any(type(value) is not int or value < 1 for value in (self.max_migrations_per_cycle, self.max_migrations_per_source)):
            raise ValueError("Migration counts must be positive integers.")
        if not finite_number(self.workload_cooldown) or self.workload_cooldown < 0:
            raise ValueError("Workload cooldown must be finite and non-negative.")


@dataclass(frozen=True)
class SchedulingEvaluation:
    workload_id: str
    selection: Optional[DestinationSelection]
    assessments: tuple[MigrationAssessment, ...]


@dataclass(frozen=True)
class PlannedMigration:
    assessment: MigrationAssessment
    priority: int
    policy_score: float


@dataclass(frozen=True)
class SchedulingPlan:
    detection: HotCoreReport
    policy: SchedulerPolicy
    system_status: SchedulingStatus
    approved: tuple[PlannedMigration, ...]
    evaluations: tuple[SchedulingEvaluation, ...]
    unresolved_cores: tuple[CoreId, ...]

    @property
    def cycle(self) -> int:
        return self.detection.snapshot.cycle

    @property
    def time(self) -> float:
        return self.detection.snapshot.time

    @property
    def rejected(self) -> tuple[MigrationAssessment, ...]:
        return tuple(item for evaluation in self.evaluations for item in evaluation.assessments
                     if item.decision is not MigrationDecision.APPROVED)


class ThermalAwareScheduler:
    """Generate auditable plans while leaving all workload assignments untouched."""

    def __init__(self, analyzer: Optional[ThermalStateAnalyzer] = None, detector: Optional[HotCoreDetector] = None,
                 calculator: Optional[MigrationBenefitCalculator] = None, config: Optional[SchedulerConfig] = None) -> None:
        self.analyzer = analyzer if analyzer is not None else ThermalStateAnalyzer()
        self.detector = detector if detector is not None else HotCoreDetector(self.analyzer.config)
        if calculator is None:
            calculator = MigrationBenefitCalculator(DestinationSelector(self.analyzer.config))
        self.calculator = calculator
        self.selector = calculator.selector
        self.config = config if config is not None else SchedulerConfig()
        self.rules = self.config.policy_rules or _POLICIES[self.config.policy]
        self.reset()

    def reset(self) -> None:
        self.detector.reset()
        self.latest: Optional[SchedulingPlan] = None
        self._proposed_at: dict[str, float] = {}

    def record_completion(self, workload_id: str, time: float) -> None:
        """Extend a workload's cooldown to the time at which its move actually occurred."""
        self._proposed_at[workload_id] = time

    def plan(self, snapshot: ThermalStateSnapshot, assignments: Mapping[CoreId, Sequence[SchedulableWorkload]]) -> SchedulingPlan:
        if self.latest is not None and self.latest.detection.snapshot is snapshot:
            return self.latest
        if snapshot.cycle == 0 or (self.latest is not None and self.latest.detection.snapshot.run_id is not snapshot.run_id):
            self.reset()
        seen: set[str] = set()
        for workloads in assignments.values():
            for workload in workloads:
                if not isinstance(workload, SchedulableWorkload) or workload.workload_id in seen:
                    raise ValueError("Each schedulable workload must have one unique assignment.")
                seen.add(workload.workload_id)
        report = self.detector.detect(snapshot)
        ledger = CapacityReservations()
        approved = []
        evaluations = []
        uncovered = []
        for source in report.prioritized_cores:
            selected = None
            workloads = assignments.get(source.core_id, ())
            for _ in range(self.config.max_migrations_per_source):
                if len(approved) >= self.config.max_migrations_per_cycle:
                    break
                options = []
                for workload in workloads:
                    if ledger.contains(workload.workload_id):
                        continue
                    evaluation = self._evaluate(report, source.core_id, workload, ledger)
                    evaluations.append(evaluation)
                    options.extend(item for item in evaluation.assessments if item.decision is MigrationDecision.APPROVED)
                if not options:
                    break
                selected = max(options, key=self._policy_score)
                approved.append(PlannedMigration(selected, len(approved) + 1, self._policy_score(selected)))
                ledger.reserve(source.core_id, selected.destination_core, selected.demand, selected.workload.workload_id)
                self._proposed_at[selected.workload.workload_id] = snapshot.time
            if selected is None or selected.source_after >= self.analyzer.config.warning_temperature:
                uncovered.append(source.core_id)
        missing = tuple(core.core_id for core in report.cores if core.status is None)
        if approved:
            status = SchedulingStatus.INTERVENTION_REQUIRED
        elif report.prioritized_cores:
            status = SchedulingStatus.NO_APPROVED_MIGRATION
        elif missing:
            status = SchedulingStatus.INCOMPLETE_TELEMETRY
        else:
            status = SchedulingStatus.NORMAL
        self.latest = SchedulingPlan(report, self.config.policy, status, tuple(approved), tuple(evaluations), tuple(uncovered) + missing)
        return self.latest

    def _evaluate(self, report: HotCoreReport, source: CoreId, workload: SchedulableWorkload,
                  ledger: CapacityReservations) -> SchedulingEvaluation:
        elapsed = report.snapshot.time - self._proposed_at.get(workload.workload_id, -math.inf)
        demand = workload.demand_at(report.snapshot.time)
        if not workload.migratable or elapsed < self.config.workload_cooldown or demand <= 0:
            reason = "Migration cooldown is active" if elapsed < self.config.workload_cooldown else "Workload is inactive or not migratable"
            item = MigrationAssessment(workload, source, None, demand, MigrationDecision.NO_ACTION, (reason,))
            return SchedulingEvaluation(workload.workload_id, None, (item,))
        selection = self.selector.select(report, source, demand, ledger)
        assessments = []
        for item in self.calculator.assess_options(report, selection, workload, ledger):
            if item.decision is MigrationDecision.APPROVED and item.performance_impact > self.rules.max_performance_impact:
                item = replace(item, decision=MigrationDecision.REJECTED,
                               reasons=item.reasons + (f"Exceeds the {self.config.policy.value} performance limit",))
            assessments.append(item)
        return SchedulingEvaluation(workload.workload_id, selection, tuple(assessments))

    def _policy_score(self, item: MigrationAssessment) -> float:
        settings = self.calculator.config
        duration = self.selector.config.projection_horizon
        overhead_limit = settings.max_overhead_fraction * duration
        values = (unit_interval(item.pair_peak_reduction / settings.thermal_reference), item.score,
                  1 - max(item.performance_impact, unit_interval(item.overhead_seconds / overhead_limit)),
                  1 / (1 + item.workload.priority))
        return math.fsum(weight * value for weight, value in zip(self.rules.weights, values))
