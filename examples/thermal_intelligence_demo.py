"""Run with python -m examples.thermal_intelligence_demo."""

from examples.thermal_simulation_inputs import simulated_core_readings
from src.thermal import ThermalIntelligenceEngine


def main():
    engine = ThermalIntelligenceEngine()
    for time, readings in simulated_core_readings():
        report = engine.process_temperatures(readings, time)
        if time not in (1, 5, 60):
            continue
        print(f"\nThermal intelligence at {time:g}s")
        for core in report.cores:
            forecast = next(item for item in core.prediction.forecasts if item.horizon == 5)
            print(f"Core {core.core_id} | {core.reading.temperature:.1f} °C {core.classification.state.value} | "
                  f"{core.reading.trend.value} | Risk {core.risk.risk_score:.1f}/100 | "
                  f"5s forecast {forecast.temperature:.1f} °C | {core.recommendation.level.value}")
        future = report.future_hotspots.earliest_new_hotspot
        print(f"CPU {report.overall_state.value} | Hottest core {report.hottest_core_id} | "
              f"Current hotspots {report.current_hotspot_count} | Future hotspots {report.predicted_hotspot_count}")
        if future is not None:
            print(f"Earliest forecast hotspot on core {future.core_id} in approximately {future.time_to_hotspot:.1f}s "
                  f"({future.confidence.value} confidence)")
        print(f"Priority order {report.priority_order} | {report.explanation}")
        for event in report.new_events:
            print(event)
    accuracy = engine.predictor.get_accuracy()
    print(f"\nMatched forecasts {accuracy.sample_count} | MAE {accuracy.mae:.2f} °C | RMSE {accuracy.rmse:.2f} °C")


if __name__ == "__main__":
    main()
