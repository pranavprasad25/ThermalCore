# Verify a two-core workload move on Windows

This experiment reads physical CPU temperature sensors and moves one hashing thread between two physical cores. The move happens at a fixed point so you can compare observations before and after it. Automatic thermal scheduling and comparison against normal Windows scheduling are later experiments.

## Run it on the i7-13620H laptop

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

## Recorded laptop run

The [hardware trace](../examples/traces/windows-i7-13620h-migration.csv) contains observations from the ASUS laptop's Intel Core i7-13620H. Core Temp channel 1 corresponded to Windows CPU 2 and channel 2 to Windows CPU 4 in this run.

| Elapsed time | Event | Worker thread | Observed CPU | Channel 1 | Channel 2 |
|---|---|---:|---:|---:|---:|
| 5.51 s | Last source sample | 10320 | 2 | 57.5 °C | 54.5 °C |
| 5.51 s | Move observed | 10320 | 4 | 57.5 °C | 54.5 °C |
| 6.61 s | First destination sample | 10320 | 4 | 50.5 °C | 59.5 °C |

Temperature depends on background activity, cooling, and polling time. Use the thread ID, observed CPU and channel-load check to verify a new run. A sustained cooling benefit requires a separate controlled comparison.
