"""Run with python -m examples.thermal_risk_demo."""

from src.thermal import HotspotDetector, TemperatureMonitor, ThermalClassifier, ThermalRiskScorer


def main():
    monitor = TemperatureMonitor()
    scorer = ThermalRiskScorer(ThermalClassifier(HotspotDetector(monitor)))
    for core, (previous, current) in enumerate(((55, 55), (71, 72), (85, 88), (65, 64))):
        monitor.update_temperature(core, previous, 0)
        monitor.update_temperature(core, current, 1)
    report = scorer.analyze_cpu()
    for risk in report.cores:
        print(f"Core {risk.core_id} | {risk.temperature:.1f} °C | {risk.state.value} | "
              f"{risk.trend.value} | {risk.risk_score:.1f}/100 {risk.risk_level.value} | "
              f"Largest factor: {risk.factors[0].name}")
    print(f"CPU {report.risk_level.value} | Average {report.average_risk_score:.1f} | "
          f"Maximum {report.maximum_risk_score:.1f} on core {report.highest_risk_core.core_id}")


if __name__ == "__main__":
    main()
