"""Run with python -m examples.multicore_migration_demo."""

from src.scheduler import MigrationStatus, SchedulableWorkload
from src.simulation.multicore import MulticoreThermoShiftSimulation


def migration_scenario() -> MulticoreThermoShiftSimulation:
    return MulticoreThermoShiftSimulation({0: 94, 1: 44, 2: 50, 3: 55}, {
        0: (SchedulableWorkload("encoder", .42), SchedulableWorkload("service", .4, migratable=False)),
        1: (SchedulableWorkload("indexer", .18),),
        2: (SchedulableWorkload("telemetry", .24),),
        3: (SchedulableWorkload("render", .28),),
    })


def main() -> None:
    simulator = migration_scenario()
    for cycle in simulator.run(12):
        for record in cycle.migrations:
            item = record.planned.assessment
            print(f"Cycle {cycle.snapshot.cycle} | {item.workload.workload_id} | "
                  f"{item.source_core} -> {item.destination_core} | {record.status.value}")
            if record.status is MigrationStatus.COMPLETED:
                print(f"Assignments {dict(record.distribution_after)} | Estimated overhead {record.overhead_seconds:.3f}s")
                print(f"Measured after the tick {dict(record.temperatures_after)}")
    print(f"Final power {sum(simulator.cycles[-1].estimated_power_after.values()):.2f} W")


if __name__ == "__main__":
    main()
