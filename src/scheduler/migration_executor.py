"""Revalidate and apply approved workload migrations within the simulator."""

from dataclasses import dataclass, replace
from enum import Enum
import math
from threading import RLock
from types import MappingProxyType
from typing import Iterable, Mapping, Optional, Sequence

from src.thermal.temperature_predictor import CoreId

from .hot_core_detector import HotCoreDetector, HotCoreReport
from .migration_benefit import MigrationDecision, SchedulableWorkload
from .scheduling_engine import PlannedMigration, SchedulingPlan, ThermalAwareScheduler
from .thermal_state import ThermalStateSnapshot, finite_number, valid_core_id


class WorkloadPlacement:
    """One owner per workload, with serialized updates and whole-placement views."""

    def __init__(self, cores: Iterable[CoreId], assignments: Mapping[CoreId, Sequence[SchedulableWorkload]]) -> None:
        self.cores = tuple(cores)
        if any(not valid_core_id(core) for core in self.cores) or len(set(self.cores)) != len(self.cores):
            raise ValueError("Placement requires unique valid core IDs.")
        self._lock = RLock()
        self._workloads: dict[str, SchedulableWorkload] = {}
        self._owners: dict[str, CoreId] = {}
        for core, workloads in assignments.items():
            if not valid_core_id(core) or core not in self.cores:
                raise ValueError(f"Invalid assignment core {core!r}.")
            for workload in workloads:
                if not isinstance(workload, SchedulableWorkload) or workload.workload_id in self._owners:
                    raise ValueError("Every workload must have a unique, valid assignment.")
                self._owners[workload.workload_id] = core
                self._workloads[workload.workload_id] = workload
        if any(self.peak_load(items, 0) > 1.0 + 1e-9 for items in self.assignments().values()):
            raise ValueError("An initial workload assignment exceeds a core's physical capacity.")

    def assignments(self) -> dict[CoreId, tuple[SchedulableWorkload, ...]]:
        with self._lock:
            by_core = {core: [] for core in self.cores}
            for workload_id, core in self._owners.items():
                by_core[core].append(self._workloads[workload_id])
            return {core: tuple(items) for core, items in by_core.items()}

    def distribution(self) -> Mapping[CoreId, tuple[str, ...]]:
        return MappingProxyType({core: tuple(item.workload_id for item in items) for core, items in self.assignments().items()})

    def loads_at(self, time: float) -> dict[CoreId, float]:
        return {core: math.fsum(item.demand_at(time) for item in items) for core, items in self.assignments().items()}

    @staticmethod
    def peak_load(items: Sequence[SchedulableWorkload], time: float, until: Optional[float] = None) -> float:
        """Peak of the sum of the existing piecewise-linear/step workload profiles."""
        times = {time} if until is None else {time, until}
        for workload in items:
            if workload.profile is None:
                continue
            for point in workload.profile.points:
                if point.time >= time and (until is None or point.time <= until):
                    times.add(point.time)
                    if point.time > time:
                        times.add(math.nextafter(point.time, -math.inf))
        return max(math.fsum(workload.demand_at(t) for workload in items) for t in times)


