"""Open a small always-on-top Windows panel with live ThermalCore readings."""

import argparse
import csv
import queue
import sys
import threading
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import ttk

# Open the portable panel without importing the scheduler until a demo is requested.
if getattr(sys, "frozen", False):
    from hardware.windows import WindowsHardware, core_temp_channels
else:
    from src.hardware.windows import WindowsHardware, core_temp_channels


def latest_move(trace):
    if not trace or not trace.is_file():
        return None
    with trace.open(encoding="utf-8", newline="") as stream:
        moves = (row for row in csv.DictReader(stream)
                 if row.get("action") == "MOVE" and row.get("handoff_us"))
        return next(reversed(list(moves)), None)


def run_demo(events):
    """Own a bounded hashing worker. Only the Tk thread touches the window."""
    try:
        from examples.live_scheduler_demo import run
        from src.hardware.windows import live_migration_processors, physical_representatives
        hw = WindowsHardware()
        topology = hw.processors()
        rows = core_temp_channels(topology)
        temps, loads = hw.sample(len(rows))
        candidates = physical_representatives(live_migration_processors(topology))
        class_counts = Counter(cpu.efficiency for cpu in candidates)
        sources = [cpu for cpu in candidates if class_counts[cpu.efficiency] >= 2]
        if not sources:
            raise ValueError("The demo needs two eligible physical cores in the same supported class.")
        source = max(sources, key=lambda p: temps[rows[p.physical]])
        fallback = min(
            (cpu for cpu in candidates if cpu.efficiency == source.efficiency and cpu.physical != source.physical),
            key=lambda p: (temps[rows[p.physical]], loads[rows[p.physical]]),
        )
        result = run(hw, (source.logical, fallback.logical), 57, 30, on_sample=events.put)
        message = "" if result == 0 else "The run ended before a handoff and follow-up were both confirmed."
    except Exception as exc:
        message = str(exc)
    events.put(dict(phase="end", message=message))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Show the last confirmed move from this live scheduler CSV.")
    args = parser.parse_args()
    hardware = WindowsHardware()
    processors = hardware.processors()
    count = len(core_temp_channels(processors))

    window = tk.Tk()
    window.title("ThermalCore | Live CPU monitor")
    assets = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1] / "windows"
    window.iconbitmap(str(assets / "thermalcore.ico"))
    if getattr(sys, "frozen", False):
        window.attributes("-toolwindow", True)
    window.attributes("-topmost", True)
    window.resizable(False, False)
    panel = ttk.Frame(window, padding=(10, 6))
    panel.pack()
    summary = ttk.Label(panel, font=("Segoe UI", 10, "bold"))
    summary.pack(anchor="w")
    table = ttk.Treeview(panel, columns=("core", "temp", "load", "clock"),
                         show="headings", height=min(count, 12), selectmode="none")
    for key, title, width in (("core", "Core #", 58), ("temp", "Temp °C", 76),
                              ("load", "Load %", 66), ("clock", "GHz", 64)):
        table.heading(key, text=title)
        table.column(key, width=width, anchor="center", stretch=False)
    table.pack(pady=4)
    for i in range(count):
        table.insert("", "end", iid=str(i), values=(i, "—", "—", "—"))
    table.tag_configure("peak", foreground="#993600", background="#fff0df")
    table.tag_configure("source", foreground="#863900", background="#ffdfb5")
    table.tag_configure("destination", foreground="#005c58", background="#bcebe2")
    status = ttk.Label(panel)
    status.pack(anchor="w")
    event = ttk.Label(panel)
    if args.csv:
        event.pack(anchor="w")
        event.configure(text="Waiting for a confirmed handoff")

    events = queue.SimpleQueue()
    roles = {}
    demo_panel = ttk.Frame(window, padding=(9, 10, 13, 10))
    stage = ttk.Label(demo_panel, foreground="#526273")
    title = ttk.Label(demo_panel, font=("Segoe UI", 13, "bold"), wraplength=235)
    readings = [ttk.Label(demo_panel, font=("Segoe UI", 10, "bold"), foreground=color)
                for color in ("#863900", "#005c58")]
    detail = ttk.Label(demo_panel, wraplength=225)
    handoff = ttk.Label(demo_panel, foreground="#435261", wraplength=225)
    for widget in (stage, title, *readings, detail, handoff):
        widget.pack(anchor="w", pady=(0, 7))

    def start_demo():
        roles.clear()
        button.configure(state="disabled")
        panel.pack_configure(side="left", anchor="n")
        demo_panel.pack(side="left", anchor="n")
        stage.configure(text="Live SHA-256 demo · 57 °C trigger")
        title.configure(text="Checking the core sensors")
        for widget in (*readings, detail, handoff):
            widget.configure(text="")
        threading.Thread(target=run_demo, args=(events,), daemon=True).start()
        window.after(75, read_events)

    def read_events():
        try:
            while True:
                sample = events.get_nowait()
                phase = sample["phase"]
                if phase == "end":
                    if sample["message"]:
                        stage.configure(text="Demo ended")
                        detail.configure(text=sample["message"])
                    else:
                        handoff.configure(text=handoff.cget("text") + "   ·   Demo complete")
                    button.configure(text="Run again", state="normal")
                    return
                source, dest, owner = sample["source"], sample["destination"], sample["owner"]
                a, b = sample["source_row"], sample["destination_row"]
                roles.clear()
                roles[a] = "source"
                if owner == dest:
                    roles[b] = "destination"
                for i in range(count):
                    table.item(str(i), tags=(roles[i],) if i in roles else ())
                for label, cpu, row, temp in zip(readings, (source, dest), (a, b), sample["temps"]):
                    label.configure(text=f"CPU {cpu}  /  row #{row}     {temp:.1f} °C")
                thread = f"Thread {sample['tid']}"
                if phase == "probe":
                    heading = "Sensor calibration · testing row mapping"
                    headline = f"Testing CPU {owner}"
                    note = f"{thread} is hashing on CPU {owner} during calibration."
                elif phase == "move":
                    heading = "Windows-confirmed handoff"
                    headline = f"CPU {source} → CPU {dest}"
                    note = f"{thread} moved to the teal row."
                    handoff.configure(text=f"CPU {source} → CPU {dest} in {sample['handoff_us']:.1f} µs")
                elif phase == "feedback":
                    heading = f"Next sample · +{sample['delay']:.2f} s"
                    headline = f"Worker stays on CPU {owner}"
                    note = f"The same thread ({sample['tid']}) continued hashing."
                else:
                    heading = "Live scheduling · 57 °C trigger"
                    headline = f"Hashing on CPU {owner}"
                    note = sample.get("reason", f"{thread} is running on the orange row.")
                stage.configure(text=heading)
                title.configure(text=headline)
                detail.configure(text=note)
        except queue.Empty:
            window.after(75, read_events)

    button = ttk.Button(panel, text="Run handoff demo", command=start_demo)
    button.pack(anchor="w", pady=(5, 0))

    def refresh():
        try:
            sample = hardware.sample_telemetry(count)
            peak = max(sample.temperatures)
            summary.configure(text=f"Peak {peak:.1f} °C" + (
                f"   ·   Package {sample.package_watts:.1f} W" if sample.package_watts is not None else ""))
            for i, (temp, load, mhz) in enumerate(zip(sample.temperatures, sample.loads, sample.clock_mhz)):
                table.item(str(i), values=(i, f"{temp:.1f}", load, f"{mhz / 1000:.2f}" if mhz else "—"),
                           tags=(roles[i],) if i in roles else ("peak",) if temp == peak and not roles else ())
            status.configure(text=f"{count} physical cores   ·   {len(processors)} logical CPUs")
        except (ValueError, OSError, RuntimeError):
            summary.configure(text="Live readings unavailable")
            status.configure(text="Waiting for ThermalCore")
            for i in range(count):
                table.item(str(i), values=(i, "—", "—", "—"), tags=())
        if args.csv:
            try:
                move = latest_move(args.csv)
                if move:
                    event.configure(text=f"Last handoff   CPU {move['owner_before']} → CPU {move['observed_after']}")
            except (OSError, csv.Error):
                pass
        window.after(1000, refresh)

    refresh()
    window.update_idletasks()
    window.geometry("+12+12")
    window.mainloop()


if __name__ == "__main__":
    main()
