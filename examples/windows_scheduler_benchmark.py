"""Compare normal Windows placement and the live ThermoShift policy on identical work."""

import argparse
import csv
import hashlib
import math
import sys
import time
from contextlib import nullcontext
from itertools import permutations
from pathlib import Path
from statistics import mean, median

from examples.hardware_migration_demo import run as verify_mapping
from examples.windows_cpu_topology import calibrated_cpus, verification_pairs
from src.analysis.performance_report import paired_differences
from src.hardware.cooler_core_hints import CoolerCoreHints
from src.hardware.live_scheduler import LiveWorkerScheduler
from src.hardware.thermal_placement import ThermalPlacement
from src.hardware.windows import InvalidCounterInterval, WindowsHardware, core_temp_channels, logical_cpu_loads, select_pair
from src.scheduler import CoreTelemetry


CHUNK = bytes(64 * 1024)
BURSTS = 16
BLOCKS_PER_BURST = 16384
BURST_PAUSE_SECONDS = .30
COOLDOWN_SECONDS = 6.0

START_TOLERANCE_C = 3


class StartTemperatureMismatch(RuntimeError):
    pass


def check_power(hardware):
    if not hardware.on_ac_power():
        raise RuntimeError("AC power is required. The current benchmark block was not accepted.")


def comparable_channels(channels, rates, *, fraction=.97):
    typical = {cpu: median(rates[cpu]) for cpu in channels if rates.get(cpu)}
    if not typical:
        raise RuntimeError("Calibration recorded no hash rates.")
    threshold = fraction * max(typical.values())
    return {cpu: channels[cpu] for cpu in typical if typical[cpu] >= threshold}


def matching_start(temperatures, target, channels, *, match_chip=False):
    if abs(max(temperatures) - max(target)) > START_TOLERANCE_C:
        return False
    if match_chip:
        return abs(mean(temperatures) - mean(target)) <= START_TOLERANCE_C
    return all(abs(temperatures[i] - target[i]) <= START_TOLERANCE_C for i in channels)


def settle(hardware, count, target, channels=(), *, additional_starts=(), cooldown_seconds=COOLDOWN_SECONDS,
           match_chip=False):
    """Wait for a matching measured start, or reject the attempt before timing it."""
    start = time.monotonic()
    time.sleep(cooldown_seconds)
    while True:
        frame = hardware.sample(count)
        if target is None or all(matching_start(frame[0], ref, channels, match_chip=match_chip)
                                 for ref in (target, *additional_starts)):
            return frame
        if time.monotonic() - start >= cooldown_seconds + 39:
            raise StartTemperatureMismatch(f"Timed out matching {target}; latest readings {frame[0]}")
        time.sleep(1)


