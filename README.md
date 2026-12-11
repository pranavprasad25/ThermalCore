# ThermalCore (ThermoShift)

ThermalCore is a Windows x64 background scheduler that watches per-core temperatures and asks Windows to move busy app threads to cooler cores. It starts in the tray at sign-in and keeps monitoring while your PC is awake, including when the floating panel is closed.

## Install ThermalCore for Windows

1. Download the **Windows setup ZIP**, right-click it, and choose **Extract All**. If an older portable ThermalCore is running, quit it from the tray first. [Download and setup guide](https://pranavprasad25.github.io/ThermalCore/)
2. Start **64-bit Core Temp 1.21 or later**. Enable absolute per-core temperatures and configure Core Temp to start with Windows so readings are available after sign-in. [Get Core Temp](https://www.alcpu.com/CoreTemp/)
3. Double-click `Setup.cmd` in the extracted folder and approve Windows Installer. Setup installs the scheduler and its trace service, then starts the tray app.
4. Open the taskbar’s **^** menu and click the thermometer-chip icon. The floating monitor opens in the **top-right corner** with live readings and the last confirmed handoff. Close the panel to keep monitoring in the background, or choose **Quit ThermalCore** from the tray menu to stop for this session.

## How automatic scheduling works

The tray samples live temperatures every **2 seconds**, switching to **1 second** while timing a hot core. A core must stay **above 85 °C for 7 seconds** before ThermalCore alerts and looks for a busy app thread there. A reading at or below 85 °C, an invalid sample, or a gap longer than 3.5 seconds restarts the timer. Each source has its own timer.

ThermalCore checks the source again after identifying the thread. The destination must be a different available physical core in the **same Windows efficiency class**, at least **8 °C cooler**, **below 85 °C**, and **at most 45% loaded**. Attempts are spaced at least 30 seconds apart. Sustained heat is a scheduling signal. Temperature alone cannot predict every laptop hang.

ThermalCore respects the app’s CPU affinity and explicit CPU sets. Windows makes the placement decision. The panel records a handoff only after Windows observes the thread running on the destination CPU. If no core qualifies, ThermalCore keeps watching.

Live scheduling requires one socket, one processor group, matching per-core sensors, and two eligible physical cores in the same class. On systems with three or more classes, ThermalCore leaves the highest tier alone.

The tray keeps a fixed amount of thermal history and only refreshes the panel while visible. The trace service starts on demand when a qualified source has a destination, then exits after 60 idle seconds. To measure background use with the panel closed, run `./windows/measure-background.ps1 -TrayProcessId (Get-Process ThermalCore).Id` in PowerShell. It reports working set, private committed memory and CPU for the tray and Core Temp separately.

## Run the ThermoShift simulator or development tests

The repository also includes a cross-platform simulator and a live test worker for supported Windows and Linux systems. These tools can be run separately from the installed Windows tray app.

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

On Windows, `live --thermal-placement` enables an experimental policy that moves the test worker between its existing bursts. It considers the temperature of the whole chip and uses verified destinations in the worker's current performance class. See the [three-policy benchmark](docs/windows-scheduler-experiments.md#adaptive-thermal-placement).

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
