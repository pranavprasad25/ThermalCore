"""Matplotlib dashboard for actual scheduled and reference simulation runs."""

from itertools import cycle
import math
from textwrap import shorten, wrap
from typing import Optional

import matplotlib.pyplot as plt
from matplotlib.widgets import Button, Slider

from src.analysis.scheduling_metrics import SchedulingComparison, compare_scheduling
from src.scheduler import MigrationStatus
from src.simulation.multicore import MulticoreCycle, MulticoreThermoShiftSimulation


_BACKGROUND = "#0c1321"
_PANEL = "#152136"
_TEXT = "#e8edf7"
_MUTED = "#aebbd0"
_GRID = "#2b3b55"
_ACCENT = "#56dec5"
_AMBER = "#ffb767"
_RED = "#ff8189"
_CORE_COLORS = ("#66ddcc", "#87adff", "#ffb767", "#ca9cf9", "#eb91af", "#afe17c")


def _value(value: Optional[float], unit: str = "", *, signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:+.2f}{unit}" if signed else f"{value:.1f}{unit}"


class SchedulingDashboard:
    """Run or review aligned scheduled and reference ticks from real simulations."""

    def __init__(self, simulation: MulticoreThermoShiftSimulation, baseline: MulticoreThermoShiftSimulation,
                 steps: int = 12) -> None:
        if simulation is baseline or type(steps) is not int or steps <= 0:
            raise ValueError("Provide separate simulation runs and a positive tick count.")
        self.simulation = simulation
        self.baseline = baseline
        self.steps = steps
        self.selected = -1
        self.focus = None
        self.performance_view = False
        self.show_baseline = True
        self.show_history = True
        self.running = False
        self.comparison: Optional[SchedulingComparison] = None
        self.colors = dict(zip(simulation.placement.cores, cycle(_CORE_COLORS)))
        self.figure = plt.figure(figsize=(16, 9.5), facecolor=_BACKGROUND)
        grid = self.figure.add_gridspec(3, 1, height_ratios=(.55, 1.9, 1.4),
                                        left=.052, right=.968, top=.876, bottom=.14, hspace=.49)
        cards = grid[0].subgridspec(1, 6, wspace=.15)
        charts = grid[1].subgridspec(1, 2, width_ratios=(1.9, 1), wspace=.17)
        panels = grid[2].subgridspec(1, 3, wspace=.10)
        self.cards = tuple(self.figure.add_subplot(cards[index]) for index in range(6))
        self.temperature = self.figure.add_subplot(charts[0])
        self.utilization = self.figure.add_subplot(charts[1])
        self.decisions = self.figure.add_subplot(panels[0])
        self.migrations = self.figure.add_subplot(panels[1])
        self.metrics = self.figure.add_subplot(panels[2])
        self.figure.text(.052, .952, "ThermoShift", color=_TEXT, fontsize=28, fontweight="bold", va="center")
        self.figure.text(.052, .915, "Thermal scheduling simulation", color=_MUTED, fontsize=12, va="center")
        self.cycle_label = self.figure.text(.968, .946, "", color=_ACCENT, fontsize=13, ha="right", va="center")
        self.slider = Slider(self.figure.add_axes((.097, .090, .816, .02), facecolor=_PANEL),
                             "Cycle", 0, max(1, steps - 1), valinit=0, valstep=1, color=_ACCENT)
        self.slider.label.set_color(_TEXT)
        self.slider.valtext.set_color(_MUTED)
        self.slider.on_changed(self._select_from_slider)
        controls = (("Run", self.toggle_run), ("Step", self.advance), ("Reset", self.reset),
                    ("Core: all", self._switch_core), ("View: thermal", self._switch_view),
                    ("Baseline: on", self._switch_baseline), ("History: all", self._switch_history))
        self.buttons = []
        for index, (label, callback) in enumerate(controls):
            axis = self.figure.add_axes((.052 + .132 * index, .028, .119, .038))
            button = Button(axis, label, color=_PANEL, hovercolor=_GRID)
            button.label.set_color(_TEXT)
            button.label.set_fontsize(9)
            button.on_clicked(lambda _event, action=callback: action())
            self.buttons.append(button)
        self.timer = self.figure.canvas.new_timer(interval=650)
        self.timer.add_callback(self.advance)
        self.figure.canvas.mpl_connect("close_event", lambda _: self.pause())
        self.draw()

    def start(self) -> None:
        if self.selected + 1 < self.steps:
            self.running = True
            self.buttons[0].label.set_text("Pause")
            self.timer.start()
            self.figure.canvas.draw_idle()

    def pause(self) -> None:
        self.running = False
        self.buttons[0].label.set_text("Run")
        self.timer.stop()
        self.figure.canvas.draw_idle()

    def toggle_run(self) -> None:
        if self.running:
            self.pause()
        else:
            self.start()

    def advance(self) -> None:
        if self.selected + 1 < self.steps:
            self.select(self.selected + 1)
        if self.selected + 1 >= self.steps:
            self.pause()

    def reset(self) -> None:
        self.pause()
        self.simulation.reset()
        self.baseline.reset()
        self.selected = -1
        self._sync_slider(0)
        self.draw()

    def select(self, index: int) -> None:
        if type(index) is not int or not 0 <= index < self.steps:
            raise ValueError("Choose a simulation cycle within the configured range.")
        while len(self.simulation.cycles) <= index:
            self.simulation.step(scheduling=True)
        while len(self.baseline.cycles) <= index:
            self.baseline.step(scheduling=False)
        self.selected = index
        self._sync_slider(index)
        self.draw()

    def _sync_slider(self, index: int) -> None:
        self.slider.eventson = False
        try:
            self.slider.set_val(index)
        finally:
            self.slider.eventson = True

    def _select_from_slider(self, index: float) -> None:
        self.pause()
        self.select(min(int(index), self.steps - 1))

    def _switch_core(self) -> None:
        options = (None, *self.simulation.placement.cores)
        self.focus = options[(options.index(self.focus) + 1) % len(options)]
        self.buttons[3].label.set_text(f"Core: {self.focus if self.focus is not None else 'all'}")
        self.draw()

    def _switch_view(self) -> None:
        self.performance_view = not self.performance_view
        self.buttons[4].label.set_text("View: performance" if self.performance_view else "View: thermal")
        self.draw()

    def _switch_baseline(self) -> None:
        self.show_baseline = not self.show_baseline
        self.buttons[5].label.set_text(f"Baseline: {'on' if self.show_baseline else 'off'}")
        self.draw()

    def _switch_history(self) -> None:
        self.show_history = not self.show_history
        self.buttons[6].label.set_text("History: all" if self.show_history else "History: cycle")
        self.draw()

    def _style(self, axis, title: str = "", chart: bool = False) -> None:
        axis.clear()
        axis.set_facecolor(_PANEL)
        axis.set_title(title, loc="left", color=_TEXT, fontsize=12, fontweight="bold", pad=10)
        for spine in axis.spines.values():
            spine.set_color(_GRID)
        if chart:
            axis.tick_params(colors=_MUTED, labelsize=8)
            axis.grid(color=_GRID, linestyle=":", alpha=.8)
            axis.set_axisbelow(True)
        else:
            axis.set_xticks([])
            axis.set_yticks([])

    def _rows(self, axis, rows) -> None:
        position = .89
        for text, color, emphasis in rows:
            for line in wrap(text, 49) or [""]:
                if position < .06:
                    return
                axis.text(.055, position, line, transform=axis.transAxes, color=color, fontsize=9,
                          fontweight="bold" if emphasis else "normal", va="top")
                position -= .102

    def draw(self) -> None:
        self._style(self.temperature, "Utilization over time" if self.performance_view else "Measured temperature and forecast", True)
        self._style(self.utilization, "Core utilization and assignments", True)
        self._style(self.decisions, "Detection and scheduling")
        self._style(self.migrations, "Migration execution history")
        self._style(self.metrics, "Measured performance comparison")
        for axis in self.cards:
            self._style(axis)
        if self.selected < 0:
            self.comparison = None
            self.cycle_label.set_text("Ready")
            self.temperature.text(.5, .5, "Step or run to record a simulation cycle.", color=_MUTED,
                                  transform=self.temperature.transAxes, ha="center", va="center")
            self.figure.canvas.draw_idle()
            return

        cycles = self.simulation.cycles[:self.selected + 1]
        baseline = self.baseline.cycles[:self.selected + 1]
        current = cycles[-1]
        config = self.simulation.analyzer.config
        limit = self.simulation.scheduler.selector.config.max_utilization
        comparison = compare_scheduling(cycles, config, limit, baseline if self.show_baseline else None)
        self.comparison = comparison
        self.cycle_label.set_text(f"Cycle {current.snapshot.cycle:02d} / {self.steps - 1:02d}   |   {current.snapshot.time:g}–{current.end_time:g} s")
        after = comparison.after
        cards = (("CPU CORES", str(after.core_count)), ("AVG TEMPERATURE", _value(after.average_temperature, " °C")),
                 ("PEAK TEMPERATURE", _value(after.peak_temperature, " °C")), ("ESTIMATED POWER", _value(after.total_power, " W")),
                 ("MEASURED HOTSPOTS", str(after.hotspots)), ("COMPLETED MOVES", str(comparison.completed_migrations)))
        for axis, (label, value) in zip(self.cards, cards):
            axis.text(.08, .72, label, color=_MUTED, fontsize=8, fontweight="bold", transform=axis.transAxes)
            axis.text(.08, .22, value, color=_ACCENT if label == "COMPLETED MOVES" else _TEXT,
                      fontsize=22, fontweight="bold", transform=axis.transAxes)
        self._draw_timeline(cycles, baseline, config)
        self._draw_utilization(current, limit)
        self._draw_decisions(current)
        self._draw_migrations(cycles)
        self._draw_comparison(comparison)
        self.figure.canvas.draw_idle()

    def _draw_timeline(self, cycles, baseline, config) -> None:
        axis = self.temperature
        current = cycles[-1]
        times = [cycle.snapshot.time for cycle in cycles] + [current.end_time]
        first = cycles[0].snapshot
        for state in first.cores:
            core = state.core_id
            if self.focus is not None and core != self.focus:
                continue
            color = self.colors[core]
            if self.performance_view:
                loads = [cycle.utilization_after.get(core, math.nan) * 100 for cycle in cycles]
                initial = state.telemetry.utilization
                values = [initial * 100 if initial is not None else math.nan, *loads]
            else:
                initial = state.telemetry.temperature
                values = [initial, *(cycle.temperature_after.get(core, math.nan) for cycle in cycles)]
            axis.plot(times, values, color=color, linewidth=2, marker="o", markersize=3, label=f"Core {core}",
                      drawstyle="steps-pre" if self.performance_view else "default")
            if not self.performance_view:
                detected = [cycle for cycle in cycles if any(item.core_id == core and item.is_hot_core for item in cycle.detection.cores)]
                if detected:
                    y = [next(item.telemetry.temperature for item in tick.snapshot.cores if item.core_id == core) for tick in detected]
                    axis.scatter([tick.snapshot.time for tick in detected], y, s=20, facecolor="none", edgecolor=_RED, zorder=5)
                for item in current.snapshot.cores:
                    if item.core_id != core or item.thermal is None or item.thermal.prediction is None:
                        continue
                    forecasts = [point for point in item.thermal.prediction.forecasts if point.temperature is not None]
                    if forecasts:
                        axis.plot([current.snapshot.time, *(current.snapshot.time + point.horizon for point in forecasts)],
                                  [item.telemetry.temperature, *(point.temperature for point in forecasts)],
                                  linestyle="--", linewidth=1.3, alpha=.65, color=color)
        if self.show_baseline and baseline:
            initial = baseline[0].snapshot.cores
            core_ids = {self.focus} if self.focus is not None else {core.core_id for core in initial}
            if self.performance_view:
                start = max((core.telemetry.utilization * 100 for core in initial
                             if core.core_id in core_ids and core.telemetry.utilization is not None), default=math.nan)
                peaks = [max((value * 100 for core, value in tick.utilization_after.items() if core in core_ids),
                             default=math.nan) for tick in baseline]
            else:
                start = max((core.telemetry.temperature for core in initial
                             if core.core_id in core_ids and core.telemetry.temperature is not None), default=math.nan)
                peaks = [max((value for core, value in tick.temperature_after.items() if core in core_ids),
                             default=math.nan) for tick in baseline]
            axis.plot(times, [start, *peaks], linestyle=":", color=_TEXT, linewidth=1.5, label="Baseline peak",
                      drawstyle="steps-pre" if self.performance_view else "default")
        if not self.performance_view:
            for label, boundary, color in (("WARM", config.warm_temperature, _MUTED), ("HOT", config.warning_temperature, _AMBER),
                                           ("CRITICAL", config.sustained_high_temperature, _RED), ("SEVERE above", config.critical_temperature, _RED)):
                axis.axhline(boundary, linestyle=":", color=color, alpha=.42, linewidth=.9)
                axis.text(.99, boundary, f"{label} {boundary:g}°", transform=axis.get_yaxis_transform(),
                          ha="right", va="bottom", color=color, fontsize=7)
        else:
            axis.set_ylim(0, 105)
        xlabel = "Simulation time (s)" if self.performance_view else "Simulation time (s)   ·   Dashed: forecast   ·   Ring: flagged core"
        axis.set_xlabel(xlabel, color=_MUTED, fontsize=9)
        axis.set_ylabel("CPU utilization (%)" if self.performance_view else "Temperature (°C)", color=_MUTED, fontsize=9)
        if self.focus is not None or len(first.cores) <= 8:
            axis.legend(loc="upper left", ncols=3, fontsize=8, facecolor=_PANEL,
                        edgecolor=_GRID, labelcolor=_TEXT).set_zorder(8)

    def _draw_utilization(self, current: MulticoreCycle, limit: float) -> None:
        axis = self.utilization
        labels = []
        states = current.snapshot.cores
        if self.focus is not None:
            states = [state for state in states if state.core_id == self.focus]
        elif len(states) > 8:
            states = sorted(states, key=lambda state: current.utilization_after.get(state.core_id, 0), reverse=True)[:8]
            axis.set_title("Eight busiest cores", loc="left", color=_TEXT, fontweight="bold", fontsize=12)
        for index, state in enumerate(states):
            core = state.core_id
            before = state.telemetry.utilization
            after = current.utilization_after.get(core)
            if before is not None:
                axis.barh(index - .14, before * 100, height=.25, color=_GRID)
            if after is not None:
                axis.barh(index + .14, after * 100, height=.25, color=self.colors[core])
            power = current.estimated_power_after.get(core)
            tasks = len(current.assignments_after.get(core, ()))
            labels.append(f"Core {core}")
            axis.text(103, index, f"{tasks} {'job' if tasks == 1 else 'jobs'}  ·  {_value(power, ' W')}",
                      color=_MUTED, fontsize=7.5, va="center")
        axis.set_yticks(range(len(labels)), labels)
        axis.invert_yaxis()
        axis.set_xlim(0, 132)
        axis.set_xticks(range(0, 101, 20))
        axis.set_xlabel("CPU utilization (%)   ·   Dark: before   ·   Color: after", color=_MUTED, fontsize=8.5)
        axis.axvline(limit * 100, color=_AMBER, linestyle=":", linewidth=1)
        axis.text(limit * 100, .99, "Limit", transform=axis.get_xaxis_transform(), color=_AMBER,
                  fontsize=7.5, ha="right", va="top")

    def _draw_decisions(self, current: MulticoreCycle) -> None:
        counts = current.detection.status_counts
        by_name = {state.name: count for state, count in counts.items() if state is not None}
        rows = [(f"{by_name['WARNING']} warning  ·  {by_name['HOT']} hot  ·  {by_name['CRITICAL']} critical", _AMBER, True)]
        detected = [item for item in current.detection.cores if (item.is_hot_core or self.focus is not None)
                    and (self.focus is None or item.core_id == self.focus)]
        for item in detected[:2]:
            rank = f"Priority {item.priority}  ·  " if item.priority is not None else ""
            category = item.status.name if item.status is not None else "Unavailable"
            rows.append((f"{rank}Core {item.core_id}  {category}", _TEXT, True))
            rows.append((shorten(". ".join(item.reasons), width=76), _MUTED, False))
        if self.focus is not None:
            jobs = ", ".join(current.assignments_after.get(self.focus, ())) or "None"
            utilization = current.utilization_after.get(self.focus)
            limit = self.simulation.scheduler.selector.config.max_utilization
            spare = max(0.0, limit - utilization) * 100 if utilization is not None else None
            detail = next((core for core in current.snapshot.cores if core.core_id == self.focus), None)
            trend = detail.thermal.reading.trend.value if detail and detail.thermal is not None else "UNAVAILABLE"
            rows.extend([(f"Workloads: {jobs}", _TEXT, False), (f"Spare capacity {_value(spare, ' pp')}  ·  {trend}", _MUTED, False)])
        plan = current.plan
        if plan is not None:
            decision = plan.system_status.value.replace("_", " ").capitalize()
            rows.insert(0, (f"At {current.snapshot.time:g} s  ·  {decision}", _TEXT, True))
            for move in plan.approved[:2]:
                item = move.assessment
                rows.append((f"Approved #{move.priority}  {item.workload.workload_id}  {item.source_core} → {item.destination_core}", _ACCENT, True))
                rows.append((f"Benefit {item.score:.2f}  ·  Suitability {item.destination.suitability_score:.2f}", _MUTED, False))
            rejected = plan.rejected
            if rejected:
                item = rejected[0]
                rows.append((f"{item.decision.name}  {item.workload.workload_id}", _TEXT, True))
                rows.append((shorten(item.reasons[0], width=80), _MUTED, False))
            if not plan.evaluations:
                rows.append(("No workload evaluated this cycle", _MUTED, False))
        self._rows(self.decisions, rows)

    def _draw_migrations(self, cycles) -> None:
        selected = cycles if self.show_history else cycles[-1:]
        records = [record for tick in selected for record in tick.migrations]
        if self.focus is not None:
            records = [record for record in records if self.focus in (record.planned.assessment.source_core,
                       record.planned.assessment.destination_core)]
        rows = []
        for record in records[-3:][::-1]:
            item = record.planned.assessment
            workload = item.workload.workload_id if item.workload is not None else "Unknown workload"
            rows.append((f"{workload}   Core {item.source_core} → Core {item.destination_core}", _TEXT, True))
            status = record.status
            color = _ACCENT if status is MigrationStatus.COMPLETED else _RED
            rows.append((f"{status.name}   ·   t={record.phases[-1].time:g}s   ·   {record.overhead_seconds:.3f}s overhead", color, False))
            if record.reason:
                rows.append((shorten(record.reason, width=76), _MUTED, False))
            elif record.temperatures_after is not None:
                before = record.temperatures_before.get(item.source_core)
                after = record.temperatures_after.get(item.source_core)
                rows.append((f"Source measured {_value(before, ' °C')} → {_value(after, ' °C')}", _MUTED, False))
        self._rows(self.migrations, rows or [("No migrations recorded in this view", _MUTED, False)])

    def _draw_comparison(self, report: SchedulingComparison) -> None:
        before, after, baseline = report.before, report.after, report.baseline
        rows = [("Selected tick  ·  before → after", _TEXT, True),
                (f"Peak temperature  {_value(before.peak_temperature, '°')} → {_value(after.peak_temperature, '°')}", _MUTED, False),
                (f"Peak utilization  {_value(before.peak_utilization * 100 if before.peak_utilization is not None else None, '%')} → "
                 f"{_value(after.peak_utilization * 100 if after.peak_utilization is not None else None, '%')}", _MUTED, False)]
        if baseline is not None:
            rows.append(("Compared with matched baseline", _TEXT, True))
            if self.performance_view:
                dispersion = report.utilization_imbalance_reduction
                capacity = report.capacity_change
                rows.extend([(f"Utilization SD reduction  {_value(dispersion * 100 if dispersion is not None else None, ' pp', signed=True)}", _ACCENT, False),
                             (f"Spare capacity change  {_value(capacity, ' cores', signed=True)}", _MUTED, False),
                             (f"Power  {_value(report.power_change, ' W', signed=True)}   ·   Energy  {_value(report.energy_change, ' J', signed=True)}", _MUTED, False),
                             (f"Overhead  {report.overhead_seconds:.3f}s  ·  {report.overhead_core_seconds:.3f} core-s", _MUTED, False)])
            else:
                rows.extend([(f"Peak reduction  {_value(report.peak_reduction, ' °C', signed=True)}", _ACCENT, False),
                             (f"Average change  {_value(report.average_temperature_change, ' °C', signed=True)}", _MUTED, False),
                             (f"Thermal SD reduction  {_value(report.thermal_imbalance_reduction, ' °C', signed=True)}", _MUTED, False),
                             (f"Hotspot reduction  {report.hotspot_reduction}   ·   Efficiency  {_value(report.migration_efficiency, ' °C/s')}", _MUTED, False)])
        self._rows(self.metrics, rows)
