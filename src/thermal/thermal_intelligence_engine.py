"""Coordinate Day 4 thermal analysis and issue explainable recommendations."""

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
import math
from statistics import mean
from types import MappingProxyType
from typing import Callable, Mapping, Optional, TypeVar

from .config import ThermalConfig
from .future_hotspot_predictor import CoreFutureHotspot, FutureHotspotPredictor, FutureHotspotReport, FutureHotspotStatus
from .hotspot_detector import CoreTemperatureReading, CoreTemperatureTrend, Hotspot, HotspotDetector, ThermalSnapshot
from .temperature_monitor import TemperatureMonitor
from .temperature_predictor import CoreId, CoreTemperaturePrediction, PredictionConfidence, TemperaturePredictor, Timestamp
from .thermal_classifier import CoreThermalClassification, CpuThermalClassification, ThermalClass, ThermalClassifier
from .thermal_event_detector import ThermalEvent, ThermalEventDetector, ThermalEventSeverity, ThermalEventSummary
from .thermal_risk_scorer import CoreThermalRisk, CpuThermalRisk, ThermalRiskLevel, ThermalRiskScorer


class RecommendationLevel(Enum):
    NORMAL = "NORMAL"
    MONITOR = "MONITOR"
    WARNING = "WARNING"
    HIGH_RISK = "HIGH_RISK"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class ThermalRecommendationConfig:
    warning_margin: float = 2.0
    priority_horizon: float = 10.0
    minimum_priority_confidence: PredictionConfidence = PredictionConfidence.MEDIUM
    recent_events_per_core: int = 5

    def __post_init__(self) -> None:
        if not math.isfinite(self.warning_margin) or self.warning_margin < 0:
            raise ValueError("The recommendation warning margin must be non-negative and finite.")
        if not math.isfinite(self.priority_horizon) or self.priority_horizon <= 0:
            raise ValueError("The recommendation priority horizon must be positive and finite.")
        if not isinstance(self.minimum_priority_confidence, PredictionConfidence):
            raise ValueError("The recommendation confidence must be a prediction confidence level.")
        if type(self.recent_events_per_core) is not int or self.recent_events_per_core < 0:
            raise ValueError("The recent event count must be a non-negative integer.")


@dataclass(frozen=True)
class ThermalRecommendation:
    level: RecommendationLevel
    action: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CoreThermalIntelligence:
    reading: CoreTemperatureReading
    previous_temperature: Optional[float]
    temperature_difference: Optional[float]
    latest_timestamp: Optional[Timestamp]
    temperature_history: tuple[tuple[Timestamp, float], ...]
    classification: Optional[CoreThermalClassification]
    current_hotspot: Optional[Hotspot]
    is_hottest: Optional[bool]
    risk: Optional[CoreThermalRisk]
    prediction: Optional[CoreTemperaturePrediction]
    future_hotspot: Optional[CoreFutureHotspot]
    active_events: tuple[ThermalEvent, ...]
    recent_events: tuple[ThermalEvent, ...]
    recommendation: ThermalRecommendation

    @property
    def core_id(self) -> CoreId:
        return self.reading.core_id


@dataclass(frozen=True)
class CpuThermalIntelligence:
    cores: tuple[CoreThermalIntelligence, ...]
    priority_order: tuple[CoreId, ...]
    average_temperature: Optional[float]
    maximum_temperature: Optional[float]
    hotspot_snapshot: Optional[ThermalSnapshot]
    classification: Optional[CpuThermalClassification]
    risk: Optional[CpuThermalRisk]
    future_hotspots: Optional[FutureHotspotReport]
    new_events: tuple[ThermalEvent, ...]
    active_events: tuple[ThermalEvent, ...]
    event_summary: Optional[ThermalEventSummary]
    overall_recommendation: Optional[ThermalRecommendation]
    explanation: str
    failures: Mapping[str, str]

    @property
    def core_count(self) -> int:
        return len(self.cores)

    @property
    def hottest_core_id(self) -> Optional[CoreId]:
        hottest = self.hotspot_snapshot.hottest_core if self.hotspot_snapshot is not None else None
        return hottest.core_id if hottest is not None else None

    @property
    def highest_risk_core_id(self) -> Optional[CoreId]:
        highest = self.risk.highest_risk_core if self.risk is not None else None
        return highest.core_id if highest is not None else None

    @property
    def overall_state(self) -> Optional[ThermalClass]:
        return self.classification.state if self.classification is not None else None

    @property
    def current_hotspot_count(self) -> Optional[int]:
        return self.hotspot_snapshot.hotspot_count if self.hotspot_snapshot is not None else None

    @property
    def predicted_hotspot_count(self) -> Optional[int]:
        if self.future_hotspots is None or "temperature_prediction" in self.failures:
            return None
        return self.future_hotspots.future_hotspot_count

    @property
    def approaching_hotspot_count(self) -> Optional[int]:
        if self.future_hotspots is None or "temperature_prediction" in self.failures:
            return None
        return self.future_hotspots.approaching_hotspot_count

    @property
    def critical_event_count(self) -> Optional[int]:
        if self.event_summary is None:
            return None
        return self.event_summary.severity_counts[ThermalEventSeverity.CRITICAL]


