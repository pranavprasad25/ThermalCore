"""Thermal subpackage for ThermoShift / ThermalCore."""

from .config import ThermalConfig
from .exceptions import (
    ThermalAcquisitionError,
    InvalidReadingError,
    SensorReadError,
    UnsupportedUnitError,
    ThermalModelError,
    InvalidThermalParameterError,
    ThermalSimulationError,
)
from .reading import ThermalReading, normalize_to_celsius
from .sensor import ThermalSensor, SimulatedThermalSensor
from .acquisition import ThermalDataAcquisition
from .history import ThermalHistoryBuffer
from .processed_data import ProcessedThermalData, ThermalTrend
from .processor import ThermalDataProcessor
from .detection_result import (
    ThermalState,
    ThermalCondition,
    StateTransition,
    ThermalDetectionResult,
)
from .detector import ThermalDetector
from .anomaly_result import (
    AnomalyStatus,
    AnomalySeverity,
    AnomalyPersistence,
    AnomalyTransition,
    ThermalAnomalyResult,
)
from .anomaly_detector import ThermalAnomalyDetector
from .health_result import ThermalHealthStatus, ThermalHealthResult
from .health_monitor import ThermalHealthMonitor
from .thermal_result import ThermalStepResult, ThermalSimulationResult
from .thermal_model import ThermalModel
from .temperature_monitor import CoreThermalState, TemperatureMonitor
from .hotspot_detector import (
    CoreTemperatureReading,
    CoreTemperatureTrend,
    Hotspot,
    HotspotDetector,
    HotspotStatus,
    ThermalSnapshot,
)
from .thermal_classifier import (
    CoreThermalClassification,
    CpuThermalClassification,
    ThermalClass,
    ThermalClassifier,
)
from .thermal_risk_scorer import CoreThermalRisk, CpuThermalRisk, ThermalRiskConfig, ThermalRiskLevel, ThermalRiskScorer
from .temperature_predictor import (
    CoreTemperaturePrediction, PredictionAccuracy, PredictionConfidence, PredictionEvaluation,
    TemperatureForecast, TemperaturePredictionConfig, TemperaturePredictor,
)
from .future_hotspot_predictor import (
    CoreFutureHotspot, FutureHotspotConfig, FutureHotspotPredictor, FutureHotspotReport, FutureHotspotStatus,
)
from .thermal_event_detector import (
    ThermalEvent, ThermalEventConfig, ThermalEventDetector, ThermalEventSeverity,
    ThermalEventStatus, ThermalEventSummary, ThermalEventType,
)
from .thermal_intelligence_engine import (
    CoreThermalIntelligence, CpuThermalIntelligence, RecommendationLevel,
    ThermalIntelligenceEngine, ThermalRecommendation, ThermalRecommendationConfig,
)
from .simulation import (
    ThermalScenarioPhase,
    ThermalScenario,
    ThermalScenarioResultStep,
    ThermalScenarioReport,
    ThermalScenarioSimulator,
    ThermalScenarioRunner,
)
from .scenarios import get_all_standard_scenarios

__all__ = [
    "ThermalConfig",
    "ThermalAcquisitionError",
    "InvalidReadingError",
    "SensorReadError",
    "UnsupportedUnitError",
    "ThermalModelError",
    "InvalidThermalParameterError",
    "ThermalSimulationError",
    "ThermalReading",
    "normalize_to_celsius",
    "ThermalSensor",
    "SimulatedThermalSensor",
    "ThermalDataAcquisition",
    "ThermalHistoryBuffer",
    "ProcessedThermalData",
    "ThermalTrend",
    "ThermalDataProcessor",
    "ThermalState",
    "ThermalCondition",
    "StateTransition",
    "ThermalDetectionResult",
    "ThermalDetector",
    "AnomalyStatus",
    "AnomalySeverity",
    "AnomalyPersistence",
    "AnomalyTransition",
    "ThermalAnomalyResult",
    "ThermalAnomalyDetector",
    "ThermalHealthStatus",
    "ThermalHealthResult",
    "ThermalHealthMonitor",
    "ThermalStepResult",
    "ThermalSimulationResult",
    "ThermalModel",
    "CoreThermalState",
    "TemperatureMonitor",
    "CoreTemperatureReading",
    "CoreTemperatureTrend",
    "Hotspot",
    "HotspotDetector",
    "HotspotStatus",
    "ThermalSnapshot",
    "CoreThermalClassification",
    "CpuThermalClassification",
    "ThermalClass",
    "ThermalClassifier",
    "CoreThermalRisk",
    "CpuThermalRisk",
    "ThermalRiskConfig",
    "ThermalRiskLevel",
    "ThermalRiskScorer",
    "CoreTemperaturePrediction",
    "PredictionAccuracy",
    "PredictionConfidence",
    "PredictionEvaluation",
    "TemperatureForecast",
    "TemperaturePredictionConfig",
    "TemperaturePredictor",
    "CoreFutureHotspot",
    "FutureHotspotConfig",
    "FutureHotspotPredictor",
    "FutureHotspotReport",
    "FutureHotspotStatus",
    "ThermalEvent",
    "ThermalEventConfig",
    "ThermalEventDetector",
    "ThermalEventSeverity",
    "ThermalEventStatus",
    "ThermalEventSummary",
    "ThermalEventType",
    "CoreThermalIntelligence",
    "CpuThermalIntelligence",
    "RecommendationLevel",
    "ThermalIntelligenceEngine",
    "ThermalRecommendation",
    "ThermalRecommendationConfig",
    "ThermalScenarioPhase",
    "ThermalScenario",
    "ThermalScenarioResultStep",
    "ThermalScenarioReport",
    "ThermalScenarioSimulator",
    "ThermalScenarioRunner",
    "get_all_standard_scenarios",
]
