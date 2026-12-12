# ThermalCore for Windows

**[Download ThermalCore and open the setup guide](https://pranavprasad25.github.io/ThermalCore/)**

ThermalCore is an open-source Windows x64 tray app for watching CPU temperature, load and clock speed during sustained work. Click the tray logo to start a session. The panel lists physical cores and their Windows performance classes. You can close it during a build or render and reopen it to see the last confirmed handoff.

## Installation

Extract the Windows ZIP and run **Setup.cmd**. On first installation, setup downloads and verifies the signed PawnIO driver and asks for Windows administrator approval. The MSI includes the AMD and Intel sensor modules. The app runs natively without Python or a separate monitoring utility. Use **Stop monitoring** to end a session and **Check for updates** to check for a newer pack.

## What the readings mean

| Hardware | Temperature in the panel |
| --- | --- |
| Intel with readable digital core sensors | One reading per physical core |
| Intel with incomplete core readings and a readable package sensor | CPU package temperature and any available core readings |
| Supported AMD Ryzen Zen processors in families 17h–1Ah | One CPU control temperature (Tctl), which can include a model-specific offset |

Windows supplies load and clock estimates per physical core. Supported Raptor Lake models also report a hardware clock ratio. If temperature access fails, available Windows counters stay visible and thermal placement pauses. The topology reader supports one socket and one processor group of up to 64 logical CPUs.

## How a thread moves

ThermalCore watches for seven seconds of uninterrupted heat and load. With individual core sensors, a core above 85 °C needs at least 45% load. Above 80 °C an early trigger requires 70% load (45% with SMT) and a clock at least 20% faster than the receiver. The receiver must be below 80 °C, at least 6 °C cooler, at most 40% loaded and at least 25 percentage points less busy.

With a CPU-wide temperature, ThermalCore waits for a reading above 85 °C and at least 70% load on a physical core. It looks for a receiver in the same last-level cache and performance class using the same receiver load limits. The CPU-wide sensor cannot identify which core is cooler.

A short Windows scheduler trace identifies a busy application thread. ThermalCore checks its allowed processors and takes a fresh sample before requesting a temporary ideal processor. Windows retains control of scheduling. The panel records a handoff once a second trace sees the thread on the destination. A cooldown and recovery check limit repeat moves. On CPUs reporting three or more performance classes, ThermalCore leaves the highest class alone.

## Who it helps

Developers compiling large projects, people rendering on laptops and hardware testers can see whether a sustained job keeps a few cores busy while others have capacity. The panel also shows when Windows placed a thread on the requested CPU. Changes in temperature and job time depend on the processor, its cooling and the workload.

## Source and builds

The [Windows source](windows/) includes the tray app, sensor service, WiX installer and handoff tests. The [packaging guide](windows/packs.md) covers building a pack and publishing a grouped release. ThermalCore uses the [MIT license](LICENSE). The setup ZIP includes the separately licensed PawnIO sensor modules, their license and their source.
