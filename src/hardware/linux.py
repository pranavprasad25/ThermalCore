"""Linux per-core sensors and thread placement for the live worker demo."""

import os
from contextlib import contextmanager
from pathlib import Path


def sensor_cores(eligible, sysfs=Path("/sys")):
    """Find one available logical CPU per physical core with readable Intel coretemp data."""
    by_core = {}
    for device in sorted((sysfs / "class/hwmon").glob("hwmon*")):
        name = device / "name"
        if not name.is_file() or name.read_text().strip() != "coretemp":
            continue
        labels = {p.read_text().strip(): p for p in device.glob("temp*_label")}
        packages = [int(label.split()[-1]) for label in labels if label.startswith("Package id ")]
        if len(packages) != 1:
            continue
        for label, path in labels.items():
            if label.startswith("Core "):
                key = (packages[0], int(label.split()[-1]))
                # Multiple devices claiming the same core make its identity ambiguous.
                by_core[key] = None if key in by_core else path.with_name(path.name.replace("_label", "_input"))

    chosen = {}
    for cpu in sorted(eligible):
        topology = sysfs / f"devices/system/cpu/cpu{cpu}/topology"
        try:
            key = (int((topology / "physical_package_id").read_text()), int((topology / "core_id").read_text()))
            sensor = by_core.get(key)
            if sensor is None or sensor in chosen.values() or not 0 < read_temperature(sensor) <= 125:
                continue
        except (OSError, ValueError):
            continue
        chosen[cpu] = sensor
    if len(chosen) < 2:
        raise ValueError("Linux live scheduling needs two eligible physical cores with labeled Intel coretemp sensors.")
    return chosen


def read_temperature(path):
    return int(path.read_text()) / 1000


def temperatures(sensors):
    values = {}
    for cpu, path in sensors.items():
        try:
            reading = read_temperature(path)
        except (OSError, ValueError):
            continue
        if 0 < reading <= 125:
            values[cpu] = reading
    return values


def cpu_counters(cpus, stat=Path("/proc/stat"), *, omit_invalid=False):
    counters = {}
    for line in stat.read_text().splitlines():
        fields = line.split()
        if not fields or not fields[0].startswith("cpu") or not fields[0][3:].isdigit():
            continue
        cpu = int(fields[0][3:])
        if cpu in cpus:
            # Guest time is already included in user/nice. Treat iowait as idle.
            ticks = list(map(int, fields[1:9]))
            if len(ticks) < 5:
                raise ValueError("Incomplete Linux CPU utilization counters.")
            counters[cpu] = sum(ticks), ticks[3] + ticks[4]
    if not omit_invalid and counters.keys() != set(cpus):
        raise ValueError("A selected CPU disappeared from /proc/stat.")
    return counters


def utilization(previous, current, *, omit_invalid=False):
    loads = {}
    for cpu, (total, idle) in current.items():
        if omit_invalid and cpu not in previous:
            continue
        elapsed = total - previous[cpu][0]
        idle_delta = idle - previous[cpu][1]
        if elapsed <= 0 or not 0 <= idle_delta <= elapsed:
            if omit_invalid:
                continue
            raise ValueError("Linux returned an invalid CPU utilization interval.")
        loads[cpu] = 1 - idle_delta / elapsed
    return loads


class LinuxWorker:
    def running_cpu(self):
        # Field 39 is the CPU on which this thread last executed. The comm field
        # can contain spaces and parentheses, so split after its closing delimiter.
        fields = Path("/proc/thread-self/stat").read_text().rsplit(")", 1)[1].split()
        return int(fields[39 - 3])

    def move_to(self, cpu):
        os.sched_setaffinity(0, {cpu})

    @contextmanager
    def pinned(self, cpu):
        original = os.sched_getaffinity(0)
        self.move_to(cpu)
        try:
            yield
        finally:
            os.sched_setaffinity(0, original)
