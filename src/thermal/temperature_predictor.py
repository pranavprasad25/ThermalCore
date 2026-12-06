"""Short-term linear forecasts and timestamp-matched prediction evaluation."""

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import math
from statistics import mean
from typing import Iterable, Optional

from .hotspot_detector import CoreTemperatureReading, CoreTemperatureTrend, ThermalSnapshot
from .thermal_classifier import ThermalClass, ThermalClassifier

Timestamp = float | int | datetime
CoreId = int | str


class PredictionConfidence(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


def _horizons(values: Iterable[float]) -> tuple[float, ...]:
    values = tuple(values)
    if not values or any(isinstance(v, bool) or not isinstance(v, (int, float))
                         or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("Forecast horizons must be positive finite durations in seconds.")
    return tuple(sorted(set(map(float, values))))


@dataclass(frozen=True)
class TemperaturePredictionConfig:
    horizons: tuple[float, ...] = (5.0, 10.0, 30.0)
    history_window: int = 5
    minimum_interval: float = 0.001
    slope_consistency_tolerance: float = 0.5
    evaluation_history_size: int = 1000

    def __post_init__(self) -> None:
        object.__setattr__(self, "horizons", _horizons(self.horizons))
        if type(self.history_window) is not int or self.history_window < 2:
            raise ValueError("The forecast history window must contain at least two readings.")
        if not math.isfinite(self.minimum_interval) or self.minimum_interval <= 0:
            raise ValueError("The minimum sampling interval must be positive and finite.")
        if not math.isfinite(self.slope_consistency_tolerance) or self.slope_consistency_tolerance < 0:
            raise ValueError("The slope consistency tolerance must be non-negative and finite.")
        if type(self.evaluation_history_size) is not int or self.evaluation_history_size < 1:
            raise ValueError("Prediction evaluation history size must be a positive integer.")


@dataclass(frozen=True)
class TemperatureForecast:
    horizon: float
    target_timestamp: Optional[Timestamp]
    temperature: Optional[float]
    state: Optional[ThermalClass]


@dataclass(frozen=True)
class CoreTemperaturePrediction:
    core_id: CoreId
    current_temperature: float
    current_trend: CoreTemperatureTrend
    observed_at: Optional[Timestamp]
    estimated_rise_rate: Optional[float]
    confidence: PredictionConfidence
    sample_count: int
    forecasts: tuple[TemperatureForecast, ...]


@dataclass(frozen=True)
class PredictionEvaluation:
    core_id: CoreId
    observed_at: Timestamp
    target_timestamp: Timestamp
    horizon: float
    predicted_temperature: float
    actual_temperature: float

    @property
    def error(self) -> float:
        return self.predicted_temperature - self.actual_temperature


@dataclass(frozen=True)
class PredictionAccuracy:
    sample_count: int
    mae: Optional[float]
    rmse: Optional[float]


def _target_timestamp(observed: Optional[Timestamp], horizon: float) -> Optional[Timestamp]:
    if isinstance(observed, datetime):
        try:
            if observed.utcoffset() is not None:
                return observed.astimezone(timezone.utc) + timedelta(seconds=horizon)
            return observed + timedelta(seconds=horizon)
        except OverflowError:
            return None
    if observed is not None:
        target = observed + horizon
        if math.isfinite(target) and target > observed:
            return target
    return None


class TemperaturePredictor:
    """Use a recency-weighted average of recent slopes for linear forecasts.

    Confidence is LOW with fewer than two usable intervals, HIGH with three or
    more mutually consistent intervals, and MEDIUM otherwise. It is a data
    quality label. Accuracy uses only samples at the forecast's target time.
    """

    def __init__(self, classifier: ThermalClassifier, config: Optional[TemperaturePredictionConfig] = None) -> None:
        self.classifier = classifier
        self.config = config if config is not None else TemperaturePredictionConfig()
        self.monitor = classifier.hotspot_detector.monitor
        self._pending: dict[tuple[CoreId, Timestamp, Timestamp], TemperatureForecast] = {}
        self._evaluations: deque[PredictionEvaluation] = deque(maxlen=self.config.evaluation_history_size)

    def predict_temperature(self, core_id: CoreId, horizon: Optional[float] = None) -> Optional[CoreTemperaturePrediction]:
        horizons = self.config.horizons if horizon is None else _horizons((horizon,))
        self.evaluate_pending()
        reading = self.classifier.hotspot_detector.get_core_reading(core_id)
        return self._build_prediction(reading, horizons) if reading is not None else None

    def predict_all_temperatures(
        self, horizons: Optional[Iterable[float]] = None, snapshot: Optional[ThermalSnapshot] = None,
    ) -> tuple[CoreTemperaturePrediction, ...]:
        selected = self.config.horizons if horizons is None else _horizons(horizons)
        self.evaluate_pending()
        if snapshot is None:
            snapshot = self.classifier.hotspot_detector.get_thermal_snapshot()
        return tuple(self._build_prediction(core, selected) for core in snapshot.cores)

    def _build_prediction(self, reading: CoreTemperatureReading, horizons: tuple[float, ...]) -> CoreTemperaturePrediction:
        latest = self.monitor.get_latest_reading(reading.core_id)
        history = latest.history[-self.config.history_window:] if latest is not None else []
        observed = latest.current_timestamp if latest is not None else None
        slopes = []
        for (previous_time, previous), (current_time, current) in zip(history, history[1:]):
            age = self.monitor.elapsed_seconds(observed, current_time)
            if age is None or age < 0:
                continue
            interval = self.monitor.elapsed_seconds(current_time, previous_time)
            if interval is not None and interval >= self.config.minimum_interval:
                slope = (current - previous) / interval
                if math.isfinite(slope):
                    slopes.append(slope)
        rate = None
        confidence = PredictionConfidence.LOW
        if slopes:
            weight_total = sum(range(1, len(slopes) + 1))
            rate = math.fsum(slope * (index / weight_total) for index, slope in enumerate(slopes, 1))
            if len(slopes) >= 3 and max(slopes) - min(slopes) <= self.config.slope_consistency_tolerance:
                confidence = PredictionConfidence.HIGH
            elif len(slopes) >= 2:
                confidence = PredictionConfidence.MEDIUM

        forecasts = []
        for horizon in horizons:
            target = _target_timestamp(observed, horizon)
            temperature = None if rate is None else reading.temperature + rate * horizon
            if temperature is not None and not math.isfinite(temperature):
                temperature = None
            state = self.classifier.classify_temperature(temperature) if temperature is not None else None
            forecast = TemperatureForecast(horizon, target, temperature, state)
            forecasts.append(forecast)
            if observed is not None and target is not None and temperature is not None and target != observed:
                self._pending.setdefault((reading.core_id, observed, target), forecast)
        while len(self._pending) > self.config.evaluation_history_size:
            del self._pending[next(iter(self._pending))]
        return CoreTemperaturePrediction(reading.core_id, reading.temperature, reading.trend, observed, rate,
                                         confidence, len(history), tuple(forecasts))

    def evaluate_pending(self) -> tuple[PredictionEvaluation, ...]:
        """Compare outstanding forecasts only with readings at their target timestamps."""
        core_ids = {key[0] for key in self._pending}
        histories = {core: self.monitor.get_temperature_history(core) for core in core_ids}
        evaluated = []
        for key, forecast in tuple(self._pending.items()):
            core_id, observed, target = key
            history = histories.get(core_id, [])
            actual = None
            passed = False
            for timestamp, temperature in history:
                elapsed = self.monitor.elapsed_seconds(timestamp, target)
                if elapsed is None:
                    continue
                since_issue = self.monitor.elapsed_seconds(timestamp, observed)
                if abs(elapsed) <= 1e-9 and since_issue is not None and since_issue > 0:
                    actual = temperature
                    break
                passed = passed or elapsed > 0
            if actual is not None:
                result = PredictionEvaluation(core_id, observed, target, forecast.horizon, forecast.temperature, actual)
                self._evaluations.append(result)
                evaluated.append(result)
            if actual is not None or passed or not history:
                del self._pending[key]
        return tuple(evaluated)

    def get_evaluations(self, core_id: Optional[CoreId] = None) -> tuple[PredictionEvaluation, ...]:
        self.evaluate_pending()
        return tuple(item for item in self._evaluations if core_id is None or item.core_id == core_id)

    def get_accuracy(self, core_id: Optional[CoreId] = None) -> PredictionAccuracy:
        errors = [abs(item.error) for item in self.get_evaluations(core_id)]
        if not errors:
            return PredictionAccuracy(0, None, None)
        scale = max(errors)
        rmse = scale * math.sqrt(mean((error / scale) ** 2 for error in errors)) if scale else 0.0
        return PredictionAccuracy(len(errors), mean(errors), rmse)
