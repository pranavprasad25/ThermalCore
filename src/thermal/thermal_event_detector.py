"""Transition-based thermal events, recovery tracking, and history reporting."""

from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum
import math
from types import MappingProxyType
from typing import Mapping, Optional

from .future_hotspot_predictor import CoreFutureHotspot, FutureHotspotPredictor, FutureHotspotReport, FutureHotspotStatus
from .hotspot_detector import CoreTemperatureTrend, ThermalSnapshot
from .temperature_monitor import CoreThermalState
from .temperature_predictor import CoreId, Timestamp
from .thermal_classifier import CoreThermalClassification, CpuThermalClassification, ThermalClass
from .thermal_risk_scorer import CpuThermalRisk, ThermalRiskScorer


class ThermalEventType(Enum):
    TEMPERATURE_SPIKE = "TEMPERATURE_SPIKE"
    TEMPERATURE_RISING = "TEMPERATURE_RISING"
    RAPID_HEATING = "RAPID_HEATING"
    HOT_THRESHOLD_CROSSED = "HOT_THRESHOLD_CROSSED"
    HOTSPOT_DETECTED = "HOTSPOT_DETECTED"
    CRITICAL_THRESHOLD_CROSSED = "CRITICAL_THRESHOLD_CROSSED"
    SEVERE_THRESHOLD_CROSSED = "SEVERE_THRESHOLD_CROSSED"
    FUTURE_HOTSPOT_WARNING = "FUTURE_HOTSPOT_WARNING"
    PREDICTED_OVERHEATING = "PREDICTED_OVERHEATING"
    COOLING_DETECTED = "COOLING_DETECTED"
    THERMAL_RECOVERY = "THERMAL_RECOVERY"


