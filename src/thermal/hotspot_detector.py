"""Current per-core temperatures, trends, and hotspots from the temperature monitor."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple, Union

from .config import ThermalConfig
from .detection_result import ThermalState
from .detector import ThermalDetector
from .processed_data import ThermalTrend
from .processor import ThermalDataProcessor
from .temperature_monitor import TemperatureMonitor


class CoreTemperatureTrend(Enum):
    INCREASING = "INCREASING"
    STABLE = "STABLE"
    DECREASING = "DECREASING"
    RAPIDLY_INCREASING = "RAPIDLY_INCREASING"
    UNKNOWN = "UNKNOWN"


class HotspotStatus(Enum):
    HOT = "HOT"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class CoreTemperatureReading:
    """Latest measured temperature and its signed rate of change in °C/s."""

    core_id: Union[int, str]
    temperature: float
    rise_rate: Optional[float]
    trend: CoreTemperatureTrend


@dataclass(frozen=True)
class Hotspot(CoreTemperatureReading):
    status: HotspotStatus


@dataclass(frozen=True)
class ThermalSnapshot:
    cores: Tuple[CoreTemperatureReading, ...]
    hottest_cores: Tuple[CoreTemperatureReading, ...]
    hotspots: Tuple[Hotspot, ...]

    @property
    def hottest_core(self) -> Optional[CoreTemperatureReading]:
        """Return the first monitored core among ties, if any."""
        return self.hottest_cores[0] if self.hottest_cores else None

    @property
    def hotspot_count(self) -> int:
        return len(self.hotspots)


_CORE_TRENDS = {
    ThermalTrend.HEATING: CoreTemperatureTrend.INCREASING,
    ThermalTrend.STABLE: CoreTemperatureTrend.STABLE,
    ThermalTrend.COOLING: CoreTemperatureTrend.DECREASING,
    ThermalTrend.UNKNOWN: CoreTemperatureTrend.UNKNOWN,
}


class HotspotDetector:
    """Read Task 1 measurements and reuse the existing trend and detection rules."""

    def __init__(self, monitor: TemperatureMonitor, config: Optional[ThermalConfig] = None) -> None:
        self.monitor = monitor
        self.config = config if config is not None else ThermalConfig()
        self._processor = ThermalDataProcessor(self.config)
        self._detector = ThermalDetector(self.config)

    @property
    def hotspot_threshold(self) -> float:
        """Lowest temperature qualifying as a current hotspot."""
        return min(self.config.sustained_high_temperature, self.config.critical_temperature)

    def get_core_reading(self, core_id: Union[int, str]) -> Optional[CoreTemperatureReading]:
        """Return the latest reading and trend, or None when no reading is available."""
        reading = self.monitor.get_latest_reading(core_id)
        if reading is None:
            return None

        rate, trend = self._processor.analyze_change(reading.temperature_difference, reading.time_difference)
        core_trend = _CORE_TRENDS[trend]
        if rate is not None and (self._detector.evaluate_rapid_rise(rate) or self._detector.evaluate_spike(rate)):
            core_trend = CoreTemperatureTrend.RAPIDLY_INCREASING
        return CoreTemperatureReading(reading.core_id, reading.current_temperature, rate, core_trend)

    def get_thermal_snapshot(self) -> ThermalSnapshot:
        """Collect the current readings, all ties for hottest, and all hotspots."""
        cores = []
        hotspots = []
        for core_id in self.monitor.get_monitored_cores():
            core = self.get_core_reading(core_id)
            if core is None:
                continue
            cores.append(core)

            if self._detector.classify_temperature(core.temperature) is ThermalState.CRITICAL:
                status = HotspotStatus.CRITICAL
            elif core.temperature >= self.hotspot_threshold:
                status = HotspotStatus.HOT
            else:
                continue
            hotspots.append(Hotspot(core.core_id, core.temperature, core.rise_rate, core.trend, status))

        peak = max((core.temperature for core in cores), default=None)
        hottest = tuple(core for core in cores if core.temperature == peak)
        return ThermalSnapshot(tuple(cores), hottest, tuple(hotspots))

    def get_hottest_core(self) -> Optional[CoreTemperatureReading]:
        return self.get_thermal_snapshot().hottest_core

    def get_hottest_cores(self) -> Tuple[CoreTemperatureReading, ...]:
        return self.get_thermal_snapshot().hottest_cores

    def detect_hotspots(self) -> Tuple[Hotspot, ...]:
        return self.get_thermal_snapshot().hotspots