_LEVEL_RANK = {level: rank for rank, level in enumerate(RecommendationLevel)}
_CONFIDENCE_RANK = {level: rank for rank, level in enumerate(PredictionConfidence)}
_ACTIONS = {
    RecommendationLevel.NORMAL: "Continue normal operation.",
    RecommendationLevel.MONITOR: "Monitor this core closely.",
    RecommendationLevel.WARNING: "Prepare for possible thermal intervention.",
    RecommendationLevel.HIGH_RISK: "Give this core priority thermal attention.",
    RecommendationLevel.CRITICAL: "This core requires immediate thermal attention.",
}
_RISK_RECOMMENDATIONS = dict(zip(ThermalRiskLevel, RecommendationLevel))
_STATE_RECOMMENDATIONS = {
    ThermalClass.HOT: RecommendationLevel.WARNING,
    ThermalClass.CRITICAL: RecommendationLevel.HIGH_RISK,
    ThermalClass.SEVERE: RecommendationLevel.CRITICAL,
}
_EVENT_RECOMMENDATIONS = {
    ThermalEventSeverity.WARNING: RecommendationLevel.MONITOR,
    ThermalEventSeverity.HIGH: RecommendationLevel.WARNING,
    ThermalEventSeverity.CRITICAL: RecommendationLevel.HIGH_RISK,
}
T = TypeVar("T")


def _shared(explicit: Optional[T], dependency: T, name: str) -> T:
    if explicit is not None and explicit is not dependency:
        raise ValueError(f"The supplied components must share the same {name}.")
    return dependency


def _run_stage(name: str, action: Callable[[], T], failures: dict[str, str]) -> Optional[T]:
    try:
        return action()
    except Exception as error:
        failures[name] = f"{type(error).__name__}: {error}"
        return None


def _priority(core: CoreThermalIntelligence) -> tuple:
    """Order by recommendation, risk, hotspot, forecast, arrival, temperature, and rise rate."""
    risk = core.risk.risk_score if core.risk is not None else -math.inf
    future = core.future_hotspot
    peak = future.peak_forecast if future is not None else None
    temperature = peak.temperature if peak is not None and peak.temperature is not None else -math.inf
    arrival = future.time_to_hotspot if future is not None else None
    rise = core.reading.rise_rate
    return (_LEVEL_RANK[core.recommendation.level], risk, core.current_hotspot is not None, temperature,
            -arrival if arrival is not None else -math.inf, core.reading.temperature,
            rise if rise is not None else -math.inf)


