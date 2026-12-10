# ThermalCore (ThermoShift)

ThermoShift is a Python simulator and Windows hardware prototype for **thermal-aware CPU scheduling**. It explores whether moving work from a hot core to a cooler one can lower peak temperatures without slowing the workload down.

## How it works

1. **Read the cores.** The simulator estimates power and temperature from CPU utilization. On Windows, the prototype reads temperatures, clock speeds, and package power from Core Temp and utilization from Windows.
2. **Choose where the work should run.** The scheduler looks for hot cores and checks whether a cooler core has enough capacity for the workload.
3. **Move and check again.** In simulation, the model updates power and temperature after the move. On hardware, the prototype can move a test thread or give Windows a temporary preference for a cooler core. The next decision uses a fresh reading.

## Try it

From the repository root, install Matplotlib and open the dashboard.

```bash
python -m pip install matplotlib
python -m examples.scheduling_dashboard_demo --scenario heating --show
```

Click **Step** to watch a core heat up, see the workload move, and compare the next cycle with a run where migration is disabled. Replace `--show` with `--trace` for terminal output.

For live Windows measurements and matched comparisons against normal Windows scheduling, see the [hardware guide](docs/windows-hardware-milestone.md) and [benchmark results](docs/windows-scheduler-experiments.md).

[MIT License](LICENSE)
