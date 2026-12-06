"""Demonstrate Day 4 thermal classifications on simulated core readings."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.thermal import HotspotDetector, TemperatureMonitor, ThermalClassifier


def main() -> None:
    monitor = TemperatureMonitor()
    classifier = ThermalClassifier(HotspotDetector(monitor))

    samples = (
        (0.0, (55, 65, 85, 73)),
        (1.0, (55, 68, 83, 74)),
        (2.0, (55, 68, 94, 74)),
    )
    for timestamp, temperatures in samples:
        for core_id, temperature in enumerate(temperatures):
            monitor.update_temperature(core_id, temperature, timestamp)

        report = classifier.classify_cpu()
        print(f"\nThermal classification at {timestamp:.0f}s")
        for core in report.cores:
            rate = "unavailable" if core.rise_rate is None else f"{core.rise_rate:+.1f} °C/s"
            print(f"Core {core.core_id} | {core.temperature:.0f} °C | {core.state.value} | "
                  f"{core.trend.value} | {rate} | {core.warning or 'No warning'}")
        print(f"Overall CPU state: {report.state.value}")
        print("Core counts: " + ", ".join(f"{state.value}={count}" for state, count in report.state_counts.items()))
        print("Hottest cores: " + ", ".join(str(core.core_id) for core in report.hottest_cores))
        print("Cores requiring attention: " + ", ".join(str(core.core_id) for core in report.attention_cores))


if __name__ == "__main__":
    main()
