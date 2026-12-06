"""Identify potential hotspots from the existing temperature forecasts."""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Iterable, Optional

from .hotspot_detector import CoreTemperatureReading, ThermalSnapshot
from .temperature_predictor import (
    CoreId, CoreTemperaturePrediction, PredictionConfidence, TemperatureForecast, TemperaturePredictor,
)
from .thermal_classifier import ThermalClass


class FutureHotspotStatus(Enum):
    SAFE = "SAFE"
    APPROACHING_HOTSPOT = "APPROACHING_HOTSPOT"
    FUTURE_HOTSPOT = "FUTURE_HOTSPOT"
    CURRENT_HOTSPOT = "CURRENT_HOTSPOT"
    PERSISTENT_HOTSPOT = "PERSISTENT_HOTSPOT"


@dataclass(frozen=True)
class FutureHotspotConfig:
    approaching_margin: float = 5.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.approaching_margin) or self.approaching_margin < 0:
            raise ValueError("The approaching hotspot margin must be finite and non-negative.")


@dataclass(frozen=True)
class CoreFutureHotspot:
    core_id: CoreId
    current_temperature: float
    threshold: float
    status: FutureHotspotStatus
    time_to_hotspot: Optional[float]
    confidence: PredictionConfidence
    sample_count: int
    peak_forecast: Optional[TemperatureForecast]
    first_hotspot_forecast: Optional[TemperatureForecast]

    @property
    def uncertain(self) -> bool:
        return self.peak_forecast is None or self.confidence is PredictionConfidence.LOW

    @property
    def predicted_severity(self) -> Optional[ThermalClass]:
        if self.peak_forecast is None or self.first_hotspot_forecast is None:
            return None
        return self.peak_forecast.state


@dataclass(frozen=True)
class FutureHotspotReport:
    cores: tuple[CoreFutureHotspot, ...]
    current_hotspot_count: int
    future_hotspot_count: int
    approaching_hotspot_count: int
    persistent_hotspot_count: int
    current_hottest_cores: tuple[CoreTemperatureReading, ...]
    predicted_hottest_cores: tuple[CoreFutureHotspot, ...]
    earliest_new_hotspot: Optional[CoreFutureHotspot]
    horizons: tuple[float, ...]
    overall_status: Optional[FutureHotspotStatus]

    @property
    def highest_predicted_temperature(self) -> Optional[float]:
        return self.predicted_hottest_cores[0].peak_forecast.temperature if self.predicted_hottest_cores else None


_STATUS_RANK = {status: rank for rank, status in enumerate(FutureHotspotStatus)}


class FutureHotspotPredictor:
    """Classify forecast threshold crossings independently of measured hotspots.

    A current hotspot is persistent if all usable horizons stay above or at the
    hotspot threshold. A cooler core is approaching if it has a positive fitted
    slope and its highest forecast is within the configured margin, with no
    crossing yet. A SAFE result with unavailable forecasts is marked uncertain.
    """

    def __init__(self, predictor: TemperaturePredictor, config: Optional[FutureHotspotConfig] = None) -> None:
        self.predictor = predictor
        self.hotspot_detector = predictor.classifier.hotspot_detector
        self.config = config if config is not None else FutureHotspotConfig()

    def estimate_time_to_hotspot(self, temperature: float, rise_rate: Optional[float]) -> Optional[float]:
        threshold = self.hotspot_detector.hotspot_threshold
        if not math.isfinite(temperature):
            return None
        if temperature >= threshold:
            return 0.0
        if rise_rate is None or not math.isfinite(rise_rate) or rise_rate <= 0:
            return None
        seconds = (threshold - temperature) / rise_rate
        return seconds if math.isfinite(seconds) else None

    def analyze(
        self, horizons: Optional[Iterable[float]] = None, *, snapshot: Optional[ThermalSnapshot] = None,
        predictions: Optional[tuple[CoreTemperaturePrediction, ...]] = None,
    ) -> FutureHotspotReport:
        if snapshot is None:
            snapshot = self.hotspot_detector.get_thermal_snapshot()
        if predictions is None:
            predictions = self.predictor.predict_all_temperatures(horizons, snapshot)
        by_core = {prediction.core_id: prediction for prediction in predictions}
        used_horizons = tuple(sorted({forecast.horizon for prediction in predictions for forecast in prediction.forecasts}))
        hot_cores = {core.core_id for core in snapshot.hotspots}
        cores = tuple(self._classify(core, core.core_id in hot_cores, by_core.get(core.core_id))
                      for core in snapshot.cores)
        overall = max((core.status for core in cores), key=_STATUS_RANK.get, default=None)
        max_temperature = max((core.peak_forecast.temperature for core in cores if core.peak_forecast), default=None)
        predicted_hottest = tuple(core for core in cores if core.peak_forecast
                                  and core.peak_forecast.temperature == max_temperature)
        future = tuple(core for core in cores if core.status is FutureHotspotStatus.FUTURE_HOTSPOT)
        earliest = min((core for core in future if core.time_to_hotspot is not None),
                       key=lambda core: core.time_to_hotspot, default=None)
        return FutureHotspotReport(
            cores, len(hot_cores), len(future),
            sum(core.status is FutureHotspotStatus.APPROACHING_HOTSPOT for core in cores),
            sum(core.status is FutureHotspotStatus.PERSISTENT_HOTSPOT for core in cores),
            snapshot.hottest_cores, predicted_hottest, earliest, used_horizons, overall,
        )

    def predict_core(self, core_id: CoreId, horizon: Optional[float] = None) -> Optional[CoreFutureHotspot]:
        reading = self.hotspot_detector.get_core_reading(core_id)
        if reading is None:
            return None
        report = self.analyze(None if horizon is None else (horizon,))
        return next((core for core in report.cores if core.core_id == reading.core_id), None)

    def predict_hottest_core(self, horizon: float) -> FutureHotspotReport:
        """Return measured and projected hottest cores (including ties) at one horizon."""
        return self.analyze((horizon,))

    def _classify(
        self, core: CoreTemperatureReading, is_hotspot: bool, prediction: Optional[CoreTemperaturePrediction],
    ) -> CoreFutureHotspot:
        threshold = self.hotspot_detector.hotspot_threshold
        forecasts = tuple(forecast for forecast in prediction.forecasts if forecast.temperature is not None) if prediction else ()
        peak = max(forecasts, key=lambda forecast: forecast.temperature, default=None)
        crossing = min((forecast for forecast in forecasts if forecast.temperature >= threshold),
                       key=lambda forecast: forecast.horizon, default=None)
        rate = prediction.estimated_rise_rate if prediction is not None else None
        time = self.estimate_time_to_hotspot(core.temperature, rate)
        if is_hotspot:
            if forecasts and all(forecast.temperature >= threshold for forecast in forecasts):
                status = FutureHotspotStatus.PERSISTENT_HOTSPOT
            else:
                status = FutureHotspotStatus.CURRENT_HOTSPOT
        elif crossing is not None:
            status = FutureHotspotStatus.FUTURE_HOTSPOT
        elif time is not None and peak is not None and threshold - peak.temperature <= self.config.approaching_margin:
            status = FutureHotspotStatus.APPROACHING_HOTSPOT
        else:
            status = FutureHotspotStatus.SAFE
        return CoreFutureHotspot(core.core_id, core.temperature, threshold, status, time,
                                 prediction.confidence if prediction else PredictionConfidence.LOW,
                                 prediction.sample_count if prediction else 0, peak, crossing)
