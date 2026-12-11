"""Summarize equal-work benchmark pairs and score timestamped live forecasts."""

import argparse
import csv
import math
from pathlib import Path
from statistics import mean, median


def number(row, key):
    value = float(row[key])
    if not math.isfinite(value):
        raise ValueError(f"Invalid {key} in CSV.")
    return value


def comparison_modes(rows):
    if any(row["mode"] in ("Two-core", "All-core") for row in rows):
        return "Two-core", "All-core"
    return "Windows", "ThermoShift"


def matched_pairs(rows, *, modes=None):
    baseline, candidate = comparison_modes(rows) if modes is None else modes
    pairs = {}
    for row in rows:
        group = pairs.setdefault(row["pair"], {})
        mode = row["mode"]
        if mode not in (baseline, candidate) or mode in group:
            raise ValueError(f"Expected exactly one {baseline} and one {candidate} arm per pair.")
        group[mode] = row
    for group in pairs.values():
        if len(group) != 2:
            raise ValueError("Incomplete benchmark pair.")
        win, shift = group[baseline], group[candidate]
        if (not win["sha256"] or win["sha256"] != shift["sha256"]
                or int(win["bytes_hashed"]) != int(shift["bytes_hashed"]) or int(win["bytes_hashed"]) <= 0):
            raise ValueError("Work differed within a pair or is missing.")
        if min(number(row, "elapsed_s") for row in (win, shift)) <= 0:
            raise ValueError("Trial duration must be positive.")
        yield win, shift


def paired_differences(results, *, modes=None):
    return [(number(s, "peak_C") - number(w, "peak_C"),
             100 * (number(s, "elapsed_s") / number(w, "elapsed_s") - 1)) for w, s in matched_pairs(results, modes=modes)]


def trial_report(rows, *, modes=None):
    modes = comparison_modes(rows) if modes is None else modes
    differences = paired_differences(rows, modes=modes)
    peaks, runtimes = zip(*differences)
    cooler = sum(t < 0 for t in peaks)
    tied = peaks.count(0)
    print(f"{len(peaks)} equal-work pairs | cooler/tied/hotter {cooler}/{tied}/{len(peaks)-cooler-tied}")
    print(f"Paired peak change: mean {mean(peaks):+.2f} C, median {median(peaks):+.2f} C, "
          f"range [{min(peaks):+.2f}, {max(peaks):+.2f}] C")
    if all(row.get("start_peak_C") not in (None, "") for row in rows):
        starts = [number(candidate, "start_peak_C") - number(baseline, "start_peak_C")
                  for baseline, candidate in matched_pairs(rows, modes=modes)]
        print(f"Mean starting peak change: {mean(starts):+.2f} C; "
              f"mean change in rise above start: {mean(peak - start for peak, start in zip(peaks, starts)):+.2f} C")
    print(f"Paired runtime change: median {median(runtimes):+.2f}%, "
          f"range [{min(runtimes):+.2f}, {max(runtimes):+.2f}]%")
    both = sum(t < 0 and r <= 0 for t, r in differences)
    print(f"Lower peak with equal or faster runtime: {both}/{len(peaks)} pairs")
    for mode in modes:
        arm = [row for row in rows if row["mode"] == mode]
        duration = sum(number(row, "elapsed_s") for row in arm)
        gib = sum(int(row["bytes_hashed"]) for row in arm) / 2**30
        print(f"{mode}: mean peak {mean(number(r, 'peak_C') for r in arm):.2f} C, "
              f"mean runtime {duration/len(arm):.3f} s, aggregate throughput {gib/duration:.3f} GiB/s")
        if mode != "Windows":
            counts = [int(row["moves"]) for row in arm]
            if min(counts) < 0:
                raise ValueError("Move counts must be nonnegative.")
            print(f"Recorded placements: {sum(counts)} over {duration:.3f} s = {60*sum(counts)/duration:.2f}/min; "
                  f"{counts.count(0)}/{len(arm)} trials with zero placements (hint trials count observed arrivals).")
            fallbacks = [number(row, "fallback_at_s") for row in arm if row.get("fallback_at_s") not in (None, "")]
            if fallbacks:
                print(f"Windows affinity fallback in {len(fallbacks)}/{len(arm)} trials "
                      f"({fallbacks.count(0)} started unpinned).")