class MigrationStatus(Enum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class MigrationExecutionConfig:
    max_plan_age: float = 1.0
    overhead_utilization: float = .1
    history_size: int = 1000

    def __post_init__(self) -> None:
        if not finite_number(self.max_plan_age) or self.max_plan_age < 0:
            raise ValueError("Plan age limit must be finite and non-negative.")
        if not finite_number(self.overhead_utilization) or not 0 <= self.overhead_utilization <= 1:
            raise ValueError("Overhead utilization must be in [0, 1].")
        if type(self.history_size) is not int or self.history_size < 1:
            raise ValueError("Migration history size must be a positive integer.")


@dataclass(frozen=True)
class MigrationPhase:
    status: MigrationStatus
    cycle: int
    time: float


@dataclass(frozen=True)
class MigrationRecord:
    migration_id: int
    planned: PlannedMigration
    phases: tuple[MigrationPhase, ...]
    distribution_before: Mapping[CoreId, tuple[str, ...]]
    distribution_after: Mapping[CoreId, tuple[str, ...]]
    temperatures_before: Mapping[CoreId, Optional[float]]
    temperatures_after: Optional[Mapping[CoreId, float]]
    overhead_seconds: float
    overhead_core_seconds: float
    reason: Optional[str]

    @property
    def status(self) -> MigrationStatus:
        return self.phases[-1].status


@dataclass(frozen=True)
class _Overhead:
    source: CoreId
    destination: CoreId
    start: float
    end: float


class MigrationExecutor:
    """Recheck thermal benefit and placement, then commit one workload owner change."""

    def __init__(self, scheduler: ThermalAwareScheduler, config: Optional[MigrationExecutionConfig] = None) -> None:
        self.scheduler = scheduler
        self.config = config if config is not None else MigrationExecutionConfig()
        self._lock = RLock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.detector = HotCoreDetector(self.scheduler.analyzer.config, self.scheduler.detector.config)
            self._history: dict[int, MigrationRecord] = {}
            self._handled: dict[tuple[object, int, str], float] = {}
            self._overhead: list[_Overhead] = []
            self._next_id = 1

    def execute(self, plan: SchedulingPlan, live: ThermalStateSnapshot, placement: WorkloadPlacement,
                timestep: float) -> tuple[MigrationRecord, ...]:
        if not finite_number(timestep) or timestep <= 0:
            raise ValueError("Execution timestep must be positive and finite.")
        if not plan.approved:
            return ()
        with self._lock, placement._lock:
            age = live.time - plan.time
            stale = (plan.detection.snapshot.run_id is not live.run_id or live.cycle < plan.cycle
                     or not 0 <= age <= self.config.max_plan_age)
            if self.detector.latest is not None:
                previous = self.detector.latest.snapshot
                stale = stale or (previous.run_id is live.run_id and previous is not live and previous.time >= live.time)
            report = self.detector.detect(live) if not stale else None
            basis = placement.loads_at(live.time)
            overhead = self.overhead_loads(placement.cores, live.time, timestep)
            self._handled = {key: time for key, time in self._handled.items()
                             if key[0] is live.run_id and time >= live.time - self.config.max_plan_age}
            return tuple(self._execute_move(item, plan, live, report, placement, basis, overhead, timestep)
                         for item in sorted(plan.approved, key=lambda move: move.priority))

    def _execute_move(self, planned: PlannedMigration, plan: SchedulingPlan, live: ThermalStateSnapshot,
                      report: Optional[HotCoreReport], placement: WorkloadPlacement, basis: Mapping[CoreId, float],
                      initial_overhead: Mapping[CoreId, float], timestep: float) -> MigrationRecord:
        proposal = planned.assessment
        source = proposal.source_core
        destination = proposal.destination_core
        workload_id = proposal.workload.workload_id if proposal.workload is not None else ""
        token = (live.run_id, plan.cycle, workload_id)
        phases = [MigrationStatus.PENDING, MigrationStatus.VALIDATING]
        before = placement.distribution()
        duration = 0.0
        if report is None:
            reason = "Scheduling plan is stale or belongs to another run"
        elif proposal.decision is not MigrationDecision.APPROVED or not workload_id:
            reason = "Only approved proposals with a workload can be executed"
        elif token in self._handled:
            reason = "Duplicate proposal"
        elif placement._owners.get(workload_id) != source or destination not in placement.cores or destination == source:
            reason = "Workload is no longer on the source or the destination is invalid"
        else:
            reason = None
            self._handled[token] = live.time
            try:
                workload = placement._workloads[workload_id]
                if workload != proposal.workload:
                    raise ValueError("Workload definition changed after planning")
                fresh = self._revalidate(report, placement, basis, initial_overhead, timestep, source, destination, workload)
                duration = fresh.overhead_seconds if fresh.overhead_seconds is not None else 0.0
                self._validate_transfer_capacity(placement, report, source, destination, workload, duration)
            except ValueError as error:
                reason = str(error)
            except Exception as error:
                reason = f"Execution failed during validation: {error}"
                phases.append(MigrationStatus.FAILED)
            else:
                phases.append(MigrationStatus.IN_PROGRESS)
                placement._owners[workload_id] = destination
                if duration > 0:
                    self._overhead.append(_Overhead(source, destination, live.time, live.time + duration))
                phases.append(MigrationStatus.COMPLETED)
                self.scheduler.record_completion(workload_id, live.time)
        if reason is not None and phases[-1] is not MigrationStatus.FAILED:
            phases.append(MigrationStatus.CANCELLED)
        if reason is not None:
            duration = 0.0
        record = MigrationRecord(
            self._next_id, planned, tuple(MigrationPhase(status, live.cycle, live.time) for status in phases),
            before, placement.distribution(), MappingProxyType({core.core_id: core.telemetry.temperature for core in live.cores}),
            None, duration, 2 * duration * self.config.overhead_utilization, reason,
        )
        self._history[record.migration_id] = record
        self._next_id += 1
        if len(self._history) > self.config.history_size:
            del self._history[next(iter(self._history))]
        return record

    def _revalidate(self, report: HotCoreReport, placement: WorkloadPlacement, basis: Mapping[CoreId, float],
                    initial_overhead: Mapping[CoreId, float], timestep: float, source: CoreId, destination: CoreId,
                    workload: SchedulableWorkload):
        time = report.snapshot.time
        loads = placement.loads_at(time)
        overhead = self.overhead_loads(placement.cores, time, timestep)
        adjusted = []
        for item in report.cores:
            core_id = item.core_id
            telemetry = item.core.telemetry
            if telemetry.utilization is not None and core_id in loads:
                extra = max(0.0, telemetry.utilization - basis[core_id])
                load = loads[core_id] + extra + overhead[core_id] - initial_overhead[core_id]
                telemetry = replace(telemetry, utilization=min(1.0, load))
            adjusted.append(replace(item, core=replace(item.core, telemetry=telemetry)))
        current = replace(report, cores=tuple(adjusted))
        selector = self.scheduler.selector
        selection = selector.select(current, source, workload.demand_at(time))
        candidate = next((item for item in selection.candidates if item.core.core_id == destination), None)
        if candidate is None:
            reason = next((item.reason for item in selection.rejected if item.core_id == destination), selection.failure_reason)
            raise ValueError(reason or "Destination no longer meets the scheduling constraints")
        assessment = self.scheduler.calculator.evaluate(current, selection, workload, candidate)
        if (assessment.decision is not MigrationDecision.APPROVED or
                assessment.performance_impact > self.scheduler.rules.max_performance_impact):
            raise ValueError("Migration no longer satisfies thermal benefit or policy limits")
        return assessment

    def _validate_transfer_capacity(self, placement: WorkloadPlacement, report: HotCoreReport, source: CoreId,
                                    destination: CoreId, workload: SchedulableWorkload, duration: float) -> None:
        time = report.snapshot.time
        assignments = placement.assignments()
        target = (*assignments[destination], workload)
        remaining = tuple(item for item in assignments[source] if item.workload_id != workload.workload_id)
        if placement.peak_load(target, time) > self.scheduler.selector.config.max_utilization + 1e-9:
            raise ValueError("Destination lacks capacity at a future workload profile point")
        if duration <= 0:
            return
        end = time + duration
        reserve = self.config.overhead_utilization
        for core, tasks in ((source, remaining), (destination, target)):
            prior = sum(reserve for interval in self._overhead
                        if core in (interval.source, interval.destination) and interval.start < end and interval.end > time)
            if placement.peak_load(tasks, time, end) + prior + reserve > 1 + 1e-9:
                raise ValueError("Insufficient capacity for temporary migration overhead")

    def overhead_loads(self, cores: Iterable[CoreId], start: float, duration: float) -> dict[CoreId, float]:
        loads = dict.fromkeys(cores, 0.0)
        with self._lock:
            for interval in self._overhead:
                overlap = max(0.0, min(start + duration, interval.end) - max(start, interval.start))
                duty = self.config.overhead_utilization * overlap / duration
                for core in (interval.source, interval.destination):
                    if core in loads:
                        loads[core] += duty
        return loads

    def record_feedback(self, records: tuple[MigrationRecord, ...], temperatures: Mapping[CoreId, float],
                        end_time: float) -> tuple[MigrationRecord, ...]:
        after = MappingProxyType(dict(temperatures))
        with self._lock:
            updated = tuple(replace(record, temperatures_after=after) if record.status is MigrationStatus.COMPLETED else record
                            for record in records)
            for record in updated:
                if record.migration_id in self._history:
                    self._history[record.migration_id] = record
            self._overhead = [interval for interval in self._overhead if interval.end > end_time]
            return updated

    def history(self) -> tuple[MigrationRecord, ...]:
        with self._lock:
            return tuple(self._history.values())
