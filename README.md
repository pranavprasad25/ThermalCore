# ThermalCore (ThermoShift)

ThermoShift explores **thermal-aware CPU scheduling**. Its simulator runs on Windows, macOS and Linux. A separate live mode measures temperatures and schedules one test worker on supported Windows and Linux hardware.

[Download ThermalCore for Windows and read the setup guide](https://pranavprasad25.github.io/ThermalCore/)

## How it works

1. **Read the cores.** The simulator estimates power and temperature from CPU utilization. On Windows, the prototype reads temperatures, clock speeds, and package power from Core Temp and utilization from Windows.
2. **Choose where the work should run.** The scheduler looks for hot cores and checks whether a cooler core has enough capacity for the workload.
3. **Move and check again.** In simulation, the model updates power and temperature after the move. On hardware, the prototype can move a test thread or give Windows a temporary preference for a cooler core. The next decision uses a fresh reading.

## Run on your laptop

**Windows floating monitor.** Download the portable ZIP from the [ThermalCore website](https://pranavprasad25.github.io/ThermalCore/). Extract the ZIP and double-click `ThermalCore.exe` once. Click the thermometer-chip icon under the taskbar's **^** arrow to open the always-on-top panel. Closing the panel releases its memory. Right-click the icon and choose **Quit ThermalCore** to exit. Live readings require [Core Temp](https://www.alcpu.com/CoreTemp/) running with absolute temperatures enabled. Turn off its per-core tray icons in its notification area settings to keep the sensor numbers inside the panel.

**Without installing Python**, sign in to GitHub, open a successful [CI run on main](https://github.com/pranavprasad25/ThermalCore/actions/workflows/ci.yml?query=branch%3Amain) and download the artifact for your system. Builds cover Windows x64, Linux x64 (built on Ubuntu 22.04), and Intel and Apple silicon Macs (built on macOS 15). Unzip the download, extract the enclosed `.tar.gz`, and keep the extracted folder together. In that folder run `.\thermoshift.exe check` in PowerShell or `./thermoshift check` on macOS/Linux. Replace `check` with `simulate --scenario heating --show` to open the dashboard.

**From source**, use Python 3.10 or newer. The terminal simulator needs only the standard library. From the repository directory run:

| | Check this laptop | Run the simulation |
|---|---|---|
| Windows | `py -3 thermoshift.py check` | `py -3 thermoshift.py simulate --scenario heating --trace` |
| macOS or Linux | `python3 thermoshift.py check` | `python3 thermoshift.py simulate --scenario heating --trace` |

You can also use the path to any compatible interpreter. The check displays its path and version. By default, the simulator models one core per available logical CPU and numbers the simulated cores from zero. Use `--cores 4` to repeat the same experiment across laptops. A one-core run can heat up and has no migration destination. Temperatures, power and timing in this mode come from the model.

### Graphical dashboard from source

Use Python 3.11 or newer for graphics so the dashboard can use the security fixes in Pillow 13. On a laptop with Python 3.10, use the terminal simulator or download the portable dashboard.

| | Create and install | Open the dashboard |
|---|---|---|
| Windows | `py -3 -m venv .venv` then `.\.venv\Scripts\python -m pip install -r requirements.txt` | `.\.venv\Scripts\python thermoshift.py simulate --scenario heating --show` |
| macOS or Linux | `python3 -m venv .venv` then `.venv/bin/python -m pip install -r requirements.txt` | `.venv/bin/python thermoshift.py simulate --scenario heating --show` |

Click **Step** to follow the modeled workload. On a machine without a graphical display, use `--output dashboard.png` to save the figure or `--trace` for text.

### Live scheduling

Run `thermoshift.py check` with your selected Python to inspect the hardware before starting a workload. Then use `thermoshift.py live --cycles 12` with the same interpreter. The portable executable accepts the same commands. A live run can finish with every decision marked **HOLD** if there is no suitable cooler destination.

On Windows, the live worker moves only between distinct physical cores in its starting core's Windows efficiency class. The scheduler compares verified cores in that class for thermal headroom and available capacity. The worker stays in place if no destination qualifies. When Windows reports three or more classes, the highest class is excluded from automatic scheduling. Both classes remain available on two-class systems.

| Platform | Live worker requirements |
|---|---|
| Windows | 64-bit Python or the Windows build, one processor group and socket, at least two eligible physical cores, Windows performance counters, and Core Temp 1.21+ running with absolute per-core readings. The run verifies each candidate's sensor mapping before scheduling. |
| Linux | Thread affinity, readable `/proc/stat`, and two eligible physical cores with Intel `coretemp` package and core labels in sysfs. The worker uses the kernel's package and physical-core IDs to match temperatures to CPUs. |
| macOS and laptops without compatible sensors | Use the simulator, including the dashboard and trace. |

For live Windows measurements and matched comparisons against normal Windows scheduling, see the [hardware guide](docs/windows-hardware-milestone.md) and [benchmark results](docs/windows-scheduler-experiments.md).

### Measure cooling and migration

Use the same interpreter as above. A full live observation keeps collecting temperatures after a handoff. Choose a new output filename for each run.

```text
python thermoshift.py live --hot-c 70 --cycles 40 --full-window --csv live.csv
python thermoshift.py stats live.csv
python thermoshift.py stats trials.csv --samples samples.csv
```

The last command takes the two files from one Windows benchmark. It reports paired cooling and runtime changes, throughput, placements per minute, measured handoff latency, and sampled package energy when available. For a live trace, it reports how soon the source was first sampled below HOT and compares projected source and destination temperatures with a sample at the forecast horizon. A later move, a short trace, or a late sample can leave a forecast unscored. See the [laptop performance analysis](docs/laptop-performance.md) and the [all-core comparison](docs/windows-scheduler-experiments.md#all-core-versus-two-core-scheduling).

[MIT License](LICENSE)