def sample_report(trials, samples):
    groups = {}
    for row in samples:
        groups.setdefault((row["pair"], row["mode"]), []).append(row)
    if groups.keys() != {(row["pair"], row["mode"]) for row in trials}:
        raise ValueError("Sample and trial pairs must match.")
    handoffs, decisions = [], []
    energies = {row["mode"]: [] for row in trials}
    exposure = {mode: 0.0 for mode in energies}
    hottest_averages = {mode: [] for mode in energies}
    counts = dict.fromkeys(("MOVE", "HOLD", "SKIP", "HINT", "OBSERVED", "EXPIRED"), 0)
    for trial in trials:
        mode = trial["mode"]
        arm = groups[trial["pair"], mode]
        times = [number(row, "elapsed_s") for row in arm]
        if times[0] < 0 or times[-1] > number(trial, "elapsed_s") + .0001 or any(
                b <= a for a, b in zip(times, times[1:])):
            raise ValueError("Invalid sample timestamps for trial.")
        channels = [key for key in arm[0] if key.startswith("channel_") and key.endswith("_C")]
        if len(arm) >= 2 and channels:
            hottest = [max(number(row, channel) for channel in channels) for row in arm]
            integral = sum((b-a)*(p+q)/2 for a, b, p, q in zip(times, times[1:], hottest, hottest[1:]))
            hottest_averages[mode].append(integral / (times[-1] - times[0]))
        if mode != "Windows":
            placements = sum(row["action"] in ("MOVE", "OBSERVED") for row in arm)
            if placements != int(trial["moves"]):
                raise ValueError("Sample and trial placement counts disagree.")
            for row in arm:
                action = row["action"]
                if action in counts:
                    counts[action] += 1
                if action == "MOVE":
                    if row.get("handoff_us"):
                        handoffs.append(number(row, "handoff_us"))
                    if row.get("decision_to_placement_us"):
                        decisions.append(number(row, "decision_to_placement_us"))
        if len(arm) >= 2 and all(row.get("package_watts") for row in arm):
            watts = [number(row, "package_watts") for row in arm]
            if min(watts) < 0:
                raise ValueError("Negative package power.")
            joules = sum((b-a)*(p+q)/2 for a, b, p, q in zip(times, times[1:], watts, watts[1:]))
            energies[mode].append(joules)
            exposure[mode] += times[-1] - times[0]
    print(f"Recorded checkpoints: {counts['MOVE']} MOVE, {counts['HOLD']} HOLD, {counts['SKIP']} SKIP")
    if counts["HINT"]:
        print(f"Windows hints: {counts['HINT']} issued, {counts['OBSERVED']} observed, {counts['EXPIRED']} expired")
    for label, values in (("Handoff", handoffs), ("Decision to placement", decisions)):
        if values:
            print(f"{label}: median {median(values):.1f} us, range [{min(values):.1f}, {max(values):.1f}] us, n={len(values)}")
    for mode, energy in energies.items():
        arm = [row for row in trials if row["mode"] == mode]
        if len(hottest_averages[mode]) == len(arm):
            print(f"{mode}: mean time-weighted hottest core {mean(hottest_averages[mode]):.2f} C")
        if len(energy) == len(arm):
            duration = sum(number(row, "elapsed_s") for row in arm)
            print(f"{mode} package energy, first to last sample: mean {mean(energy):.2f} J/trial "
                  f"({100*exposure[mode]/duration:.1f}% of arm time covered, trapezoidal estimate)")
        else:
            print(f"{mode}: complete power readings in {len(energy)}/{len(arm)} trials; energy comparison unavailable.")


