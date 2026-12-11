# Windows scheduler experiments on the i7-13620H

The benchmark retained the original workload in [the hardware milestone](windows-hardware-milestone.md#compare-against-normal-windows-scheduling). Every trial hashed the same 16 GiB in 16 bursts. Both modes used the same block pattern, pause time, and Core Temp polling, and the comparison uses the highest sampled temperature across all ten physical-core channels. Runs alternated which mode went first. These experiments used AC power and the Windows Balanced plan. The earlier benchmark used battery power, so its absolute temperatures and runtimes are from a separate power condition.

The experimental policy let Windows place the thread at startup. When Day 5 approved a move, it confirmed the destination and then left all original logical CPUs available except the hot physical core's siblings for 2.2 seconds. Candidates represented distinct physical cores of the same efficiency class. Each experiment included six paired trials, including trials with no moves.

| Experiment | Change tested |
|---|---|
| 57 °C | Temporary exclusion at the original benchmark's demonstration threshold. |
| 70 °C | Default temperature threshold. Read the Windows utilization counters before identifying the thread's current CPU and recheck the owner immediately before applying a plan. |
| 70 °C with per-CPU counter recovery | Exclude individual logical CPUs with invalid utilization rates. Hold the worker if its current CPU lacks a valid sample. |

The temperature statistic is the mean of paired peak differences. The runtime statistic is the median of paired elapsed time percentage differences. Both are ThermoShift minus Windows. Starting temperatures sometimes differed after the bounded cooldown, including a 17 °C gap in the second experiment. The logs retain those pairs. A temperature difference in a run with no moves cannot establish a thermal benefit from migration. The polling interval can miss brief temperature peaks.

| Experiment | Change in peak temperature | Change in runtime | Confirmed moves |
|---|---:|---:|---:|
| [57 °C](../examples/traces/windows-i7-13620h-adaptive-57/trials.csv) | 0.00 °C | −0.08% | 0 |
| [70 °C](../examples/traces/windows-i7-13620h-adaptive-70/trials.csv) | +5.33 °C | +0.28% | 1 |
| [70 °C with per-CPU counter recovery](../examples/traces/windows-i7-13620h-adaptive-valid-counters/trials.csv) | −0.17 °C | +3.99% | 0 |

Each directory includes `samples.csv` with per-channel temperatures and observed worker placement. All 36 trials produced the same SHA-256 digest. The three experiments supplied no evidence of a migration policy that both reduced peak temperature and preserved runtime. Only the benchmark evidence was promoted to the main branch.

## Matched-start experiment with a confirmed move in every trial

The [updated benchmark](windows-hardware-milestone.md#compare-against-normal-windows-scheduling) rejects a pair if the second arm cannot start within 3 °C of the first arm for the hottest system reading and each candidate core. The new experiment finished six accepted pairs on AC power and the Balanced plan. One attempt timed out before running the second arm and was retried in the same order. Every accepted trial hashed 16 GiB with the same digest.

The experimental arm began on performance core CPU 4 for up to two bursts. When the worker reached 57 °C and the other verified core was at least 3 °C cooler with logical CPU utilization at or below 15%, the scheduler pinned the next burst to that core. It checked placement after hashing the first quarter of the burst and then restored Windows placement at the end of the burst. All six ThermoShift trials confirmed a move from CPU 4 to CPU 2.

The mean of the six trial peaks was 72.5 °C with Windows and 75.0 °C with ThermoShift. The peak was lower in one pair, equal in two, and higher in three. Median paired wall-clock time increased 0.24%. The experiment verified the migration behavior. The measured result does not support adopting the burst policy. [Paired trials](../examples/traces/windows-i7-13620h-matched-burst/trials.csv) · [Temperature and move samples](../examples/traces/windows-i7-13620h-matched-burst/samples.csv) · [Rejected attempt](../examples/traces/windows-i7-13620h-matched-burst/rejected.txt)

### Where the burst experiment gained heat

| Pair where ThermoShift was hotter | Destination at decision | Destination peak | Time after confirming the move |
|---|---:|---:|---:|
| 1 | 54.5 °C | 72.5 °C | 0.13 s |
| 3 | 54.5 °C | 76.5 °C | 0.25 s |
| 6 | 54.5 °C | 75.5 °C | 0.26 s |

CPU 2 set the hottest measured temperature in each of these runs while it was still hosting the pinned burst. In the other three runs, the peak appeared later on physical core 6, outside the migration pair. The destination's starting temperature described its headroom at the decision, while the full burst consumed that headroom. These observations show where and when the peaks happened. The trace contains no frequency or package-power measurements to isolate the effects of boosting and background activity. [Burst samples](../examples/traces/windows-i7-13620h-matched-burst/samples.csv)

## Matched-start experiment with Windows processor preferences

The prototype asked Windows to prefer a cooler physical core and left the worker's affinity unrestricted. A hint required a worker on one of the verified cores, within 2 °C of the hottest reading and at or above the test threshold. The destination had to be at least 4 °C cooler and at or below 25% logical utilization. The preference was cleared on observation or at the first checkpoint after 2.2 seconds. A hint was counted as observed only if a later hashing checkpoint checked in on that physical core before expiry. Windows could also have chosen that placement independently.

Both configurations ran on battery with the Balanced plan. Each included six pairs of the same 16 GiB benchmark, with accepted starts within 3 °C on the system peak and each candidate core. The second configuration used physical cores 6 and 4 after the first run showed those cores handled much of the Windows workload, and it used a lower threshold to exercise the policy on battery.

| Configuration | Mean Windows peak | Mean ThermoShift peak | Median paired runtime difference | Hints issued / observed |
|---|---:|---:|---:|---:|
| [CPUs 6 and 2, 57 °C](../examples/traces/windows-i7-13620h-preferred-matched/trials.csv) | 67.00 °C | 59.00 °C | +4.24% | 1 / 0 |
| [CPUs 6 and 4, 53 °C](../examples/traces/windows-i7-13620h-preferred-matched-heavier-pair/trials.csv) | 56.17 °C | 55.00 °C | +0.38% | 8 / 5 |

In the second configuration, successful observations occurred in four ThermoShift trials. The system peak was lower in three pairs, tied in one, and higher in two. Median runtime increased by about 0.06 seconds. The first configuration's apparent cooling occurred without any observed moves. The results do not demonstrate a cooling gain without a throughput cost, so the prototype was kept out of the default policy. [First run samples](../examples/traces/windows-i7-13620h-preferred-matched/samples.csv) · [Second run samples](../examples/traces/windows-i7-13620h-preferred-matched-heavier-pair/samples.csv)

## Clock and package power during a matched benchmark

Core Temp delivered clock and power data in all 768 checkpoints from the six matched pairs. These trials used the same 16 GiB workload on battery with the Balanced plan. The tested tuning used logical CPUs 6 and 4, a 53 °C threshold, and a one-second extrapolation of the cooler core's warming trend. A hint required the projected destination to remain at least 4 °C below the current source temperature, in addition to the earlier utilization and same-class checks.

ThermoShift averaged 0.83 °C cooler and its median paired runtime was 0.55% shorter. No hints fired in any of the six trials, so these differences provide no evidence of a benefit from the tuning. The paired runtime differences ranged from −28.59% to +77.61% even with matched starting temperatures. [Trial summaries](../examples/traces/windows-i7-13620h-boost-matched/trials.csv) · [Raw telemetry](../examples/traces/windows-i7-13620h-boost-matched/samples.csv)

In the matched benchmark, one 62.5 °C peak coincided with 3.89 GHz on the hot physical core and 12.33 W across the CPU package. A different 61.5 °C peak coincided with 3.79 GHz and 15.22 W. Both clocks were above Intel's 2.4 GHz performance-core base frequency. The trace contains occasional high clocks and package power together with high temperatures, but those observations also occurred without intervention. [Intel's i7-13620H frequency specifications](https://download.intel.com/newsroom/2023/client-computing/Intel-13th-Gen-Core-Mobile-Press-Deck.pdf#page=25)

The directed replay hashed 6 GiB on each of CPUs 4 and 2. At the move, the latest reading for CPU 2 was 49.5 °C and 1.40 GHz at 9.09 W package power. At the first updated frame about 0.60 seconds later, CPU 2 read 52.5 °C and 1.40 GHz at 10.54 W. The replay captured heating after the move while the sampled destination clock stayed below base. A prior sample showed 3.69 GHz on CPU 2 while the worker was pinned to CPU 4. Core Temp clock ratios are sampled and power is package-wide, so the data cannot attribute a sub-second spike to this worker or rule out brief boost between frames. This replay was separate from the paired timing runs. [Directed clock and power trace](../examples/traces/windows-i7-13620h-boost-directed-probe.csv)

## Cooler-core hints across verified cores

The experimental policy broadened the source and destination beyond the two reference cores. Calibration corroborated all ten physical cores, and candidates remained within the worker's efficiency class. The demo threshold was 51 °C. A candidate had to be at least 2.5 °C cooler after a half-second projection of its warming trend and have at most 25% logical CPU utilization. Windows retained normal affinity. A hint ended on observation or at the first checkpoint after its 2.2-second deadline. [Reproduction command](windows-hardware-milestone.md#compare-against-normal-windows-scheduling)

Six matched 16 GiB pairs ran on battery with the Balanced plan. The system peak and both reference cores started within 3 °C in all accepted pairs. One start mismatch was logged and retried. All accepted trials produced the same checksum and had package power and clocks at every checkpoint.

| Measure | Windows | Cooler-core hints |
|---|---:|---:|
| Mean of trial peak temperatures | 60.50 °C | 59.17 °C |
| Largest sampled clock across all cores | 3.89 GHz | 3.89 GHz |
| Largest sampled package power | 23.38 W | 15.04 W |
| Median paired elapsed-time difference | Baseline | −0.88% |

The ThermoShift arm issued 22 hints and recorded 8 arrivals on the preferred physical core across all six trials. Twelve hints expired and two remained unresolved when their trials finished. These observations show the worker ran on the hinted core within the observation window. Windows could have chosen the same placement independently.

Three pairs were both cooler and faster. One tied on temperature, one ran hotter, and two were slower. The peak differences, ThermoShift minus Windows, were −1, 0, −11, −1, +7, and −2 °C. The 11 °C pair drove the average. The five other pairs averaged +0.60 °C. The benchmark retains all six and the policy remains opt-in. The power figures are sampled peaks, with no energy-per-work or boost-causality conclusion. [Paired trials](../examples/traces/windows-i7-13620h-broad-hints/trials.csv) · [Raw telemetry and placement](../examples/traces/windows-i7-13620h-broad-hints/samples.csv) · [Rejected attempt](../examples/traces/windows-i7-13620h-broad-hints/rejected.txt)

## Direct handoff latency and temperature

These i7-13620H experiments used the same 16 GiB hash, CPUs 4 and 2, a 55 °C benchmark threshold, matched starts, and alternating run order. Each stage ran two Windows/ThermoShift pairs. The benchmark starts the direct-policy worker on CPU 4 even if it later makes zero moves. Windows can place its worker freely throughout. The measured runtime includes this placement difference, scheduler overhead, and background variation.

| Two-pair run | Mean peak change vs Windows | Median paired runtime change | Automatic moves |
|---|---:|---:|---:|
| [Original direct policy](../examples/traces/windows-i7-13620h-handoff/before-trials.csv) | +3.50 °C | −2.73% | 1 |
| [Earlier decision, 3 °C destination margin](../examples/traces/windows-i7-13620h-handoff/initial-guard-trials.csv) | +5.00 °C | −13.34% | 1 |
| [Added 8 °C source-to-projected-destination margin](../examples/traces/windows-i7-13620h-handoff/guarded-trials.csv) | −9.00 °C | +12.43% | 0 |

The initial guard's benchmark move took 133.7 µs from the affinity request to confirmed placement. At the next changed frame, the source had cooled from 63.5 to 55.5 °C and the destination had warmed from 50.5 to 53.5 °C. In a separate 57 °C live demo, the destination rose 8 °C and the pair peak rose 1 °C. That observation motivated testing an 8 °C projected gap. [Benchmark samples](../examples/traces/windows-i7-13620h-handoff/initial-guard-samples.csv) · [Initial live demo](../examples/traces/windows-i7-13620h-handoff/initial-guard-live.csv)

In the guarded live demo, cycle 3 moved the same thread from CPU 4 to CPU 2. The decision took 984.2 µs including the 146.4 µs handoff. At cycle 4, 1.10 seconds later, CPU 4 had fallen from 62.5 to 54.5 °C and CPU 2 had risen from 51.5 to 62.5 °C. The pair peak held at 62.5 °C. These samples resolve heating during subsequent work. Temperature during the handoff is below the sensor's time resolution. [Guarded live trace](../examples/traces/windows-i7-13620h-handoff/guarded-live.csv)

## All-core versus two-core scheduling

The candidate pool covers every calibrated, process-eligible physical core on the i7-13620H, with one logical CPU representing each core. A changed sensor frame triggers an evaluation at the next eligible hashing checkpoint. The scheduler rejects candidates without usable utilization, sufficient projected thermal headroom or capacity, and ranks the remaining candidates using its existing policy score. Performance and efficiency cores both enter the candidate pool. The reported runtime includes the effects of switching between those core types.

```powershell
python -B -m examples.windows_scheduler_benchmark --compare-all-cores --cpus 0 2 --hot-c 70 --pairs 6 --output new-all-core-benchmark
python -B thermoshift.py stats new-all-core-benchmark/trials.csv --samples new-all-core-benchmark/samples.csv
```

Both arms started on logical CPU 0 and used the guarded policy with a 70 °C trigger. The two-core arm could move between logical CPUs 0 and 2. The all-core arm could move among all ten calibrated physical cores. Both arms queried the same ten utilization counters, hashed 16 GiB with identical checksums and used the same burst and rest timing. The starting temperature of each calibrated channel and the system peak had to match within 3 °C. The run alternated arm order and used AC power and Windows Balanced. The primary measure was the highest temperature sampled across all ten physical-core channels during a trial.

| Measure | Two-core | All-core |
|---|---:|---:|
| Mean whole-chip peak | 79.50 °C | 77.33 °C |
| Mean elapsed time per 16 GiB | 14.584 s | 14.284 s |
| Confirmed migrations | 7 | 6 |
| Median decision to confirmed placement | 0.925 ms | 2.006 ms |
| Estimated CPU package energy per trial | 209.81 J | 163.48 J |

The all-core mean peak was **2.17 °C lower**. It was cooler in four of six pairs. Paired peak differences ranged from 14 °C cooler to 11 °C hotter. The largest cooling difference occurred when neither policy moved the worker. Across the four pairs where all-core did move, its peak averaged 1.00 °C higher. Those observed subsets are descriptive. The experiment gives mixed evidence on whether expanding the candidate pool improves cooling.

The median paired runtime change was **+0.40%**. All-core ran cooler and completed at least as fast in one of six pairs. Four of its six moves used destinations outside CPUs 0 and 2, including efficiency cores 14 and 15. The package energy estimate integrates sampled watts between the first and last checkpoints, covering about 99% of each arm's elapsed time. The six pairs describe this workload and laptop. [Trial summaries](../examples/traces/windows-i7-13620h-all-core/trials.csv) · [Raw temperatures and placement](../examples/traces/windows-i7-13620h-all-core/samples.csv)

## Adaptive thermal placement

The experimental Windows policy moves the worker immediately before an existing rest between bursts. An initial pilot completed one matched block with zero moves at a fixed 63 °C trigger on battery. The adaptive rule triggers at the lower of 7 °C below HOT and 3 °C above the starting chip peak. The worker's core must be within 4 °C of the current chip peak. The policy requires a confirmed same-class core with at most 30% logical utilization and at least 4 °C of headroom after accounting for its warming trend. It allows at least one second between moves and two seconds before returning to a core it left.

```powershell
python -B -m examples.windows_scheduler_benchmark --compare-optimized --cpus 0 2 --hot-c 70 --pairs 6 --output new-adaptive-placement-benchmark
python -B thermoshift.py stats new-adaptive-placement-benchmark/trials.csv --samples new-adaptive-placement-benchmark/samples.csv
```

Each of the six blocks hashes the same 16 GiB under normal Windows placement, the current guarded all-core policy and the experimental policy. Both ThermoShift arms start their worker on CPU 0. Windows places its worker normally. The six possible arm orders are each used once. Every accepted start must match the chip peak and each calibrated channel of every earlier arm within 3 °C. All three arms use the same counters, checkpoint spacing, work chunks and inter-burst rest. The acceptance target is a lower mean whole-chip peak and a median paired runtime change at or below zero against both baselines.

### Direct moves between bursts

The laptop ran on battery with the Windows Balanced plan. All ten physical cores calibrated. All 18 accepted trials hashed the same 16 GiB and produced identical checksums.

| Measure | Windows | Current all-core | Adaptive direct moves |
|---|---:|---:|---:|
| Mean whole-chip peak | 53.33 °C | 56.67 °C | 54.33 °C |
| Mean time-weighted hottest core | 51.76 °C | 52.69 °C | 52.03 °C |
| Mean runtime | 16.216 s | 16.099 s | 16.207 s |
| Estimated CPU package energy | 104.69 J | 110.80 J | 109.07 J |
| Policy-confirmed moves | — | 0 | 19 |

The candidate was cooler than current all-core in all six blocks. Its mean peak was 2.33 °C lower and median paired runtime was 0.74% longer. Normal Windows had a 1.00 °C lower mean peak. The candidate tied twice and was hotter four times against Windows. Its median paired runtime was 0.23% shorter. The adaptive direct policy missed the combined target. Package energy is the integral of sampled package watts over roughly 99% of each trial. [Trials](../examples/traces/windows-i7-13620h-adaptive-placement/trials.csv) · [Samples](../examples/traces/windows-i7-13620h-adaptive-placement/samples.csv)

### Adaptive Windows placement hints

The second candidate keeps the worker's normal Windows affinity. It requests a cooler core only when the worker is within 2 °C of the chip peak and above the lower of 7 °C below HOT and 1 °C above the starting chip peak. The candidate core needs at least 2.5 °C of projected headroom and at most 25% logical utilization. A core marked parked at discovery needs another 1.5 °C of headroom. The initial hint pilot excluded parked cores and issued zero hints in its first block. An observed arrival records the worker on the preferred physical core while the hint was active. Windows may select that core on its own.

```powershell
python -B -m examples.windows_scheduler_benchmark --compare-guided --cpus 0 2 --hot-c 70 --pairs 6 --output new-adaptive-hints-benchmark
python -B thermoshift.py stats new-adaptive-hints-benchmark/trials.csv --samples new-adaptive-hints-benchmark/samples.csv
```

The laptop stayed on battery with Windows Balanced. Windows and the hint arm started with normal affinity. Only the current all-core arm started pinned to CPU 0. The benchmark calibrated ten physical cores and accepted all six equal-work blocks. It retried one block after the last arm could not match the two earlier starting temperatures.

| Measure | Windows | Current all-core | Adaptive hints |
|---|---:|---:|---:|
| Mean whole-chip peak | 52.17 °C | 53.50 °C | 52.67 °C |
| Mean time-weighted hottest core | 50.52 °C | 50.97 °C | 50.37 °C |
| Mean runtime | 16.226 s | 16.095 s | 16.234 s |
| Estimated CPU package energy | 103.45 J | 105.55 J | 101.06 J |

The candidate issued 18 hints. Six arrivals were observed, nine hints expired and three reached trial end unresolved. The mean hottest sampled temperature was 0.83 °C lower than current all-core and 0.50 °C higher than Windows. Median paired runtime increased 0.85% versus current all-core and 0.10% versus Windows. Neither candidate reached the combined cooling and runtime target in this workload on battery. [Trials](../examples/traces/windows-i7-13620h-adaptive-hints/trials.csv) · [Samples](../examples/traces/windows-i7-13620h-adaptive-hints/samples.csv) · [Rejected start](../examples/traces/windows-i7-13620h-adaptive-hints/rejected.txt)

## Heavier AC workload

Each arm hashes 32 GiB in 32 bursts with 100 ms of rest between bursts. The older battery comparison hashed 16 GiB with 300 ms rests. The AC test aborts the current block if Windows reports offline or unknown power at a timed checkpoint. All arms use the same hashing, rest time and telemetry. The main outcomes are the sampled whole-chip peak and matched runtime. The time-weighted hottest-core temperature and sampled package energy give additional context.

The exploratory pilot uses a forward order and its reverse. The throughput-profiled candidate uses each core's measured hash rate from successful sensor calibration. It can use cores whose median throughput is at least 97% of the fastest observed. It starts on the coolest of these cores, requires 6 °C of projected destination headroom, waits two seconds between moves and waits four seconds before revisiting a departed core. Hash rates, shortlist membership and the actual starting CPU are recorded. Reusing calibration avoids adding a profiling workload. The timed trials measure whether these choices preserve throughput as the chip warms.

```powershell
python -B -m examples.windows_scheduler_benchmark --compare-optimized --require-ac --bursts 32 --pause-seconds 0.1 --cpus 0 2 --hot-c 70 --pairs 2 --pilot --output new-ac-pilot
python -B -m examples.windows_scheduler_benchmark --compare-profiled --require-ac --match-chip-start --cooldown-seconds 15 --bursts 32 --pause-seconds 0.1 --cpus 0 2 --hot-c 70 --pairs 6 --output new-ac-profiled
python -B thermoshift.py stats new-ac-profiled/trials.csv --samples new-ac-profiled/samples.csv
```

The confirmation run uses a 15-second minimum cooldown. It matches both the maximum and mean of the starting core temperatures within 3 °C across all arms in a block. Individual core temperatures can differ. The report shows each arm's starting peak and its rise above that value alongside the measured peaks.

The strict per-core pilot completed one valid block before being stopped after repeated start mismatches. Windows peaked at 92.5 °C in 19.641 s, current all-core at 90.5 °C in 19.687 s and adaptive direct placement at 94.5 °C in 20.001 s. The adaptive arm made 12 moves and started 3 °C warmer than Windows. [Pilot trials](../examples/traces/windows-i7-13620h-ac-heavy-pilot/trials.csv) · [Rejected starts](../examples/traces/windows-i7-13620h-ac-heavy-pilot/rejected.txt)

The profile calibrated all ten physical cores and selected logical CPUs 7 and 8. All 18 accepted trials ran on AC with Windows Balanced. Every arm hashed the same 32 GiB and produced the same checksum.

| Measure | Windows | Current all-core | Throughput-profiled |
|---|---:|---:|---:|
| Mean sampled whole-chip peak | 88.50 °C | 89.17 °C | 92.00 °C |
| Mean time-weighted hottest core | 80.99 °C | 83.19 °C | 85.53 °C |
| Mean elapsed time | 20.009 s | 21.047 s | 20.723 s |
| Estimated CPU package energy | 455.07 J | 490.77 J | 498.97 J |
| Confirmed scheduler moves | — | 13 | 18 |

The profiled candidate averaged 3.50 °C hotter than Windows and 2.83 °C hotter than current all-core. It was cooler than Windows in two blocks, tied in two and hotter in two. Its median paired runtime was 0.51% shorter than Windows, while the mean took 0.714 s longer. Runtime differences versus Windows ranged from 2.40% faster to 23.21% slower. The slowest block started near 90 °C and made zero moves. Initial throughput screening did not protect the hot worker from a slow placement once the chip warmed up. [Trials](../examples/traces/windows-i7-13620h-ac-heavy-profiled/trials.csv) · [Samples](../examples/traces/windows-i7-13620h-ac-heavy-profiled/samples.csv) · [Core throughput calibration](../examples/traces/windows-i7-13620h-ac-heavy-profiled/core-profile.csv)

### Throughput fallback

The fallback variant expands the pool to cores within 5% of the fastest observed throughput. It starts with normal affinity when the chip peak is at least 15 °C above HOT (85 °C at the benchmark's 70 °C setting). Otherwise it can pin and move within the profiled candidates. It restores the original affinity for the rest of the trial if a checkpoint reaches that temperature or two consecutive bursts run below 90% of the best median calibration rate. It does the same amount of hashing and adds no rest. A release cannot undo heat or delay already incurred.

```powershell
python -B -m examples.windows_scheduler_benchmark --compare-profiled-fallback --require-ac --match-chip-start --cooldown-seconds 15 --bursts 32 --pause-seconds 0.1 --cpus 0 2 --hot-c 70 --pairs 2 --pilot --output new-ac-fallback
```

The first fallback attempt stopped when Windows reported battery power. It completed no matched block, so it supplies no measured comparison for this variant. The software tests exercise both hot-start bypass and release after two slow bursts.
