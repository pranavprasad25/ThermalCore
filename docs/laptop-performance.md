# ThermoShift laptop performance, 11 December 2026

ThermoShift detected heat, moved the test thread and confirmed its new placement. The current guarded policy missed the combined goal of a lower whole-chip peak and equal or shorter runtime on this laptop. Only one of six pairs achieved both, and that pair recorded zero moves.

## Expected and observed cooling

The repeatable heating scenario models 16 logical CPUs with three 8-second steps. At 8 simulated seconds both runs reached 91.46 °C. At 16 seconds the scheduled run's hottest core was 67.62 °C and the control's was 93.71 °C. At 24 seconds the corresponding values were 65.94 and 93.87 °C. The **27.93 °C final difference** came from a deliberately fast-heating synthetic thermal configuration. The highest recorded end-of-step value over the entire scheduled run was **91.46 °C**, compared with **93.87 °C** for the control. The run modeled one migration and a 55.08 J energy saving. These simulation seconds and values describe this workload and thermal model.

On the physical i7-13620H, all eight automatic moves were followed by a source reading below the 70 °C trigger before the next move or trial end. The median time to that first reading was **1.02 s** (0.95–2.08 s). At the first sample where either core's temperature changed, the median changes were **−20 °C on the source**, **+20 °C on the destination**, and **−0.5 °C for the hotter of the two**. Temperature polling limits the timing resolution. Work continuing on the destination can transfer a hotspot.

## Matched Windows benchmark

The benchmark ran on AC with the Windows Balanced power plan. Each arm hashed 16 GiB across 16 bursts, with identical checksums. The two arms alternated order. Both the hottest system reading and each candidate channel had to start within 3 °C of its mate. The first calibration direction was inconclusive and the reverse direction confirmed logical CPUs 0 and 2 as channels 0 and 1. All six accepted pairs used the same threshold and policy. Windows placed its thread freely while the guarded arm began pinned. This comparison includes starting placement, planner cost, background activity and subsequent moves. [Trial summaries](../examples/traces/windows-i7-13620h-guarded-70/trials.csv) · [Timed checkpoints](../examples/traces/windows-i7-13620h-guarded-70/samples.csv)

| Pair | Windows peak °C | ThermoShift peak °C | Paired runtime change | Confirmed moves |
|---:|---:|---:|---:|---:|
| 1 | 77.5 | 85.5 | +0.49% | 2 |
| 2 | 78.5 | 80.5 | +0.59% | 2 |
| 3 | 74.5 | 73.5 | +33.39% | 1 |
| 4 | 79.5 | 71.5 | −5.54% | 0 |
| 5 | 80.5 | 88.5 | +1.48% | 2 |
| 6 | 79.5 | 88.5 | −14.87% | 1 |

| Measure | Windows | ThermoShift |
|---|---:|---:|
| Mean of each trial's highest sampled temperature across all ten physical cores | 78.33 °C | 81.33 °C |
| Mean elapsed time per 16 GiB | 14.171 s | 14.375 s |
| Total work divided by total elapsed time | 1.129 GiB/s | 1.113 GiB/s |
| Estimated CPU package energy per trial between first and last checkpoints | 211.04 J | 204.19 J |
| Elapsed time covered by energy estimate | 98.0% | 98.9% |

ThermoShift averaged **3.00 °C hotter**. The median paired difference was +5.00 °C and the range was −8 to +9 °C. An illustrative paired-t 95% interval for the mean difference is **−4.02 to +10.02 °C** (six pairs, five degrees of freedom). It assumes independent, approximately normal paired differences. Repeated runs on one laptop and the small sample limit that interpretation. Median paired runtime increased **0.54%**. The energy estimate integrates successive sampled package-watt readings by the trapezoidal rule and excludes unsampled tails. It measures CPU package energy only.

## How quickly work moves

