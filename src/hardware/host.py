"""Discover the logical CPU count available to a simulated workload."""

import os
import sys


def available_cpu_count():
    if hasattr(os, "sched_getaffinity"):
        try:
            return max(1, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    if sys.platform == "win32":
        from src.hardware.windows import WindowsHardware
        try:
            return max(1, sum(cpu.eligible for cpu in WindowsHardware().processors()))
        except (AttributeError, OSError, ValueError):
            pass
    count = getattr(os, "process_cpu_count", os.cpu_count)()
    return count or 1