class ThermalEventSeverity(Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ThermalEventStatus(Enum):
    ACTIVE = "ACTIVE"
    RESOLVED = "RESOLVED"


_EVENT_DETAILS = {
    ThermalEventType.TEMPERATURE_SPIKE: (ThermalEventSeverity.WARNING, "Sudden rise between consecutive readings"),
    ThermalEventType.TEMPERATURE_RISING: (ThermalEventSeverity.INFO, "Core temperature is rising"),
    ThermalEventType.RAPID_HEATING: (ThermalEventSeverity.WARNING, "Core temperature is rising rapidly"),
    ThermalEventType.HOT_THRESHOLD_CROSSED: (ThermalEventSeverity.WARNING, "Core reached the HOT temperature band"),
    ThermalEventType.HOTSPOT_DETECTED: (ThermalEventSeverity.HIGH, "Core is a current thermal hotspot"),
    ThermalEventType.CRITICAL_THRESHOLD_CROSSED: (ThermalEventSeverity.CRITICAL, "Core reached the CRITICAL temperature band"),
    ThermalEventType.SEVERE_THRESHOLD_CROSSED: (ThermalEventSeverity.CRITICAL, "Core entered the SEVERE temperature band"),
    ThermalEventType.FUTURE_HOTSPOT_WARNING: (ThermalEventSeverity.HIGH, "Forecast crosses the hotspot threshold"),
    ThermalEventType.PREDICTED_OVERHEATING: (ThermalEventSeverity.HIGH, "Forecast enters the SEVERE temperature band"),
    ThermalEventType.COOLING_DETECTED: (ThermalEventSeverity.INFO, "Trend changed to cooling"),
    ThermalEventType.THERMAL_RECOVERY: (ThermalEventSeverity.INFO, "Core remained below the recovery threshold"),
}


@dataclass(frozen=True)
class ThermalEventConfig:
    spike_temperature_change: float = 5.0
    spike_rate: Optional[float] = None
    rapid_heating_rate: Optional[float] = None
    threshold_hysteresis: float = 1.0
    recovery_temperature: Optional[float] = None
    recovery_readings: int = 2
    history_size: int = 1000
    severities: Mapping[ThermalEventType, ThermalEventSeverity] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for value in (self.spike_temperature_change, self.spike_rate, self.rapid_heating_rate):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("Spike and rapid-heating thresholds must be positive and finite.")
        if not math.isfinite(self.threshold_hysteresis) or self.threshold_hysteresis < 0:
            raise ValueError("Threshold hysteresis must be non-negative and finite.")
        if self.recovery_temperature is not None and not math.isfinite(self.recovery_temperature):
            raise ValueError("Recovery temperature must be finite.")
        for value in (self.recovery_readings, self.history_size):
            if type(value) is not int or value < 1:
                raise ValueError("Recovery readings and history size must be positive integers.")
        if any(not isinstance(kind, ThermalEventType) or not isinstance(severity, ThermalEventSeverity)
               for kind, severity in self.severities.items()):
            raise ValueError("Specify overrides using thermal event types and severity values.")
        object.__setattr__(self, "severities", MappingProxyType(dict(self.severities)))


@dataclass(frozen=True)
class ThermalEvent:
    event_id: int
    core_id: CoreId
    event_type: ThermalEventType
    severity: ThermalEventSeverity
    timestamp: Optional[Timestamp]
    current_temperature: float
    previous_temperature: Optional[float]
    temperature_difference: Optional[float]
    rise_rate: Optional[float]
    state: ThermalClass
    risk_score: Optional[float]
    predicted_temperature: Optional[float]
    prediction_horizon: Optional[float]
    time_to_hotspot: Optional[float]
    description: str
    status: ThermalEventStatus
    resolved_at: Optional[Timestamp] = None

    def __str__(self) -> str:
        return (f"[{self.timestamp}] Core {self.core_id} | {self.event_type.value} | {self.severity.value} | "
                f"{self.current_temperature:.1f} °C | {self.status.value} | {self.description}")


@dataclass(frozen=True)
class ThermalEventSummary:
    total_events: int
    severity_counts: Mapping[ThermalEventSeverity, int]
    active_events: int
    resolved_events: int
    most_affected_core: Optional[CoreId]
    most_common_type: Optional[ThermalEventType]
    most_recent_event: Optional[ThermalEvent]


@dataclass
class _CoreObservation:
    timestamp: Optional[Timestamp]
    temperature: float
    trend: CoreTemperatureTrend
    recovering: bool = False
    recovery_count: int = 0


@dataclass(frozen=True)
class _EventInput:
    reading: CoreThermalState
    core: CoreThermalClassification
    is_hotspot: bool
    risk_score: Optional[float]
    future: Optional[CoreFutureHotspot]


class ThermalEventDetector:
    """Log one event per active condition and track recovery on fresh readings.

    Threshold events resolve after the temperature leaves a hysteresis band.
    A distinct recovery event requires consecutive safer readings after a
    dangerous state. History is bounded independently of active conditions.
    """

    def __init__(
        self, future_predictor: FutureHotspotPredictor, risk_scorer: Optional[ThermalRiskScorer] = None,
        config: Optional[ThermalEventConfig] = None,
    ) -> None:
        self.future_predictor = future_predictor
        self.classifier = future_predictor.predictor.classifier
        self.hotspot_detector = self.classifier.hotspot_detector
        self.monitor = self.hotspot_detector.monitor
        self.risk_scorer = risk_scorer if risk_scorer is not None else ThermalRiskScorer(self.classifier)
        self.config = config if config is not None else ThermalEventConfig()
        self._active: dict[tuple[CoreId, ThermalEventType], ThermalEvent] = {}
        self._history: dict[int, ThermalEvent] = {}
        self._previous: dict[CoreId, _CoreObservation] = {}
        self._next_event_id = 1

    def detect_events(self, core_id: Optional[CoreId] = None) -> tuple[ThermalEvent, ...]:
        """Analyze all current readings, or only generate events for a selected core."""
        if core_id is not None:
            reading = self.hotspot_detector.get_core_reading(core_id)
            if reading is None:
                return ()
            core_id = reading.core_id
        snapshot = self.hotspot_detector.get_thermal_snapshot()
        classification = self.classifier.classify_cpu(snapshot)
        risk = self.risk_scorer.analyze_cpu(snapshot, classification)
        future = self.future_predictor.analyze(snapshot=snapshot)
        return self.process_snapshot(snapshot, classification, risk, future, core_id=core_id)

    def process_snapshot(
        self, snapshot: ThermalSnapshot, classification: CpuThermalClassification,
        risk: Optional[CpuThermalRisk] = None, future: Optional[FutureHotspotReport] = None,
        *, core_id: Optional[CoreId] = None,
    ) -> tuple[ThermalEvent, ...]:
        """Record new transitions using one set of component results from the same update."""
        hotspot_ids = {item.core_id for item in snapshot.hotspots}
        risk_scores = {item.core_id: item.risk_score for item in risk.cores} if risk is not None else {}
        future_cores = {item.core_id: item for item in future.cores} if future is not None else {}
        if core_id is None:
            present = {core.core_id for core in snapshot.cores}
            for removed in self._previous.keys() - present:
                for key in tuple(self._active):
                    if key[0] == removed:
                        self._resolve(key, None)
                del self._previous[removed]
        events = []
        for core in classification.cores:
            if core_id is not None and core_id != core.core_id:
                continue
            reading = self.monitor.get_latest_reading(core.core_id)
            if reading is not None:
                inputs = _EventInput(reading, core, core.core_id in hotspot_ids,
                                     risk_scores.get(core.core_id), future_cores.get(core.core_id))
                events.extend(self._detect_core(inputs))
        return tuple(events)

    def _detect_core(self, inputs: _EventInput) -> list[ThermalEvent]:
        core = inputs.core
        timestamp = inputs.reading.current_timestamp
        last = self._previous.get(core.core_id)
        elapsed = self.monitor.elapsed_seconds(timestamp, last.timestamp) if last is not None else None
        if last is not None:
            if elapsed is not None and elapsed < 0:
                return []
            if (elapsed == 0 or last.timestamp == timestamp) and last.temperature == core.temperature:
                return []
        observation = _CoreObservation(timestamp, core.temperature, core.trend)
        if last is not None:
            observation.recovering = last.recovering
            observation.recovery_count = last.recovery_count
        self._previous[core.core_id] = observation

        events = []
        for event_type, condition in self._conditions(inputs, last).items():
            key = (core.core_id, event_type)
            if condition is True and key not in self._active:
                events.append(self._record(inputs, event_type))
            elif condition is False and key in self._active:
                self._resolve(key, timestamp)

        recovery_temperature = self.config.recovery_temperature
        if recovery_temperature is None:
            recovery_temperature = self.hotspot_detector.config.warning_temperature
        dangerous = inputs.is_hotspot or core.state in (ThermalClass.CRITICAL, ThermalClass.SEVERE)
        if dangerous:
            observation.recovering = True
            observation.recovery_count = 0
        elif core.temperature >= recovery_temperature:
            observation.recovery_count = 0
        elif observation.recovering and (elapsed is None or elapsed > 0):
            observation.recovery_count += 1
            if observation.recovery_count >= self.config.recovery_readings:
                events.append(self._record(inputs, ThermalEventType.THERMAL_RECOVERY, resolved=True))
                observation.recovering = False
        return events

    def _conditions(self, inputs: _EventInput, last: Optional[_CoreObservation]) -> dict[ThermalEventType, Optional[bool]]:
        core = inputs.core
        config = self.hotspot_detector.config
        rate = core.rise_rate
        future = inputs.future
        kind = ThermalEventType
        trend = CoreTemperatureTrend
        delta = inputs.reading.temperature_difference
        rapid = None
        if rate is not None:
            rapid = core.trend is trend.RAPIDLY_INCREASING
            if self.config.rapid_heating_rate is not None:
                rapid = rate >= self.config.rapid_heating_rate

        future_warning = None
        predicted_overheating = None
        if future is not None and future.peak_forecast is not None:
            future_warning = future.status is FutureHotspotStatus.FUTURE_HOTSPOT
            predicted_overheating = future.predicted_severity is ThermalClass.SEVERE
        if inputs.is_hotspot:
            future_warning = False
        if core.state is ThermalClass.SEVERE:
            predicted_overheating = False

        cooling = None
        if core.trend is not trend.UNKNOWN:
            from_warmer_trend = last is not None and last.trend in (trend.STABLE, trend.INCREASING, trend.RAPIDLY_INCREASING)
            cooling = (core.trend is trend.DECREASING and
                       (from_warmer_trend or (core.core_id, kind.COOLING_DETECTED) in self._active))

        def threshold(event_type: ThermalEventType, boundary: float, entered: bool) -> bool:
            holding = (core.core_id, event_type) in self._active
            return entered or (holding and core.temperature > boundary - self.config.threshold_hysteresis)

        return {
            kind.TEMPERATURE_SPIKE: (None if rate is None or delta is None else
                                     rate >= (self.config.spike_rate or config.spike_threshold)
                                     and delta >= self.config.spike_temperature_change),
            kind.TEMPERATURE_RISING: None if rapid is None else core.trend is trend.INCREASING and not rapid,
            kind.RAPID_HEATING: rapid,
            kind.HOT_THRESHOLD_CROSSED: threshold(kind.HOT_THRESHOLD_CROSSED, config.warning_temperature,
                                                  core.state not in (ThermalClass.NORMAL, ThermalClass.WARM)),
            kind.HOTSPOT_DETECTED: threshold(kind.HOTSPOT_DETECTED, self.hotspot_detector.hotspot_threshold,
                                             inputs.is_hotspot),
            kind.CRITICAL_THRESHOLD_CROSSED: threshold(kind.CRITICAL_THRESHOLD_CROSSED, config.sustained_high_temperature,
                                                       core.state in (ThermalClass.CRITICAL, ThermalClass.SEVERE)),
            kind.SEVERE_THRESHOLD_CROSSED: threshold(kind.SEVERE_THRESHOLD_CROSSED, config.critical_temperature,
                                                     core.state is ThermalClass.SEVERE),
            kind.FUTURE_HOTSPOT_WARNING: future_warning,
            kind.PREDICTED_OVERHEATING: predicted_overheating,
            kind.COOLING_DETECTED: cooling,
        }

    def _record(self, inputs: _EventInput, kind: ThermalEventType, resolved: bool = False) -> ThermalEvent:
        core, reading, future = inputs.core, inputs.reading, inputs.future
        severity, description = _EVENT_DETAILS[kind]
        forecast = None
        if future is not None:
            if kind is ThermalEventType.FUTURE_HOTSPOT_WARNING:
                forecast = future.first_hotspot_forecast
            elif kind is ThermalEventType.PREDICTED_OVERHEATING:
                forecast = future.peak_forecast
        event = ThermalEvent(
            self._next_event_id, core.core_id, kind, self.config.severities.get(kind, severity),
            reading.current_timestamp, core.temperature, reading.previous_temperature, reading.temperature_difference,
            core.rise_rate, core.state, inputs.risk_score, forecast.temperature if forecast else None,
            forecast.horizon if forecast else None, future.time_to_hotspot if forecast and future else None,
            description, ThermalEventStatus.RESOLVED if resolved else ThermalEventStatus.ACTIVE,
            reading.current_timestamp if resolved else None,
        )
        self._history[event.event_id] = event
        self._next_event_id += 1
        if not resolved:
            self._active[(core.core_id, kind)] = event
        if len(self._history) > self.config.history_size:
            del self._history[next(iter(self._history))]
        return event

    def _resolve(self, key: tuple[CoreId, ThermalEventType], timestamp: Optional[Timestamp]) -> None:
        event = self._active.pop(key)
        if event.event_id in self._history:
            self._history[event.event_id] = replace(event, status=ThermalEventStatus.RESOLVED, resolved_at=timestamp)

    def get_events(
        self, *, core_id: Optional[CoreId] = None, event_type: Optional[ThermalEventType] = None,
        severity: Optional[ThermalEventSeverity] = None,
    ) -> tuple[ThermalEvent, ...]:
        return tuple(event for event in self._history.values() if
                     (core_id is None or event.core_id == core_id) and
                     (event_type is None or event.event_type is event_type) and
                     (severity is None or event.severity is severity))

    def get_recent_events(self, limit: int = 10, *, core_id: Optional[CoreId] = None) -> tuple[ThermalEvent, ...]:
        if type(limit) is not int or limit < 0:
            raise ValueError("Recent event limit must be a non-negative integer.")
        return self.get_events(core_id=core_id)[-limit:] if limit else ()

    def get_active_events(self, core_id: Optional[CoreId] = None) -> tuple[ThermalEvent, ...]:
        return tuple(event for event in self._active.values() if core_id is None or event.core_id == core_id)

    def get_resolved_events(self, core_id: Optional[CoreId] = None) -> tuple[ThermalEvent, ...]:
        return tuple(event for event in self.get_events(core_id=core_id) if event.status is ThermalEventStatus.RESOLVED)

    def summarize(self) -> ThermalEventSummary:
        """Summarize retained history and the live set of active events."""
        history = self.get_events()
        counts = Counter(event.severity for event in history)
        affected = Counter(event.core_id for event in history).most_common(1)
        common = Counter(event.event_type for event in history).most_common(1)
        return ThermalEventSummary(len(history), {severity: counts[severity] for severity in ThermalEventSeverity},
                                   len(self._active), len(self.get_resolved_events()),
                                   affected[0][0] if affected else None, common[0][0] if common else None,
                                   history[-1] if history else None)