class ThermalIntelligenceEngine:
    """Analyze one set of monitored readings and retain the latest unified report."""

    def __init__(
        self, monitor: Optional[TemperatureMonitor] = None, config: Optional[ThermalConfig] = None, *,
        hotspot_detector: Optional[HotspotDetector] = None, classifier: Optional[ThermalClassifier] = None,
        risk_scorer: Optional[ThermalRiskScorer] = None, predictor: Optional[TemperaturePredictor] = None,
        future_predictor: Optional[FutureHotspotPredictor] = None,
        event_detector: Optional[ThermalEventDetector] = None,
        recommendation_config: Optional[ThermalRecommendationConfig] = None,
    ) -> None:
        if event_detector is not None:
            future_predictor = _shared(future_predictor, event_detector.future_predictor, "future hotspot predictor")
            risk_scorer = _shared(risk_scorer, event_detector.risk_scorer, "risk scorer")
        if future_predictor is not None:
            predictor = _shared(predictor, future_predictor.predictor, "temperature predictor")
        if predictor is not None:
            classifier = _shared(classifier, predictor.classifier, "thermal classifier")
        if risk_scorer is not None:
            classifier = _shared(classifier, risk_scorer.classifier, "thermal classifier")
        if classifier is not None:
            hotspot_detector = _shared(hotspot_detector, classifier.hotspot_detector, "hotspot detector")
        if hotspot_detector is not None:
            monitor = _shared(monitor, hotspot_detector.monitor, "temperature monitor")
            config = _shared(config, hotspot_detector.config, "thermal configuration")

        self.config = config if config is not None else ThermalConfig()
        self.monitor = monitor if monitor is not None else TemperatureMonitor(
            self.config.history_capacity, self.config.min_valid_temp, self.config.max_valid_temp,
        )
        self.hotspot_detector = hotspot_detector or HotspotDetector(self.monitor, self.config)
        self.classifier = classifier or ThermalClassifier(self.hotspot_detector)
        self.risk_scorer = risk_scorer or ThermalRiskScorer(self.classifier)
        self.predictor = predictor or TemperaturePredictor(self.classifier)
        self.future_predictor = future_predictor or FutureHotspotPredictor(self.predictor)
        self.event_detector = event_detector or ThermalEventDetector(self.future_predictor, self.risk_scorer)
        self.recommendation_config = recommendation_config or ThermalRecommendationConfig()
        self.latest_snapshot: Optional[CpuThermalIntelligence] = None

    def process_temperature(
        self, core_id: CoreId, temperature: float, timestamp: Optional[Timestamp] = None,
    ) -> CpuThermalIntelligence:
        self.monitor.update_temperature(core_id, temperature, timestamp)
        return self.analyze_cpu()

    def process_temperatures(
        self, temperatures: Mapping[CoreId, float], timestamp: Optional[Timestamp] = None,
    ) -> CpuThermalIntelligence:
        """Ingest a full simulation tick before evaluating cross-core conditions."""
        self.monitor.update_temperatures(temperatures, timestamp)
        return self.analyze_cpu()

    def analyze_core(self, core_id: CoreId) -> Optional[CoreThermalIntelligence]:
        reading = self.monitor.get_latest_reading(core_id)
        if reading is None:
            return None
        return next((core for core in self.analyze_cpu().cores if core.core_id == reading.core_id), None)

    def analyze_all_cores(self) -> tuple[CoreThermalIntelligence, ...]:
        return self.analyze_cpu().cores

    def rank_cores(self) -> tuple[CoreThermalIntelligence, ...]:
        report = self.analyze_cpu()
        by_id = {core.core_id: core for core in report.cores}
        return tuple(by_id[core_id] for core_id in report.priority_order)

    def analyze_cpu(self) -> CpuThermalIntelligence:
        """Run stages in dependency order from one current thermal snapshot."""
        failures: dict[str, str] = {}
        snapshot = _run_stage("hotspot_detection", self.hotspot_detector.get_thermal_snapshot, failures)
        if snapshot is None:
            measured = self.monitor.get_all_core_temperatures()
            readings = tuple(CoreTemperatureReading(core, temperature, None, CoreTemperatureTrend.UNKNOWN)
                             for core, temperature in measured.items())
            inputs = ThermalSnapshot(readings, (), ())
        else:
            inputs = snapshot

        classification = _run_stage("classification", lambda: self.classifier.classify_cpu(inputs), failures)
        risk = None
        new_events = ()
        future = None
        if snapshot is not None and classification is not None:
            risk = _run_stage("risk_scoring", lambda: self.risk_scorer.analyze_cpu(snapshot, classification), failures)
        predictions = _run_stage("temperature_prediction", lambda: self.predictor.predict_all_temperatures(snapshot=inputs), failures)
        if snapshot is not None:
            future = _run_stage("future_hotspot_prediction", lambda: self.future_predictor.analyze(
                snapshot=snapshot, predictions=predictions or (),
            ), failures)
            if classification is not None:
                new_events = _run_stage("event_detection", lambda: self.event_detector.process_snapshot(
                    snapshot, classification, risk, future,
                ), failures) or ()
        active = _run_stage("active_events", self.event_detector.get_active_events, failures) or ()
        history = _run_stage("event_history", self.event_detector.get_events, failures) or ()
        summary = _run_stage("event_summary", self.event_detector.summarize, failures)

        classified = {core.core_id: core for core in classification.cores} if classification is not None else {}
        scored = {core.core_id: core for core in risk.cores} if risk is not None else {}
        predicted = {core.core_id: core for core in predictions or ()}
        projected = {core.core_id: core for core in future.cores} if future is not None else {}
        hotspots = {core.core_id: core for core in inputs.hotspots}
        hottest_ids = {core.core_id for core in inputs.hottest_cores}
        active_by_core = defaultdict(list)
        history_by_core = defaultdict(list)
        for event in active:
            active_by_core[event.core_id].append(event)
        for event in history:
            history_by_core[event.core_id].append(event)
        cores = []
        recent_limit = self.recommendation_config.recent_events_per_core
        for reading in inputs.cores:
            core_id = reading.core_id
            monitored = self.monitor.get_latest_reading(core_id)
            current_class = classified.get(core_id)
            core_risk = scored.get(core_id)
            prediction = predicted.get(core_id)
            forecast = projected.get(core_id)
            active_core_events = tuple(active_by_core[core_id])
            recent = tuple(history_by_core[core_id][-recent_limit:]) if recent_limit else ()
            recommendation = self._recommend(reading, current_class, core_id in hotspots,
                                             core_risk, prediction, forecast, active_core_events)
            cores.append(CoreThermalIntelligence(
                reading, monitored.previous_temperature if monitored is not None else None,
                monitored.temperature_difference if monitored is not None else None,
                monitored.current_timestamp if monitored is not None else None,
                tuple(monitored.history) if monitored is not None else (), current_class, hotspots.get(core_id),
                core_id in hottest_ids if snapshot is not None else None, core_risk, prediction, forecast,
                active_core_events, recent, recommendation,
            ))

        ranked = sorted(cores, key=_priority, reverse=True)
        if ranked:
            top = ranked[0]
            recommendation = top.recommendation
            explanation = f"Core {top.core_id} sets the CPU recommendation. " + ". ".join(recommendation.reasons) + "."
        else:
            recommendation = None
            explanation = "No core temperature readings are available."
        temperatures = [core.reading.temperature for core in cores]
        report = CpuThermalIntelligence(
            tuple(cores), tuple(core.core_id for core in ranked), mean(temperatures) if temperatures else None,
            max(temperatures, default=None), snapshot, classification, risk, future, new_events, active, summary,
            recommendation, explanation, MappingProxyType(failures),
        )
        self.latest_snapshot = report
        return report

    def _recommend(
        self, reading: CoreTemperatureReading, classification: Optional[CoreThermalClassification],
        is_hotspot: bool, risk: Optional[CoreThermalRisk], prediction: Optional[CoreTemperaturePrediction],
        future: Optional[CoreFutureHotspot], active: tuple[ThermalEvent, ...],
    ) -> ThermalRecommendation:
        level = RecommendationLevel
        signals: list[tuple[RecommendationLevel, str]] = []
        if classification is not None and classification.state in _STATE_RECOMMENDATIONS:
            signals.append((_STATE_RECOMMENDATIONS[classification.state], f"Measured state is {classification.state.value}"))
        if is_hotspot:
            signals.append((level.HIGH_RISK, "Core is a measured hotspot"))
        if risk is not None and risk.risk_level is not ThermalRiskLevel.LOW:
            signals.append((_RISK_RECOMMENDATIONS[risk.risk_level], f"Measured risk is {risk.risk_level.value} ({risk.risk_score:.1f}/100)"))
        if reading.trend is CoreTemperatureTrend.RAPIDLY_INCREASING:
            signals.append((level.WARNING, "Measured temperature is rising rapidly"))
        elif reading.trend is CoreTemperatureTrend.INCREASING:
            signals.append((level.MONITOR, "Measured temperature is increasing"))
        warning = self.config.warning_temperature
        if warning - self.recommendation_config.warning_margin <= reading.temperature < warning:
            signals.append((level.MONITOR, "Temperature is approaching the warning threshold"))
        if future is not None and future.status in (FutureHotspotStatus.APPROACHING_HOTSPOT, FutureHotspotStatus.FUTURE_HOTSPOT):
            signals.append((level.WARNING, f"Forecast indicates a potential hotspot ({future.confidence.value} confidence)"))
        if prediction is not None:
            serious = next((forecast for forecast in prediction.forecasts
                            if forecast.horizon <= self.recommendation_config.priority_horizon
                            and forecast.state in (ThermalClass.CRITICAL, ThermalClass.SEVERE)), None)
            if serious is not None:
                adequate = (_CONFIDENCE_RANK[prediction.confidence] >=
                            _CONFIDENCE_RANK[self.recommendation_config.minimum_priority_confidence])
                signals.append((level.HIGH_RISK if adequate else level.WARNING,
                                f"Forecast may reach {serious.state.value} within {serious.horizon:g}s ({prediction.confidence.value} confidence)"))
        for event in active:
            if event.severity in _EVENT_RECOMMENDATIONS:
                signals.append((_EVENT_RECOMMENDATIONS[event.severity], f"Active event {event.event_type.value}"))

        if not signals:
            if classification is None:
                signals.append((level.MONITOR, "Thermal classification is unavailable"))
            elif risk is None or prediction is None or prediction.estimated_rise_rate is None:
                signals.append((level.NORMAL, "Current measurements show no warning, with limited supporting data"))
            else:
                signals.append((level.NORMAL, "Current measurements and forecasts show no warning"))
        signals.sort(key=lambda signal: _LEVEL_RANK[signal[0]], reverse=True)
        recommendation = signals[0][0]
        return ThermalRecommendation(recommendation, _ACTIONS[recommendation], tuple(reason for _, reason in signals))
