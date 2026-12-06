"""Run with python -m examples.future_hotspot_demo."""

from examples.thermal_simulation_inputs import simulated_core_readings
from src.thermal import (FutureHotspotPredictor, HotspotDetector, TemperatureMonitor,
                         TemperaturePredictor, ThermalClassifier)


def main():
    monitor = TemperatureMonitor()
    classifier = ThermalClassifier(HotspotDetector(monitor))
    predictor = FutureHotspotPredictor(TemperaturePredictor(classifier))
    for time, readings in simulated_core_readings():
        for core, temperature in readings.items():
            monitor.update_temperature(core, temperature, time)
        if time == 1:
            break
    report = predictor.predict_hottest_core(5)
    for core in report.cores:
        peak = core.peak_forecast
        print(f"Core {core.core_id} | {core.current_temperature:.1f} °C now | "
              f"{peak.temperature:.1f} °C in {peak.horizon:g}s | {core.status.value} ({core.confidence.value})")
    print(f"Measured hottest core {report.current_hottest_cores[0].core_id} | "
          f"Forecast hottest core {report.predicted_hottest_cores[0].core_id} | "
          f"New hotspots forecast {report.future_hotspot_count}")
    if report.earliest_new_hotspot is not None:
        core = report.earliest_new_hotspot
        print(f"First new hotspot forecast for core {core.core_id} in approximately {core.time_to_hotspot:.1f}s")


if __name__ == "__main__":
    main()
