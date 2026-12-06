"""Simulated temperatures for the Day 4 examples, emitted once per CPU tick."""

from src.power import PowerConfig, PowerEstimator
from src.simulation import ThermoShiftSimulation
from src.thermal import ThermalModel


def simulated_core_readings():
    power = PowerConfig(capacitance=1.5e-9, min_voltage=0.8, max_voltage=1.25,
                        min_frequency=1.0e9, max_frequency=3.5e9)
    simulation = ThermoShiftSimulation(
        power_estimator=PowerEstimator(power),
        thermal_model=ThermalModel(thermal_resistance=10.0, thermal_capacitance=2.0),
    )
    scenarios = (
        (55.0, ((0, 0.0),)),
        (83.0, ((0, 0.2), (6, 0.0))),
        (72.0, ((0, 1.0), (7, 0.0))),
        (63.0, ((0, 0.1), (10, 0.3))),
    )
    runs = [simulation.run(list(workload), duration=60, timestep=1, initial_temperature=temperature)
            for temperature, workload in scenarios]
    for steps in zip(*runs):
        yield steps[0].time, {core: step.temperature for core, step in enumerate(steps)}
