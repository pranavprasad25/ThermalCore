"""Prioritize measured and forecast thermal concerns without moving workloads."""

from dataclasses import dataclass, replace
from enum import IntEnum
from typing import Optional

from src.thermal import ThermalClass, ThermalConfig, ThermalRiskLevel
from src.thermal.temperature_predictor import CoreId

from .thermal_state import SchedulerCoreState, ThermalStateSnapshot, finite_number


class HotCoreStatus(IntEnum):
    SAFE = 0
    WARNING = 1
    HOT = 2
    CRITICAL = 3


@dataclass(frozen=True)
class HotCoreConfig:
    prediction_window: float = 10.0
    hysteresis: float = 1.0
    detection_interval: float = 0.0

    def __post_init__(self) -> None:
        if not finite_number(self.prediction_window) or self.prediction_window <= 0:
            raise ValueError("The detection prediction window must be positive and finite.")
        if any(not finite_number(value) or value < 0 for value in (self.hysteresis, self.detection_interval)):
            raise ValueError("Hysteresis and detection interval must be non-negative and finite.")


@dataclass(frozen=True)
class HotCoreDetection:
    core: SchedulerCoreState
    status: Optional[HotCoreStatus]
    predicted_temperature: Optional[float]
    rise_rate: Optional[float]
    hot_duration: float
    reasons: tuple[str, ...]
    priority: Optional[int] = None

    @property
    def core_id(self) -> CoreId:
        return self.core.core_id

    @property
    def is_hot_core(self) -> bool:
        return self.status in (HotCoreStatus.HOT, HotCoreStatus.CRITICAL)


@dataclass(frozen=True)
class HotCoreReport:
    snapshot: ThermalStateSnapshot
    cores: tuple[HotCoreDetection, ...]
    prioritized_cores: tuple[HotCoreDetection, ...]
    transitions: tuple[HotCoreDetection, ...]

    @property
    def status_counts(self) -> dict[Optional[HotCoreStatus], int]:
        return {status: sum(core.status == status for core in self.cores) for status in (*HotCoreStatus, None)}


def peak_forecast(core: SchedulerCoreState, window: float) -> Optional[float]:
    prediction = core.thermal.prediction if core.thermal is not None else None
    if prediction is None:
        return None
    return max((forecast.temperature for forecast in prediction.forecasts
                if forecast.horizon <= window and forecast.temperature is not None), default=None)


def _priority(item: HotCoreDetection) -> tuple:
    thermal = item.core.thermal
    risk = thermal.risk if thermal is not None else None
    return (item.status, risk.risk_score if risk is not None else -1,
            item.rise_rate if item.rise_rate is not None else -float("inf"),
            item.predicted_temperature if item.predicted_temperature is not None else -float("inf"),
            item.core.telemetry.temperature, item.hot_duration)


