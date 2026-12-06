"""Deterministic, normalized risk scoring from current thermal analysis."""

from dataclasses import dataclass
from enum import Enum
import math
from statistics import mean
from typing import Dict, Optional, Tuple, Union

from .hotspot_detector import CoreTemperatureTrend, ThermalSnapshot
from .thermal_classifier import CpuThermalClassification, ThermalClass, ThermalClassifier


class ThermalRiskLevel(Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    VERY_HIGH = "VERY_HIGH"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class ThermalRiskConfig:
    temperature_weight: float = 0.40
    rise_rate_weight: float = 0.20
    classification_weight: float = 0.15
    trend_weight: float = 0.15
    hotspot_weight: float = 0.10
    level_thresholds: Tuple[float, float, float, float] = (20.0, 40.0, 60.0, 80.0)
    reference_rise_rate: Optional[float] = None

    @property
    def weights(self) -> Tuple[float, ...]:
        return (self.temperature_weight, self.rise_rate_weight, self.classification_weight,
                self.trend_weight, self.hotspot_weight)

    def __post_init__(self) -> None:
        if (any(not math.isfinite(weight) or weight < 0 for weight in self.weights)
                or not any(self.weights)):
            raise ValueError("Risk weights must be finite, non-negative, and include a positive weight.")
        cuts = tuple(self.level_thresholds)
        if len(cuts) != 4 or not 0 < cuts[0] < cuts[1] < cuts[2] < cuts[3] < 100:
            raise ValueError("Risk level thresholds must contain four increasing values between 0 and 100.")
        object.__setattr__(self, "level_thresholds", cuts)
        if self.reference_rise_rate is not None and (
            not math.isfinite(self.reference_rise_rate) or self.reference_rise_rate <= 0
        ):
            raise ValueError("The reference rise rate must be positive and finite.")


@dataclass(frozen=True)
class RiskFactor:
    name: str
    score: float
    contribution: float


@dataclass(frozen=True)
class CoreThermalRisk:
    core_id: Union[int, str]
    temperature: float
    rise_rate: Optional[float]
    state: ThermalClass
    trend: CoreTemperatureTrend
    is_hotspot: bool
    risk_score: float
    risk_level: ThermalRiskLevel
    factors: Tuple[RiskFactor, ...]


@dataclass(frozen=True)
class CpuThermalRisk:
    cores: Tuple[CoreThermalRisk, ...]
    average_risk_score: Optional[float]
    maximum_risk_score: Optional[float]
    highest_risk_core: Optional[CoreThermalRisk]
    risk_level: Optional[ThermalRiskLevel]
    level_counts: Dict[ThermalRiskLevel, int]


_FACTOR_NAMES = ("temperature", "rise_rate", "classification", "trend", "hotspot")
_STATE_SCORES = dict(zip(ThermalClass, (0.0, 25.0, 50.0, 75.0, 100.0)))
_TREND_SCORES = {
    CoreTemperatureTrend.INCREASING: 50.0,
    CoreTemperatureTrend.RAPIDLY_INCREASING: 100.0,
}


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, value))


class ThermalRiskScorer:
    """Weight five 0–100 factors and report the strongest core risk across the CPU.

    Temperature scales linearly from one band below WARM to the SEVERE boundary.
    The positive rise rate scales to the configured reference (rapid-rise by default).
    State adds a stepped severity signal, trend represents positive heating only,
    and hotspot membership adds a binary contribution. Cooling adds no penalty
    and does not subtract the temperature or state contributions.
    """

    def __init__(self, classifier: ThermalClassifier, config: Optional[ThermalRiskConfig] = None) -> None:
        self.classifier = classifier
        self.config = config if config is not None else ThermalRiskConfig()
        largest = max(self.config.weights)
        scaled = tuple(weight / largest for weight in self.config.weights)
        total = sum(scaled)
        self._weights = tuple(weight / total for weight in scaled)

    def _level(self, score: float) -> ThermalRiskLevel:
        index = sum(score > threshold for threshold in self.config.level_thresholds)
        return tuple(ThermalRiskLevel)[index]

    def analyze_cpu(
        self, snapshot: Optional[ThermalSnapshot] = None,
        classification: Optional[CpuThermalClassification] = None,
    ) -> CpuThermalRisk:
        detector = self.classifier.hotspot_detector
        if snapshot is None:
            snapshot = detector.get_thermal_snapshot()
        if classification is None:
            classification = self.classifier.classify_cpu(snapshot)
        hotspot_ids = {core.core_id for core in snapshot.hotspots}
        thermal_config = detector.config
        low = thermal_config.warm_temperature - (thermal_config.warning_temperature - thermal_config.warm_temperature)
        high = thermal_config.critical_temperature
        reference = self.config.reference_rise_rate or thermal_config.rapid_rise_threshold
        risks = []
        counts = dict.fromkeys(ThermalRiskLevel, 0)
        for core in classification.cores:
            is_hotspot = core.core_id in hotspot_ids
            scores = (
                _clamp_score((core.temperature - low) / (high - low) * 100),
                _clamp_score((core.rise_rate or 0.0) / reference * 100),
                _STATE_SCORES[core.state],
                _TREND_SCORES.get(core.trend, 0.0),
                100.0 if is_hotspot else 0.0,
            )
            factors = tuple(sorted(
                (RiskFactor(name, score, score * weight) for name, score, weight in zip(_FACTOR_NAMES, scores, self._weights)),
                key=lambda factor: factor.contribution, reverse=True,
            ))
            score = _clamp_score(math.fsum(factor.contribution for factor in factors))
            level = self._level(score)
            risks.append(CoreThermalRisk(core.core_id, core.temperature, core.rise_rate, core.state,
                                         core.trend, is_hotspot, score, level, factors))
            counts[level] += 1

        highest = max(risks, key=lambda core: core.risk_score, default=None)
        if highest is None:
            return CpuThermalRisk((), None, None, None, None, counts)
        average = mean(core.risk_score for core in risks)
        return CpuThermalRisk(tuple(risks), average, highest.risk_score, highest, highest.risk_level, counts)

    def calculate_all_core_risks(self) -> Tuple[CoreThermalRisk, ...]:
        return self.analyze_cpu().cores

    def calculate_thermal_risk(self, core_id: Union[int, str]) -> Optional[CoreThermalRisk]:
        reading = self.classifier.hotspot_detector.get_core_reading(core_id)
        if reading is None:
            return None
        return next((risk for risk in self.calculate_all_core_risks() if risk.core_id == reading.core_id), None)

    def get_risk_level(self, core_id: Union[int, str]) -> Optional[ThermalRiskLevel]:
        risk = self.calculate_thermal_risk(core_id)
        return risk.risk_level if risk is not None else None

    def get_highest_risk_core(self) -> Optional[CoreThermalRisk]:
        return self.analyze_cpu().highest_risk_core

    def get_cores_above_risk(self, threshold: float) -> Tuple[CoreThermalRisk, ...]:
        if not 0 <= threshold <= 100:
            raise ValueError("Risk threshold must be between 0 and 100.")
        return tuple(core for core in self.calculate_all_core_risks() if core.risk_score > threshold)
