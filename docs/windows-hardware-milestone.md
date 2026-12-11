# Verify a two-core workload move on Windows

The first experiment reads physical CPU temperature sensors and moves one hashing thread at a fixed point. The live scheduler experiment below lets the Day 5 planner decide when to move the thread.

## Run it on the i7-13620H laptop

With Core Temp open, run `python -B -m examples.windows_cpu_topology` for a one-second snapshot of every logical CPU. Read across each row for its physical core, efficiency class, proposed sensor channel, physical-core temperature and load, logical CPU utilization, and available percentage points under Day 5's utilization limit. Logical CPUs with the same physical core share one sensor. Their utilization and headroom are tracked separately.

Use `python -B -m examples.windows_cpu_topology --verify` to corroborate sensor assignments on this machine. It briefly runs a worker on pairs of distinct same-class cores and checks the change in each channel's load, reversing the pair once if background activity makes the result inconclusive. The report labels corroborated Core Temp mappings `confirmed` and other mappings `candidate`. These labels describe the provider's channels; several cores can report the same temperature. Exit code 2 means at least one mapping is still a candidate. A quick snapshot skips this experiment and labels all mappings as candidates for that run. See the [recorded i7-13620H topology snapshot](../examples/traces/windows-i7-13620h-topology.txt).

1. Open the [64-bit standalone Core Temp](https://www.alcpu.com/CoreTemp/) sensor monitor and leave it running in the same Windows session. This run used version 1.21 with a 1,000 ms polling interval and absolute temperatures. Windows may ask for permission to start its sensor driver.
2. From the ThermalCore repository, run the following in PowerShell with 64-bit Python. The demo uses the Python standard library and reads the monitor's existing shared memory.

   ```powershell
   $trace = Join-Path $env:TEMP ("thermoshift-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".csv")
   python -B -m examples.hardware_migration_demo --cpus 2 4 --csv $trace
   ```

3. Watch the `move` row. The thread ID and cumulative work count carry across the move. The observed CPU changes from 2 to 4. Compare the temperature and load of Core Temp channels 1 and 2 over the following samples. These columns are snapshots of Core Temp's most recent poll. The temperature can repeat on consecutive rows.
4. Inspect the samples directly.

   ```powershell
   Import-Csv $trace | Format-Table elapsed_s,event,thread_id,target_cpu,observed_cpu,channel_1_C,channel_2_C,blocks_done
   ```

On a different single-socket, single-processor-group Windows machine, omit `--cpus 2 4` to let the demo pick two available physical cores of the same efficiency class. Support has been verified on the i7-13620H. Close Core Temp when finished.

## What the checks establish

- **Thread placement.** The worker changes its own affinity and calls Windows to sample the CPU it is running on. Each phase hashes the same number of 64 KiB blocks. The demo restores the original affinity on completion or an exception. [Windows thread affinity](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadaffinitymask) · [Current processor number](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getcurrentprocessornumber)
- **Sensor identity.** Core Temp publishes ordered arrays of temperatures and loads. Windows reports physical cores and their logical processors. The demo proposes channel ordinals from the Windows topology, then checks whether the expected channels show opposite load shifts. It ignores the first poll in each phase and uses the median of the remaining samples. Each shift must be at least 15 percentage points and lead all other channels in its direction by at least 5 points. Background activity can make this empirical check inconclusive. [Core Temp shared memory](https://www.alcpu.com/CoreTemp/developers.html) · [Windows CPU topology](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-system_cpu_set_information)
- **Outcomes.** Exit code 0 means both checks passed. Code 2 means placement succeeded and the load evidence for the sensor mapping was inconclusive. Code 1 means the run could not complete. The CSV includes the observation time in UTC, elapsed time, and every channel so you can inspect the same evidence independently.

## Check the five hardware stages in order

| Stage | Verify before proceeding |
|---|---|
| 1. Live per-core sensing | Core Temp is publishing valid absolute temperatures. Confirm the temperature or load changes between sensor samples. |
| 2. Windows topology and utilization | Run the topology report with `--verify`. Check that both chosen logical CPUs have corroborated channels, distinct physical cores and the same efficiency class. Day 5 uses per-logical-CPU utilization for destination capacity. |
| 3. Owned test workload | Run the directed move above and check that both phases hashed the same number of blocks. |
| 4. Windows move | In the same run, check that the worker retains its thread ID and its observed CPU matches the new target. The placement wrapper restores the original affinity on exit. |
| 5. Day 5 feedback loop | Run the automatic demo below. Look for approval, Windows-confirmed placement and the next decision from a new sensor payload. |

## Recorded laptop run

The [hardware trace](../examples/traces/windows-i7-13620h-migration.csv) contains observations from the ASUS laptop's Intel Core i7-13620H. Core Temp channel 1 corresponded to Windows CPU 2 and channel 2 to Windows CPU 4 in this run.

| Elapsed time | Event | Worker thread | Observed CPU | Channel 1 | Channel 2 |
|---|---|---:|---:|---:|---:|
| 5.51 s | Last source sample | 10320 | 2 | 57.5 °C | 54.5 °C |
| 5.51 s | Move observed | 10320 | 4 | 57.5 °C | 54.5 °C |
| 6.61 s | First destination sample | 10320 | 4 | 50.5 °C | 59.5 °C |

Temperature depends on background activity, cooling, and polling time. Use the thread ID, observed CPU and channel-load check to verify a new run. A sustained cooling benefit requires a separate controlled comparison.

## Verify an automatic move and the next scheduler decision

### Watch the live demo in a floating monitor

In the portable Windows app, open the tray icon and click **Run handoff demo**.
The panel calibrates two same-class cores, then runs the guarded hash worker with
a 57 °C demonstration threshold. Orange marks the source row and teal marks
the destination when the thread arrives. The card distinguishes calibration,
confirmed placement, and the next measured sample. It keeps the final decision
visible after the demo ends. Closing the panel ends its worker.

The panel chooses a warm source that has an eligible peer in the same Windows
efficiency class. On systems with three or more reported classes, the highest
class is excluded from demo calibration and scheduling.

Leave Core Temp running. From the repository root, run these commands in PowerShell. The small always-on-top window opens in the upper-left corner. It shows each sensor channel's temperature, load and clock speed, highlights the hottest reading, and displays package power when available.

```powershell
$trace = Join-Path $env:TEMP ("thermoshift-panel-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".csv")
Start-Process pythonw -ArgumentList "-B -m examples.live_temperature_panel --csv `"$trace`""
python -B -m examples.live_scheduler_demo --cpus 4 10 --hot-c 70 --csv $trace
```

The CPU pair above is for the i7-13620H. Select a pair on distinct eligible same-class physical cores for another machine. Use the printed calibration mapping to match Windows CPU numbers to the panel's Core Temp channel numbers. The panel refreshes once per second and keeps the last confirmed scheduler handoff visible until you close it.

Leave Core Temp running with absolute temperatures and a polling interval of at most 1,000 ms. From the repository root on the i7-13620H, run:

```powershell
$trace = Join-Path $env:TEMP ("thermoshift-live-" + (Get-Date -Format yyyyMMdd-HHmmss) + ".csv")
python -B -m examples.live_scheduler_demo --cpus 4 2 --hot-c 57 --csv $trace
Import-Csv $trace | Format-Table cycle,thread_id,owner_before,observed_after,cpu4_C,cpu2_C,action,handoff_us,decision_to_placement_us
```

Phase 1 moves the worker deliberately to verify which temperature channels belong to the two cores. Phase 2 starts a new Day 5 scheduling run. Only Phase 2 writes to this CSV. The example uses 57 °C as a **demonstration threshold**. Omitting `--hot-c` uses the project's normal 70 °C HOT threshold.

For each decision, the worker samples physical-core temperatures from Core Temp, reads logical-CPU utilization from Windows, and measures its own CPU time. The scheduler sees the worker on the logical CPU confirmed by Windows. Day 5 evaluates the destination, capacity, projected benefit and workload cooldown. Its power and thermal projections are estimates. Only a worker at or above the measured threshold is eligible to migrate. An approved move changes the affinity of this test thread and must be confirmed by Windows.

Find a `MOVE` row. Its `owner_before` and `observed_after` should differ. On the **very next row**, check that the thread ID is the same, that the owner matches the previous destination, and that the new temperatures, decision, and reason were recorded. `HOLD` can indicate recovery, insufficient benefit, a busy destination, or cooldown. The controller waits for a changed Core Temp payload before replanning and stops if the provider stays unchanged. Core Temp supplies no sensor sequence number, so an individual temperature may legitimately repeat.

On a `MOVE` row, `handoff_us` measures the affinity call through confirmation on the destination CPU. `decision_to_placement_us` also includes thermal analysis and planning. Both timers start after the sensor and utilization readings have been collected. Temperature samples are too far apart to resolve heat during the handoff itself. Compare the two core readings on the move row with the next fresh decision to see where heat went as the worker continued.

The live demo uses the experimental guarded handoff. It reserves 3 °C below the HOT threshold and requires the projected destination to be at least 8 °C cooler than the measured source. The 8 °C setting comes from a destination's observed rise on this laptop. The trace records the projected temperatures, projection horizon, predicted pair peak reduction, and estimated source power reduction.

In a [second verification at the default 70 °C threshold](../examples/traces/windows-i7-13620h-model-feedback.csv), cycle 10 moved thread 4480 from CPU 2 at 84.5 °C to CPU 4 at 64.5 °C. The model projected a 1.58 °C reduction in the pair's peak versus keeping the workload in place, over a 10-second horizon. After 1.10 seconds, both sensors read 63.5 °C. Cycle 11 evaluated that new sample and held the same thread on CPU 4 with status `NORMAL`.

Exit code 0 means an automatic move and its next decision were verified. Code 2 means mapping, migration, or follow-up could not be verified. Code 1 reports a sensor, counter, placement, or input error. The demo restores original affinity when it exits. Use `--cycles` to change the observation window (24 cycles by default). An invalid Windows rate interval skips that cycle. After a move, the demo allows up to three cycles to collect valid feedback.

In the [recorded automatic run](../examples/traces/windows-i7-13620h-live-scheduler.csv), cycle 2 moved thread 20020 from CPU 4 (57.5 °C) to CPU 2 (50.5 °C). In cycle 3, CPU 4 read 52.5 °C and CPU 2 read 56.5 °C. The worker stayed on CPU 2. Its Day 5 thermal state was HOT as its temperature rose, while its measured temperature remained below the configured 57 °C migration threshold. The recorded run demonstrates the feedback mechanism; sustained cooling and throughput gains require matched hardware comparisons.

## Compare against normal Windows scheduling

Use `--compare-all-cores` in the benchmark to compare the guarded two-core and all-core policies directly. Both arms begin on the same logical CPU, use the same guard thresholds and read the same counters. The benchmark matches starting temperatures across all calibrated channels. The live launcher considers calibrated cores in the worker's starting class. To run the two-core live demo directly, pass `--cpus SOURCE DESTINATION` to `examples.live_scheduler_demo`.

To benchmark the same guarded policy used in the live demo, use this command with Core Temp running. It checks for a changed sensor frame at hashing checkpoints once at least 250 ms has elapsed since the last decision. The provider's refresh rate and the workload checkpoint spacing determine when a decision can actually run.

```powershell
python -B -m examples.windows_scheduler_benchmark --guarded-handoff --cpus 4 2 --hot-c 55 --pairs 2 --output "$env:TEMP\thermoshift-guarded-$(Get-Date -Format yyyyMMdd-HHmmss)"
```

For the original direct-move comparison, run this command from the repository root. It writes the trial summaries and per-channel samples to a new directory.

```powershell
python -B -m examples.windows_scheduler_benchmark --output "$env:TEMP\thermoshift-benchmark"
```

Each trial hashes 16 GiB of identical input using the same burst-and-rest pattern. Windows selects the worker's CPU freely in its arm. The ThermoShift arm starts on logical CPU 4 and can move between CPUs 4 and 2 at the 57 °C demo threshold. Both arms sample every physical-core channel, and the analysis takes the maximum recorded temperature in each trial. Wall-clock time includes waiting between bursts and the active planner's overhead. The benchmark alternates arm order. The second trial can start only when the system peak and each of the two candidate cores are individually within 3 °C of the first trial's starting readings. After a 45-second timeout, the runner records the rejected attempt in `rejected.txt` and repeats the pair. The results include the starting reading of every core. Trials with zero moves remain in the comparison.

The `samples.csv` trace includes `channel_N_clock_MHz` and `package_watts` from the same Core Temp shared-memory snapshot as the temperatures. Clock speed is the reported per-core multiplier times the base clock. It is a sampled reading, with no effective frequency averaged over the interval. Package watts represent the processor package as a whole. A blank means the provider did not supply a valid power or clock reading. The `sensor_frame` number increments when the payload changes, so adjacent benchmark checkpoints can share a frame. The provider has no published sample timestamp. [Core Temp shared-memory layout](https://www.alcpu.com/CoreTemp/developers.html)

To reproduce the experimental Windows hint comparison, use a new output directory and the following command:

```powershell
python -B -m examples.windows_scheduler_benchmark --cooler-core-hints --cpus 6 4 --hot-c 51 --output "$env:TEMP\thermoshift-hints"
```

The 51 °C demo threshold makes the policy observable under a light workload. The benchmark first corroborates sensor mappings, then gives Windows a temporary preference for a distinct same-class physical core when it has projected temperature headroom and at most 25% logical CPU utilization. The benchmark keeps the existing matched-start checks for the system peak and the two reference cores. `HINT` records a request, `OBSERVED` means a later hashing checkpoint found the worker on the preferred physical core, and `EXPIRED` means no such placement was observed within the window. The `moves` column counts observations for this mode. Windows retains control of placement, and the default benchmark continues to use the Day 5 policy.

The recorded six pairs used battery power and the Balanced plan. The average of the sampled trial peaks was 64.5 °C with Windows and 60.5 °C with ThermoShift. Peaks improved in four pairs, tied in one, and increased in one. ThermoShift moved the worker in three of its six trials. Its median paired runtime was 4.2% longer, and five pairs finished slower with ThermoShift. The sampled temperature improved on average in this workload, with a runtime cost. These measurements describe this laptop and setup. Sensor polling can miss brief peaks. [Trial summaries](../examples/traces/windows-i7-13620h-benchmark/trials.csv) · [Raw samples](../examples/traces/windows-i7-13620h-benchmark/samples.csv)