class HotCoreDetector:
    """Use Day 4 thresholds, measured trends, and forecast/risk evidence."""

    def __init__(self, thermal_config: Optional[ThermalConfig] = None, config: Optional[HotCoreConfig] = None) -> None:
        self.thermal_config = thermal_config if thermal_config is not None else ThermalConfig()
        self.config = config if config is not None else HotCoreConfig()
        self.reset()

    def reset(self) -> None:
        self.latest: Optional[HotCoreReport] = None
        self._status_since: dict[CoreId, float] = {}
        self._hot_since: dict[CoreId, float] = {}

    def detect(self, snapshot: ThermalStateSnapshot) -> HotCoreReport:
        if self.latest is not None:
            if snapshot is self.latest.snapshot:
                return replace(self.latest, transitions=())
            if snapshot.run_id is not self.latest.snapshot.run_id or snapshot.cycle == 0:
                self.reset()
            elif snapshot.time <= self.latest.snapshot.time:
                raise ValueError("Detection requires a newer simulation snapshot.")
        previous = {core.core_id: core for core in self.latest.cores} if self.latest is not None else {}
        cores = []
        transitions = []
        time = snapshot.time
        for core in snapshot.cores:
            prior = previous.get(core.core_id)
            current = self._detect_core(core, prior, time)
            old = prior.status if prior is not None else None
            if current.status != old:
                self._status_since[core.core_id] = time
                if prior is not None or current.status not in (None, HotCoreStatus.SAFE):
                    transitions.append(current)
            if current.is_hot_core:
                start = self._hot_since.setdefault(core.core_id, time)
                current = replace(current, hot_duration=time - start)
            else:
                self._hot_since.pop(core.core_id, None)
            cores.append(current)

        present = {core.core_id for core in cores}
        self._hot_since = {core: start for core, start in self._hot_since.items() if core in present}
        self._status_since = {core: start for core, start in self._status_since.items() if core in present}
        ranked = sorted((core for core in cores if core.is_hot_core), key=_priority, reverse=True)
        priorities = {core.core_id: index for index, core in enumerate(ranked, 1)}
        indexed = {core.core_id: replace(core, priority=priorities.get(core.core_id)) for core in cores}
        self.latest = HotCoreReport(snapshot, tuple(indexed.values()), tuple(indexed[core.core_id] for core in ranked),
                                    tuple(indexed[core.core_id] for core in transitions))
        return self.latest

    def _detect_core(self, core: SchedulerCoreState, previous: Optional[HotCoreDetection], time: float) -> HotCoreDetection:
        thermal = core.thermal
        if thermal is None or thermal.classification is None or not core.telemetry.available:
            return HotCoreDetection(core, None, None, None, 0, ("Current thermal analysis is unavailable",))
        state = thermal.classification.state
        temperature = thermal.reading.temperature
        rate = thermal.reading.rise_rate
        forecast = peak_forecast(core, self.config.prediction_window)
        risk = thermal.risk.risk_level if thermal.risk is not None else None
        signals = [(HotCoreStatus.SAFE, "No measured or forecast warning")]
        config = self.thermal_config
        if state in (ThermalClass.CRITICAL, ThermalClass.SEVERE):
            signals.append((HotCoreStatus.CRITICAL, f"Measured thermal state is {state.value}"))
        elif state is ThermalClass.HOT:
            signals.append((HotCoreStatus.HOT, "Measured temperature reached the HOT threshold"))
        elif state is ThermalClass.WARM:
            signals.append((HotCoreStatus.WARNING, "Measured temperature is elevated"))
        if rate is not None and rate >= config.rapid_rise_threshold:
            signals.append((HotCoreStatus.HOT, "Measured temperature is rising rapidly"))
        elif rate is not None and rate > config.trend_tolerance:
            signals.append((HotCoreStatus.WARNING, "Measured temperature is increasing"))
        if forecast is not None and forecast >= config.warning_temperature:
            signals.append((HotCoreStatus.HOT, f"Forecast reaches {forecast:.1f} °C within {self.config.prediction_window:g}s"))
        if risk in (ThermalRiskLevel.VERY_HIGH, ThermalRiskLevel.CRITICAL):
            signals.append((HotCoreStatus.HOT, f"Day 4 risk is {risk.value}"))
        elif risk is ThermalRiskLevel.HIGH:
            signals.append((HotCoreStatus.WARNING, "Day 4 risk is HIGH"))

        status = max(level for level, _ in signals)
        reasons = tuple(reason for level, reason in signals if level != HotCoreStatus.SAFE or status == level)
        if previous is not None and previous.status is not None and status != HotCoreStatus.CRITICAL:
            boundary = config.sustained_high_temperature if previous.status == HotCoreStatus.CRITICAL else config.warning_temperature
            in_release_band = previous.is_hot_core and status < previous.status and temperature > boundary - self.config.hysteresis
            too_soon = time - self._status_since.get(core.core_id, time) < self.config.detection_interval
            if in_release_band or (too_soon and status != previous.status):
                status = previous.status
                reasons += ("Thermal hysteresis is holding the prior state" if in_release_band else
                            "Detection interval is holding the prior state",)
        return HotCoreDetection(core, status, forecast, rate, 0, reasons)
