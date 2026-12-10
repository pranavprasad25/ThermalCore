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
