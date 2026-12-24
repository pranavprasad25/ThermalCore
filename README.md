# ThermalCore for Windows

**[Download ThermalCore for Windows x64](https://pranavprasad25.github.io/ThermalCore/)** · [Verify the download and review permissions](https://pranavprasad25.github.io/ThermalCore/security.html)

ThermalCore is an open-source Windows x64 tray app for watching CPU temperature, load and clock speed during sustained work. Click the tray logo to start a session. The panel lists physical cores and their Windows performance classes. You can close it during a build or render and reopen it to see the last confirmed handoff.

## Installation

Quit the tray app if you are upgrading. Extract the Windows ZIP and run **Setup.cmd**. On first installation, setup downloads and verifies the signed PawnIO driver and asks for Windows administrator approval. The MSI includes the AMD and Intel sensor modules. The app runs natively without Python or a separate monitoring utility. Use **Stop monitoring** to end a session and **Check for updates** to check for a newer pack.

## Intel 13th and 14th Gen

A Core i5, i7 or i9 label alone cannot tell the scheduler how many performance and efficiency cores are enabled. ThermalCore reads the Windows processor map and checks the hardware core type on supported Raptor Lake processors. When the processor exposes that information, the panel labels each physical core **P-core** or **E-core**. A P-core with Hyper-Threading still occupies one row.

Version 3.1.0 reuses stable sensor calibration between polls. Temperature, clock and load readings still update live. The panel shows the latest sample before a scheduler trace starts, then uses the new readings collected during the handoff check.

## What the readings mean

| Hardware | Temperature in the panel |
| --- | --- |
| Intel with readable digital core sensors | One reading per physical core |
| Intel with incomplete core readings and a readable package sensor | CPU package temperature and any available core readings |
| Supported AMD Ryzen Zen processors in families 17h–1Ah | One CPU control temperature (Tctl), which can include a model-specific offset |

Windows supplies load and clock estimates per physical core. Supported Raptor Lake models also report a hardware clock ratio. If temperature access fails, available Windows counters stay visible and thermal placement pauses. The topology reader supports one socket and one processor group of up to 64 logical CPUs.

## How a thread moves

Starting in Pack 7, ThermalCore tracks each busy core independently. It needs at least three readings before it considers moving a thread. The timer runs while the core stays busy and above 80 °C. The current reading determines which rule applies.

| Current reading | Time under heat and load | Source requirements |
| --- | --- | --- |
| Core above 85 °C | 2 seconds | At least 45% load |
| Core above 80 °C through 85 °C | 3 seconds | At least 70% load (45% with SMT) and either a 10 °C temperature difference or a clock at least 20% faster than the receiver |
| CPU-wide temperature above 85 °C | 7 seconds | At least 70% load on the source core |

The receiving core must be in the same performance class, at most 40% loaded and at least 25 percentage points less busy. With individual core sensors, it must also be below 80 °C and at least 6 °C cooler.

With a CPU-wide temperature, ThermalCore also requires the cores to share a last-level cache. The CPU-wide sensor cannot identify which core is cooler.

The scheduler skips a receiving core if any of its hardware threads exceeds 60% load. When two hardware threads share an eligible core, it prefers the less busy one. It also skips the foreground window thread, threads above normal priority and real-time processes.

A short Windows scheduler trace identifies a busy application thread. ThermalCore checks its allowed processors and takes a fresh sample before requesting a temporary ideal processor. Windows retains control of scheduling. The panel records a handoff once a second trace sees the thread on the destination. A cooldown and recovery check limit repeat moves. On CPUs reporting three or more performance classes, ThermalCore leaves the highest class alone.

## Who it helps

Developers compiling large projects, people rendering on laptops and hardware testers can see whether a sustained job keeps a few cores busy while others have capacity. The panel also shows when Windows placed a thread on the requested CPU. Changes in temperature and job time depend on the processor, its cooling and the workload.

## Security and licenses

Read the [security and privacy guide](SECURITY.md) or [report a vulnerability privately](https://github.com/pranavprasad25/ThermalCore/security/advisories/new). ThermalCore uses the [MIT license](LICENSE). The [sensor modules and separate driver](windows/THIRD-PARTY.txt) have their own terms.

## Source and builds

The [Windows source](windows/) includes the tray app, sensor service, WiX installer and handoff tests. The [packaging guide](windows/packs.md) covers building a pack and publishing a grouped release.

### Optional Python simulator

Terminal simulations work without extra packages. For the graphical dashboard on Windows x64, use a fresh Python 3.11+ virtual environment and run the following from the repository root.

```powershell
python -m pip install --no-cache-dir -r requirements.txt
python tools/check_pillow.py
python thermoshift.py simulate --cores 4 --steps 10 --output dashboard.png
```

Pillow 13.0.0 is affected by [CVE-2026-137940](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9). Until the stable 13.1 release reaches PyPI, the graphics requirements accept Pillow’s own 13.1 development wheels from Scientific Python. The check rejects builds from before the [upstream fix](https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08). The Windows tray app and website run independently of this simulator.
