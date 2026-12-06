"""Run with python -m examples.temperature_prediction_demo."""

from examples.thermal_simulation_inputs import simulated_core_readings
from src.thermal import HotspotDetector, TemperatureMonitor, TemperaturePredictor, ThermalClassifier


def main():
    monitor = TemperatureMonitor()
    predictor = TemperaturePredictor(ThermalClassifier(HotspotDetector(monitor)))
    for timestamp, readings in simulated_core_readings():
        for core, temperature in readings.items():
            monitor.update_temperature(core, temperature, timestamp)
        predictions = predictor.predict_all_temperatures()
        if timestamp == 4:
            for prediction in predictions:
                values = ", ".join(f"{item.horizon:g}s {item.temperature:.1f} °C {item.state.value}"
                                   for item in prediction.forecasts if item.temperature is not None)
                print(f"Core {prediction.core_id} | {prediction.current_temperature:.1f} °C | "
                      f"{prediction.confidence.value} confidence | {values}")
    accuracy = predictor.get_accuracy()
    print(f"Matched forecasts {accuracy.sample_count} | MAE {accuracy.mae:.2f} °C | RMSE {accuracy.rmse:.2f} °C")


if __name__ == "__main__":
    main()
