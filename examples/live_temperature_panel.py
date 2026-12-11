"""Open a small always-on-top Windows panel with live Core Temp readings."""

import argparse
import csv
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

# The portable monitor bundles the hardware package without the simulator.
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
    status = ttk.Label(panel)
    status.pack(anchor="w")
    event = ttk.Label(panel)
    if args.csv:
        event.pack(anchor="w")
        event.configure(text="Waiting for a confirmed handoff")

    def refresh():
        try:
            sample = hardware.sample_telemetry(count)
            peak = max(sample.temperatures)
            summary.configure(text=f"Peak {peak:.1f} °C" + (
                f"   ·   Package {sample.package_watts:.1f} W" if sample.package_watts is not None else ""))
            for i, (temp, load, mhz) in enumerate(zip(sample.temperatures, sample.loads, sample.clock_mhz)):
                table.item(str(i), values=(i, f"{temp:.1f}", load, f"{mhz / 1000:.2f}" if mhz else "—"),
                           tags=("peak",) if temp == peak else ())
            status.configure(text=f"{count} physical cores   ·   {len(processors)} logical CPUs")
        except (ValueError, OSError, RuntimeError):
            summary.configure(text="Live readings unavailable")
            status.configure(text="Waiting for Core Temp")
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
