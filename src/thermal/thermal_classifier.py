"""Trend-aware thermal classifications for simulated cores and their CPU."""

from dataclasses import dataclass
from enum import Enum
import math
from typing import Dict, Optional, Tuple, Union

from .hotspot_detector import CoreTemperatureReading, CoreTemperatureTrend, HotspotDetector, ThermalSnapshot


class ThermalClass(Enum):
    NORMAL = "NORMAL"
    WARM = "WARM"
    HOT = "HOT"
    CRITICAL = "CRITICAL"
    SEVERE = "SEVERE"


@dataclass(frozen=True)
class CoreThermalClassification(CoreTemperatureReading):
    state: ThermalClass
    warning: Optional[str]


@dataclass(frozen=True)
class CpuThermalClassification:
    state: Optional[ThermalClass]
    state_counts: Dict[ThermalClass, int]
    cores: Tuple[CoreThermalClassification, ...]
    hottest_cores: Tuple[CoreThermalClassification, ...]
    attention_cores: Tuple[CoreThermalClassification, ...]

    @property
    def hottest_core(self) -> Optional[CoreThermalClassification]:
        """Return the first monitored core among ties, if any."""
        return self.hottest_cores[0] if self.hottest_cores else None


_TEMPERATURE_WARNINGS = {
    ThermalClass.HOT: "High core temperature",
    ThermalClass.CRITICAL: "Critical core temperature",
    ThermalClass.SEVERE: "Severe core temperature",
}


class ThermalClassifier:
    """Use the latest hotspot snapshot to classify all monitored cores on demand."""

    def __init__(self, hotspot_detector: HotspotDetector) -> None:
        self.hotspot_detector = hotspot_detector
        config = hotspot_detector.config
        thresholds = (
            config.warm_temperature,
            config.warning_temperature,
            config.sustained_high_temperature,
            config.critical_temperature,
        )
        if any(
            isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            for value in thresholds
        ):
            raise ValueError("CPU classification thresholds must be finite temperatures.")
        self._warm, self._hot, self._critical, self._severe = thresholds
        if not self._warm < self._hot < self._critical < self._severe:
            raise ValueError(
                "CPU classification requires warm_temperature < warning_temperature < "
                "sustained_high_temperature < critical_temperature."
            )

    def classify_core(self, core_id: Union[int, str]) -> Optional[CoreThermalClassification]:
        """Classify an individual core, or return None until it has a reading."""
        reading = self.hotspot_detector.get_core_reading(core_id)
        return self._classify_reading(reading) if reading is not None else None

    def get_core_state(self, core_id: Union[int, str]) -> Optional[ThermalClass]:
        """Return the current thermal state of one core."""
        result = self.classify_core(core_id)
        return result.state if result is not None else None

    def classify_all_cores(self) -> Tuple[CoreThermalClassification, ...]:
        """Return current classifications for every monitored core."""
        snapshot = self.hotspot_detector.get_thermal_snapshot()
        return tuple(self._classify_reading(reading) for reading in snapshot.cores)

    def classify_cpu(self, snapshot: Optional[ThermalSnapshot] = None) -> CpuThermalClassification:
        """Report the most serious core state, state counts, and attention warnings."""
        if snapshot is None:
            snapshot = self.hotspot_detector.get_thermal_snapshot()
        cores = {
            reading.core_id: self._classify_reading(reading)
            for reading in snapshot.cores
        }
        state_counts = dict.fromkeys(ThermalClass, 0)
        attention = []
        for classification in cores.values():
            state_counts[classification.state] += 1
            if classification.warning is not None:
                attention.append(classification)

        hottest = tuple(cores[reading.core_id] for reading in snapshot.hottest_cores)
        # The temperature bands are ordered, so the hottest core has the most serious state.
        most_serious = hottest[0] if hottest else max(cores.values(), key=lambda core: core.temperature, default=None)
        state = most_serious.state if most_serious is not None else None
        return CpuThermalClassification(state, state_counts, tuple(cores.values()), hottest, tuple(attention))

    def _classify_reading(self, reading: CoreTemperatureReading) -> CoreThermalClassification:
        state = self.classify_temperature(reading.temperature)
        warning = _TEMPERATURE_WARNINGS.get(state)
        if reading.trend is CoreTemperatureTrend.RAPIDLY_INCREASING:
            if state in (ThermalClass.CRITICAL, ThermalClass.SEVERE):
                warning = f"High thermal warning: {state.value.lower()} temperature rising rapidly"
            elif warning is not None:
                warning = f"{warning} and rising rapidly"
            else:
                warning = "Temperature rising rapidly"

        return CoreThermalClassification(reading.core_id, reading.temperature, reading.rise_rate,
                                         reading.trend, state, warning)

    def classify_temperature(self, temperature: float) -> ThermalClass:
        """Apply the same temperature bands to a measured or projected temperature."""
        if not math.isfinite(temperature):
            raise ValueError("Classification requires a finite temperature.")
        if temperature > self._severe:
            return ThermalClass.SEVERE
        if temperature >= self._critical:
            return ThermalClass.CRITICAL
        if temperature >= self._hot:
            return ThermalClass.HOT
        if temperature >= self._warm:
            return ThermalClass.WARM
        return ThermalClass.NORMAL