def trial(hardware, cpus, channels, count, mode, hot_c, target, *, hint_topology=None, guarded_handoff=False,
          all_core_channels=None, topology=(), additional_starts=(), guided=False,
          bursts=None, pause_seconds=BURST_PAUSE_SECONDS, require_ac=False, profiled_channels=None,
          cooldown_seconds=COOLDOWN_SECONDS, match_chip=False, minimum_rate=None):
    if bursts is None:
        bursts = BURSTS
    active = mode != "Windows"
    use_guided = mode == "Optimized" and guided
    use_hints = active and (hint_topology is not None or use_guided)
    decision_interval = .25 if guarded_handoff else 1.05
    use_optimized = mode == "Optimized" and not guided
    use_guarded = active and not use_hints and not use_optimized
    controller = LiveWorkerScheduler(hot_c, guarded_handoff=guarded_handoff) if use_guarded else None
    digest = hashlib.sha256()
    samples = []
    moves = 0
    owner = cpus[0]
    # Open and prime the same utilization counters in both arms, outside the timed work.
    monitored_cpus = tuple(p.logical for p in hint_topology[0]) if hint_topology else cpus
    counter_options = {"omit_invalid": True} if hint_topology else {}
    candidates = dict(zip(cpus, channels))
    start_channels = channels
    if all_core_channels is not None:
        monitored_cpus = tuple(all_core_channels)
        counter_options = {"omit_invalid": True}
        start_channels = tuple(all_core_channels.values())
        if mode == "All-core":
            candidates = all_core_channels
    with logical_cpu_loads(monitored_cpus, **counter_options) as read_loads:
        matching_options = {}
        if additional_starts:
            matching_options["additional_starts"] = additional_starts
        if cooldown_seconds != COOLDOWN_SECONDS:
            matching_options["cooldown_seconds"] = cooldown_seconds
        if match_chip:
            matching_options["match_chip"] = True
        previous = settle(hardware, count, target, start_channels, **matching_options)
        initial_temperatures = previous[0]
        initial_peak = max(initial_temperatures)
        if require_ac:
            check_power(hardware)
        optimized = None
        speed_guard = use_optimized and minimum_rate is not None
        release_temperature = hot_c + 15
        bypass_hot_start = speed_guard and initial_peak >= release_temperature
        fallback_at_s = 0.0 if bypass_hot_start else None
        if use_optimized and not bypass_hot_start:
            placement_channels = profiled_channels or all_core_channels
            if profiled_channels:
                owner = min(placement_channels, key=lambda cpu: initial_temperatures[placement_channels[cpu]])
            source = next(p for p in topology if p.logical == owner)
            optimized = ThermalPlacement(topology, placement_channels, source, hot_c, initial_temperatures,
                                         profiled=profiled_channels is not None)
        initial_cpu = owner if controller or optimized else None
        start = time.perf_counter()
        changed_at = last_tick = start
        cpu_start = time.thread_time()
        last_decision_frame = previous
        placement = hardware.preferred_cpu() if use_hints else (
            hardware.pinned(owner) if controller or optimized else nullcontext())
        frame_id = 0
        last_telemetry = None
        last_optimized_temperatures = None
        latest_loads = None
        slow_bursts = 0
        with placement as affinity_action:
            if use_guided:
                verified = {p.physical: all_core_channels[p.logical] for p in topology if p.logical in all_core_channels}
                processors = tuple(p for p in topology if p.physical in verified)
                hints = CoolerCoreHints(processors, verified, min(hot_c - 7, initial_peak + 1),
                                        affinity_action, peak_margin=2, parked_penalty=1.5)
            else:
                hints = CoolerCoreHints(*hint_topology, hot_c, affinity_action) if use_hints else None
            for burst in range(bursts):
                burst_start = time.perf_counter() if speed_guard and optimized else None
                for quarter in range(4):
                    for _ in range(BLOCKS_PER_BURST // 4):
                        digest.update(CHUNK)
                    if require_ac:
                        check_power(hardware)
                    telemetry = hardware.sample_telemetry(count)
                    frame = telemetry.temperatures, telemetry.loads
                    now = time.perf_counter()
                    if telemetry != last_telemetry:
                        changed_at = now
                        frame_id += 1
                    elif now - changed_at > 3:
                        raise RuntimeError("Sensor frame stopped updating during the benchmark.")
                    last_telemetry = telemetry
                    temps, _ = frame
                    before = hardware.running_cpu()
                    action, reason = "", ""
                    handoff_us = None
                    decision_to_placement_us = None
                    if hints:
                        action, reason = hints.observe(now, before)
                        moves += action == "OBSERVED"
                    if now - last_tick >= decision_interval and frame != last_decision_frame:
                        cpu_now = time.thread_time()
                        demand = min(1., (cpu_now - cpu_start) / (now - last_tick))
                        try:
                            loads = read_loads()
                        except InvalidCounterInterval as error:
                            loads = None
                            action, reason = "SKIP", str(error)
                        latest_loads = loads
                        if controller and loads is not None and owner not in loads:
                            action, reason = "SKIP", "Worker CPU utilization unavailable"
                        elif controller and loads is not None:
                            readings = {cpu: CoreTelemetry(temps[ch], loads.get(cpu), None)
                                        for cpu, ch in candidates.items()}
                            plan, reason = controller.decide(now - start, readings, owner, demand, hardware)
                            handoff_us = controller.last_handoff_us
                            decision_to_placement_us = controller.last_decision_to_placement_us
                            action = "MOVE" if plan.approved else "HOLD"
                            moves += bool(plan.approved)
                            owner = hardware.running_cpu()
                        if hints and not action and loads is not None:
                            action, reason = hints.decide(now, hardware.running_cpu(), temps,
                                                          last_decision_frame[0], now - last_tick, loads)
                        last_tick, cpu_start, last_decision_frame = now, cpu_now, frame
                    if speed_guard and optimized and (quarter < 3 or burst + 1 < bursts):
                        release_reason = None
                        if max(temps) >= release_temperature:
                            release_reason = f"Chip peak reached {release_temperature:g} C fallback threshold"
                        elif quarter == 3:
                            rate = BLOCKS_PER_BURST / (now - burst_start)
                            slow_bursts = slow_bursts + 1 if rate < minimum_rate else 0
                            if slow_bursts >= 2:
                                release_reason = f"Two bursts below {minimum_rate:.0f} hash blocks/s"
                        if release_reason:
                            affinity_action()
                            fallback_at_s = now - start
                            optimized = None
                            action, reason = "RELEASE", release_reason
                    if (optimized and quarter == 3 and burst + 1 < bursts
                            and temps != last_optimized_temperatures):
                        last_optimized_temperatures = temps
                        # This uses the counters sampled at the same cadence in all arms.
                        if latest_loads is not None and now - last_tick <= 1.2:
                            action, reason = optimized.decide(now - start, owner, temps, latest_loads, hardware)
                            handoff_us = optimized.last_handoff_us
                            decision_to_placement_us = optimized.last_decision_to_placement_us
                            moves += action == "MOVE"
                            owner = hardware.running_cpu()
                    samples.append(dict(elapsed_s=round(now - start, 4), sensor_frame=frame_id, cpu_before=before,
                                        cpu_after=hardware.running_cpu(), action=action, reason=reason,
                                        handoff_us=handoff_us, decision_to_placement_us=decision_to_placement_us,
                                        package_watts=telemetry.package_watts,
                                        **{f"channel_{i}_C": t for i, t in enumerate(temps)},
                                        **{f"channel_{i}_clock_MHz": (round(mhz, 1) if mhz is not None else None)
                                           for i, mhz in enumerate(telemetry.clock_mhz)}))
                if pause_seconds and burst + 1 < bursts:
                    time.sleep(pause_seconds)
    duration = time.perf_counter() - start
    peak = max(max(row[f"channel_{i}_C"] for i in range(count)) for row in samples)
    return dict(start_peak_C=initial_peak, **{f"start_channel_{i}_C": t for i, t in enumerate(initial_temperatures)},
                peak_C=peak, elapsed_s=round(duration, 5), moves=moves, initial_cpu=initial_cpu,
                fallback_at_s=fallback_at_s,
                bytes_hashed=bursts * BLOCKS_PER_BURST * len(CHUNK), sha256=digest.hexdigest()), samples


def run(args):
    hardware = WindowsHardware()
    if args.require_ac:
        check_power(hardware)
    topology = hardware.processors()
    pair = select_pair(topology, args.cpus)
    cpus = tuple(p.logical for p in pair)
    mapping = core_temp_channels(topology)
    channels = tuple(mapping[p.physical] for p in pair)
    profile = args.compare_profiled or args.compare_profiled_fallback
    compare_optimized = args.compare_optimized or args.compare_guided or profile
    compare = args.compare_all_cores or compare_optimized
    rates = {} if profile else None
    all_core_channels = calibrated_cpus(hardware, topology, pair, all_cores=compare, hash_rates=rates)
    if args.require_ac:
        check_power(hardware)
    modes = ("Windows", "ThermoShift")
    if compare:
        if len(all_core_channels) <= len(cpus):
            raise ValueError("At least three calibrated physical cores are needed for this comparison.")
        modes = ("Windows", "All-core", "Optimized") if compare_optimized else ("Two-core", "All-core")
    else:
        all_core_channels = None
    hint_topology = None
    if args.cooler_core_hints:
        verified = {p.physical for p in pair}
        for first, second in verification_pairs(topology):
            physical = {first.physical, second.physical}
            targets = (first.logical, second.logical)
            if physical <= verified or not (verify_mapping(hardware, targets, None)
                                             and verify_mapping(hardware, targets[::-1], None)):
                verified.update(physical)
        hint_topology = (tuple(p for p in topology if p.physical in verified), mapping)
        print(f"Verified physical cores for hints: {sorted(verified)}", flush=True)
    args.output.mkdir(parents=True, exist_ok=False)
    profiled_channels = None
    minimum_rate = None
    if profile:
        profiled_channels = comparable_channels(all_core_channels, rates,
                                                fraction=.95 if args.compare_profiled_fallback else .97)
        with (args.output / "core-profile.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("cpu", "core_temp_channel", "sample", "hash_blocks_per_s", "selected"))
            for cpu, channel in all_core_channels.items():
                for index, rate in enumerate(rates.get(cpu, ()), 1):
                    writer.writerow((cpu, channel, index, rate, cpu in profiled_channels))
        print(f"Comparable hash throughput on {tuple(profiled_channels)}.", flush=True)
        if args.compare_profiled_fallback:
            minimum_rate = .90 * max(median(rates[cpu]) for cpu in profiled_channels)
    options = dict(hint_topology=hint_topology, guarded_handoff=args.guarded_handoff or compare,
                   all_core_channels=all_core_channels, topology=topology, guided=args.compare_guided,
                   bursts=args.bursts, pause_seconds=args.pause_seconds, require_ac=args.require_ac,
                   profiled_channels=profiled_channels, cooldown_seconds=args.cooldown_seconds,
                   match_chip=args.match_chip_start, minimum_rate=minimum_rate)
    experimental_policy = ("profiled-fallback" if args.compare_profiled_fallback else "profiled" if profile
                           else "guided" if args.compare_guided else "thermal-placement")
    orders = (modes, modes[::-1]) if args.pilot else tuple(permutations(modes))
    results = []
    with (args.output / "trials.csv").open("x", newline="", encoding="utf-8") as summary, (
        args.output / "samples.csv"
    ).open("x", newline="", encoding="utf-8") as raw, (args.output / "rejected.txt").open("x", encoding="utf-8") as rejected:
        for index in range(args.pairs):
            order = orders[index % len(orders)]
            for attempt in range(1, 4):
                group = []
                starts = []
                try:
                    for mode in order:
                        result = trial(hardware, cpus, channels, len(mapping), mode, args.hot_c,
                                       starts[0] if starts else None, additional_starts=starts[1:], **options)
                        group.append(result)
                        starts.append(tuple(result[0][f"start_channel_{i}_C"] for i in range(len(mapping))))
                except StartTemperatureMismatch as error:
                    line = f"Block {index + 1}, attempt {attempt}, {', '.join(order[:len(group)])} completed; {mode} never started. {error}"
                    print(line, flush=True)
                    print(line, file=rejected, flush=True)
                else:
                    break
            else:
                raise RuntimeError(f"Pair {index + 1} could not be started at matching temperatures.")
            for position, (mode, (metrics, samples)) in enumerate(zip(order, group), 1):
                key = dict(pair=index + 1, position=position, mode=mode)
                eligible_channels = all_core_channels if mode in ("All-core", "Optimized") else dict(zip(cpus, channels))
                if mode == "Optimized" and profiled_channels:
                    eligible_channels = profiled_channels
                row = dict(**key, **metrics, hot_c=args.hot_c, source_cpu=cpus[0], destination_cpu=cpus[1],
                           source_channel=channels[0], destination_channel=channels[1],
                           bursts=args.bursts, pause_seconds=args.pause_seconds, cooldown_seconds=args.cooldown_seconds,
                           ac_verified=args.require_ac, start_match="chip" if args.match_chip_start else "per-core",
                           minimum_hash_blocks_per_s=minimum_rate if mode == "Optimized" else None,
                           candidate_channels=" ".join(f"{cpu}={ch}" for cpu, ch in eligible_channels.items()),
                           policy=experimental_policy if mode == "Optimized" else "hints" if args.cooler_core_hints
                           else "guarded" if options["guarded_handoff"] else "direct")
                if not results:
                    trials_writer = csv.DictWriter(summary, fieldnames=row)
                    samples_writer = csv.DictWriter(raw, fieldnames=[*key, *samples[0]])
                    trials_writer.writeheader()
                    samples_writer.writeheader()
                trials_writer.writerow(row)
                samples_writer.writerows(dict(**key, **sample) for sample in samples)
                summary.flush()
                raw.flush()
                results.append(row)
                print(f"Pair {index+1} {mode}: start {metrics['start_peak_C']:.1f} C, peak {metrics['peak_C']:.1f} C, "
                      f"{metrics['elapsed_s']:.3f} s, moves {metrics['moves']}", flush=True)
    baseline_modes = modes[:-1]
    for baseline in baseline_modes:
        candidate = modes[-1]
        compared = [row for row in results if row["mode"] in (baseline, candidate)]
        delta_t, delta_time = zip(*paired_differences(compared, modes=(baseline, candidate)))
        print(f"{candidate} vs {baseline}: mean peak change {mean(delta_t):+.2f} C, "
              f"median paired runtime change {median(delta_time):+.2f}%.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the measured trial and sample CSVs.")
    parser.add_argument("--cpus", type=int, nargs=2, metavar=("SOURCE", "DESTINATION"),
                        help="Override automatic selection of two eligible same-class physical cores.")
    parser.add_argument("--hot-c", type=float, default=57)
    parser.add_argument("--pairs", type=int, default=6)
    parser.add_argument("--bursts", type=int, default=BURSTS, help="Number of 1 GiB hash bursts per trial.")
    parser.add_argument("--pause-seconds", type=float, default=BURST_PAUSE_SECONDS,
                        help="Rest between bursts, including zero for continuous hashing.")
    parser.add_argument("--cooldown-seconds", type=float, default=COOLDOWN_SECONDS,
                        help="Minimum idle time before an arm starts. Excluded from timed work.")
    parser.add_argument("--match-chip-start", action="store_true",
                        help="Match the maximum and mean starting core temperatures within 3 C.")
    parser.add_argument("--require-ac", action="store_true", help="Accept benchmark blocks only while AC is detected.")
    parser.add_argument("--pilot", action="store_true", help="Allow fewer than six blocks for exploratory three-policy comparisons.")
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument("--cooler-core-hints", action="store_true", help="Test same-class Windows hints across verified cores.")
    policy.add_argument("--guarded-handoff", action="store_true", help="Test earlier direct moves with extra destination headroom.")
    policy.add_argument("--compare-all-cores", action="store_true", help="Compare all calibrated cores with the guarded two-core policy.")
    policy.add_argument("--compare-optimized", action="store_true", help="Compare Windows, the current all-core policy and thermal placement.")
    policy.add_argument("--compare-guided", action="store_true", help="Compare Windows, the current all-core policy and adaptive Windows hints.")
    policy.add_argument("--compare-profiled", action="store_true",
                        help="Compare Windows, current all-core and thermal placement restricted to measured comparable throughput.")
    policy.add_argument("--compare-profiled-fallback", action="store_true",
                        help="Compare Windows and all-core with profiled placement that releases affinity if throughput drops.")
    args = parser.parse_args()
    if args.pairs < 2 or args.pairs % 2:
        parser.error("Choose a positive even number of pairs for balanced run order.")
    if (args.compare_optimized or args.compare_guided or args.compare_profiled or args.compare_profiled_fallback
            ) and args.pairs % 6 and not args.pilot:
        parser.error("Choose a multiple of six to balance the order of all three modes.")
    if not 0 < args.hot_c <= 70:
        parser.error("Choose a HOT threshold greater than 0 and no more than 70 C.")
    if args.bursts < 1 or any(not math.isfinite(rest) or rest < 0
                             for rest in (args.pause_seconds, args.cooldown_seconds)):
        parser.error("Choose at least one burst and finite nonnegative rest times.")
    try:
        run(args)
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
