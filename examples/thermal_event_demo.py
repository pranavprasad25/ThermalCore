"""Run with python -m examples.thermal_event_demo."""

from examples.thermal_simulation_inputs import simulated_core_readings
from src.thermal import (FutureHotspotPredictor, HotspotDetector, TemperatureMonitor, TemperaturePredictor,
                         ThermalClassifier, ThermalEventConfig, ThermalEventDetector)


def main():
    monitor = TemperatureMonitor()
    future = FutureHotspotPredictor(TemperaturePredictor(ThermalClassifier(HotspotDetector(monitor))))
    detector = ThermalEventDetector(future, config=ThermalEventConfig(recovery_temperature=78))
    for time, readings in simulated_core_readings():
        for core, temperature in readings.items():
            monitor.update_temperature(core, temperature, time)
        for event in detector.detect_events():
            print(event)
    summary = detector.summarize()
    print(f"Thermal events {summary.total_events} | Active {summary.active_events} | Resolved {summary.resolved_events}")
    print("Severity counts " + ", ".join(f"{severity.value} {count}" for severity, count in summary.severity_counts.items()))


if __name__ == "__main__":
    main()