def live_report(rows):
    times = [number(row, "elapsed_s") for row in rows]
    if times[0] < 0 or times[-1] <= 0 or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("Expected increasing elapsed seconds from one run.")
    if any(row["action"] not in ("HOLD", "MOVE") for row in rows):
        raise ValueError("Expected live HOLD or MOVE decisions.")
    moves = [i for i, row in enumerate(rows) if row["action"] == "MOVE"]
    print(f"{len(moves)} moves in {len(rows)} recorded decisions over {times[-1]:.3f} s "
          f"({len(moves)*60/times[-1]:.2f}/min through the last decision).")
    for field, label in (("handoff_us", "Affinity request to placement"),
                         ("decision_to_placement_us", "Decision start to placement")):
        values = [number(rows[i], field) for i in moves if rows[i].get(field)]
        if values:
            print(f"{label}: median {median(values):.1f} us, range [{min(values):.1f}, {max(values):.1f}], n={len(values)}")
    errors = []
    recoveries = []
    threshold_moves = 0
    for pos, i in enumerate(moves):
        row = rows[i]
        source, target = row["owner_before"], row["observed_after"]
        if source == target:
            raise ValueError("MOVE requires distinct source and observed destination.")
        # The temperatures on the next MOVE row precede that move. A later
        # sample would reflect a different placement and cannot score this one.
        end = moves[pos+1] + 1 if pos+1 < len(moves) else len(rows)
        horizon = number(row, "projection_horizon_s") if row.get("projection_horizon_s") else None
        if horizon is not None and horizon <= 0:
            raise ValueError("Forecast horizon must be positive.")
        threshold = number(row, "hot_c") if row.get("hot_c") else None
        if threshold is not None and number(row, f"cpu{source}_C") >= threshold:
            threshold_moves += 1
        else:
            threshold = None
        for j in range(i+1, end):
            age = times[j] - times[i]
            if rows[j]["owner_before"] != target:
                break
            source_field, target_field = f"cpu{source}_C", f"cpu{target}_C"
            if threshold is not None and rows[j].get(source_field) and number(rows[j], source_field) < threshold:
                recoveries.append(age)
                threshold = None
            if (horizon is not None and horizon <= age <= horizon + 1.5
                    and rows[j].get(source_field) and rows[j].get(target_field)):
                source_error = number(rows[j], source_field) - number(row, "projected_source_C")
                dest_error = number(rows[j], target_field) - number(row, "projected_destination_C")
                errors.append((source_error, dest_error))
                print(f"Move at {times[i]:.3f} s, forecast +{horizon:g} s, sample +{age:.3f} s: "
                      f"observed minus projected source {source_error:+.2f} C, destination {dest_error:+.2f} C")
                horizon = None
    if threshold_moves:
        print(f"Source first sampled below HOT before another move/end: {len(recoveries)}/{threshold_moves}"
              + (f", median among observed recoveries {median(recoveries):.3f} s" if recoveries else ""))
    print(f"Horizon observations: {len(errors)}/{len(moves)} moves")
    if errors:
        src, dst = zip(*errors)
        print(f"Mean absolute error: source {mean(map(abs, src)):.2f} C, destination {mean(map(abs, dst)):.2f} C")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="thermoshift.py stats", description=__doc__)
    parser.add_argument("csv", type=Path, help="One trial summary or live decision CSV.")
    parser.add_argument("--samples", type=Path, help="Corresponding benchmark checkpoints for latency and package energy.")
    args = parser.parse_args(argv)
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            raise ValueError("CSV contains no observations.")
        if "peak_C" in rows[0] and "pair" in rows[0]:
            if any(row["mode"] == "Optimized" for row in rows):
                if {row["mode"] for row in rows} != {"Windows", "All-core", "Optimized"}:
                    raise ValueError("Expected Windows, All-core and Optimized arms.")
                for baseline in ("Windows", "All-core"):
                    modes = (baseline, "Optimized")
                    print(f"Optimized vs {baseline}")
                    trial_report([row for row in rows if row["mode"] in modes], modes=modes)
            else:
                trial_report(rows)
            if args.samples:
                with args.samples.open(encoding="utf-8-sig", newline="") as stream:
                    sample_report(rows, csv.DictReader(stream))
        elif "owner_before" in rows[0]:
            if args.samples:
                raise ValueError("--samples applies to paired benchmark trials only.")
            live_report(rows)
        else:
            raise ValueError("Supply a trials summary or live decision trace.")
    except (OSError, csv.Error, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