There were **8 confirmed moves over 86.25 seconds** of scheduled-arm runtime, or **5.57 moves/min**, including the zero-move trial. Eight of 87 valid planner decisions moved the worker (9.2%). The median affinity-request-to-confirmation time was **137.6 µs** (38.9–150.2 µs). From the start of the scheduling decision through confirmation it was **763.4 µs** (543.2–1,261.4 µs). Both start after telemetry is available. The benchmark checks at hashing checkpoints, at least 250 ms apart, and needs a changed temperature/load frame. Time from physical threshold crossing to detection is unresolved.

The simulator charges **50 ms** for a default-scale move, comprising 15 ms for scheduling, 10 ms for context switching and 25 ms for cache warm-up. The affinity timer ends on placement confirmation. The hardware experiments do not independently measure cache recovery. The 50 ms value is a modeling assumption, not a measured end-to-end hardware latency.

## Forecast check on live hardware

A separate 40-interval live run at 70 °C produced 37 valid decisions and five confirmed moves. Three invalid utilization intervals were skipped. Each source was subsequently sampled below HOT, with a median first observation at 1.094 s. The first move projected **65.21 °C source and 62.50 °C destination** at +10 s. At the first eligible reading, +10.938 s, the sensors read **57.50 °C and 64.50 °C**. Observed minus projected was **−7.71 °C and +2.00 °C**. Only one of the five moves had uninterrupted placement and an eligible horizon observation. Two other source projections exceeded 125 °C and could not be scored before the next move. This is insufficient to establish forecast accuracy. The predicted temperature benefit versus leaving a worker in place also needs a comparable control. [Live decisions and projections](../examples/traces/windows-i7-13620h-guarded-70/live.csv)

The report accepts the first reading at or up to 1.5 seconds after the forecast horizon and displays its actual age. It excludes readings after another move. Windows' timestamps reflect when the worker read a changed frame. The sensor provider does not timestamp individual temperatures.

## Supported modes and thresholds

| Setting or platform | Available behavior |
|---|---|
| Terminal simulator | Windows, Linux and macOS, Python 3.10+, no third-party packages. Automatic available logical CPU count or a positive `--cores` override. A single modeled core has no migration destination. |
| Dashboard | From source with Python 3.11+ and graphics dependencies, or portable Windows x64, Linux x64, Apple silicon Mac and Intel Mac builds. Headless PNG export is available. |
| Live hardware | On Windows, 64-bit Python or the x64 build, a single processor group and socket, an active ThermalCore monitoring session, valid counters and two eligible same-class physical cores. On Linux, readable Intel coretemp per-core labels and package/core topology, CPU counters and thread affinity. macOS supports simulation. |
| Live settings | `--cycles` 1–60 (default 12), `--hot-c` above 0 and at most 70 °C (default 70), optional `--csv` and `--full-window`. Only the owned test worker moves. |
| Guarded policy defaults | 10 s projection, 90% maximum projected destination utilization, projected destination below HOT minus 3 °C, at least 8 °C source-to-projected-destination gap, 5 s cooldown per workload. These gates can legitimately produce zero moves. |

Cross-platform tests establish software coverage. There is no representative laptop sample from which to estimate a percentage of all laptops with compatible sensors or a cooling benefit. Earlier experiments used other policies, power sources and thresholds. For example, six battery-powered hint-policy pairs averaged 1.33 °C cooler, but only eight of 22 issued hints were observed on the preferred core. That is a separate experiment. [Earlier experiments](windows-scheduler-experiments.md)

## Reproduce

```text
python thermoshift.py simulate --scenario heating --cores 16 --steps 3 --trace
python thermoshift.py stats examples/traces/windows-i7-13620h-guarded-70/trials.csv --samples examples/traces/windows-i7-13620h-guarded-70/samples.csv
python -m examples.windows_scheduler_benchmark --guarded-handoff --hot-c 70 --pairs 6 --output new-benchmark
```
