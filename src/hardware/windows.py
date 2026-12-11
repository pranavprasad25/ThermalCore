"""Single-processor-group Windows topology, thread affinity and Core Temp readings."""

import ctypes as ct
import math
import struct
import sys
from contextlib import contextmanager
from ctypes import wintypes as wt
from dataclasses import dataclass


# LoadLibraryExW flag for DLLs shipped with Windows.
_LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800


@dataclass(frozen=True)
class Processor:
    logical: int
    physical: int
    efficiency: int
    eligible: bool
    parked: bool


def core_temp_channels(processors):
    """Propose Core Temp ordinals in Windows logical CPU order, grouping SMT siblings."""
    physical = dict.fromkeys(p.physical for p in sorted(processors, key=lambda p: p.logical))
    return {core: channel for channel, core in enumerate(physical)}


def physical_representatives(processors, preferred=()):
    """Choose one eligible logical execution lane for each physical core."""
    representatives = {p.physical: p for p in preferred}
    for cpu in sorted(processors, key=lambda p: (-p.efficiency, p.parked, p.logical)):
        if cpu.eligible:
            representatives.setdefault(cpu.physical, cpu)
    return tuple(representatives.values())


def live_migration_processors(processors):
    """Leave the highest tier out of automatic scheduling on three-tier systems."""
    processors = tuple(processors)
    classes = {cpu.efficiency for cpu in processors}
    if len(classes) < 3:
        return processors
    highest = max(classes)
    return tuple(cpu for cpu in processors if cpu.efficiency != highest)


class _CounterValue(ct.Structure):
    _fields_ = [("status", ct.c_uint32), ("value", ct.c_double)]


class InvalidCounterInterval(OSError):
    """Windows could not compute a rate for this individual sampling interval."""


@contextmanager
def logical_cpu_loads(cpus, *, omit_invalid=False):
    """Yield a reader of interval utilization on each worker-eligible execution lane."""
    pdh = ct.WinDLL("pdh.dll", winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
    handle = wt.HANDLE
    signatures = {
        "PdhOpenQueryW": [wt.LPCWSTR, ct.c_size_t, ct.POINTER(handle)],
        "PdhAddEnglishCounterW": [handle, wt.LPCWSTR, ct.c_size_t, ct.POINTER(handle)],
        "PdhCollectQueryData": [handle],
        "PdhGetFormattedCounterValue": [handle, wt.DWORD, ct.c_void_p, ct.POINTER(_CounterValue)],
        "PdhCloseQuery": [handle],
    }
    for name, args in signatures.items():
        getattr(pdh, name).argtypes = args

    def check(status):
        if status:
            raise OSError(f"Windows CPU performance counter error 0x{status & 0xffffffff:08x}")

    query = handle()
    check(pdh.PdhOpenQueryW(None, 0, ct.byref(query)))
    try:
        counters = {}
        for cpu in cpus:
            counter = handle()
            path = rf"\Processor({cpu})\% Processor Time"
            check(pdh.PdhAddEnglishCounterW(query, path, 0, ct.byref(counter)))
            counters[cpu] = counter
        check(pdh.PdhCollectQueryData(query))

        def read():
            check(pdh.PdhCollectQueryData(query))
            loads = {}
            for cpu, counter in counters.items():
                value = _CounterValue()
                status = pdh.PdhGetFormattedCounterValue(counter, 0x200, None, ct.byref(value))
                if (status & 0xffffffff) in (0x800007D6, 0x800007D7, 0x800007D8):
                    if omit_invalid:
                        continue
                    raise InvalidCounterInterval(f"Invalid Windows rate interval for CPU {cpu}.")
                check(status)
                if value.status not in (0, 1) or not 0 <= value.value <= 100:
                    if omit_invalid:
                        continue
                    raise ValueError(f"Invalid Windows utilization sample for CPU {cpu}.")
                loads[cpu] = value.value / 100
            return loads

        yield read
    finally:
        pdh.PdhCloseQuery(query)


def select_pair(processors, requested=None, *, same_class=True):
    eligible = {p.logical: p for p in processors if p.eligible}
    if requested is not None:
        if any(cpu not in eligible for cpu in requested):
            raise ValueError("Choose logical CPUs available to this process.")
        a, b = (eligible[cpu] for cpu in requested)
        if a.physical == b.physical:
            raise ValueError("Choose two distinct physical cores.")
        if same_class and a.efficiency != b.efficiency:
            raise ValueError("Choose two distinct physical cores of the same efficiency class.")
        return a, b
    ordered = sorted(eligible.values(), key=lambda p: (-p.efficiency, p.parked, p.logical))
    for a in ordered:
        for b in ordered:
            if (not same_class or b.efficiency == a.efficiency) and b.physical != a.physical:
                return a, b
    raise ValueError("Two available physical cores" + (" of the same class" if same_class else "") + " are required.")


class CoreTempData(ct.LittleEndianStructure):
    """Published CoreTempMappingObjectEx layout through uiStructVersion."""

    _pack_ = 4
    _fields_ = [
        ("loads", ct.c_uint32 * 256), ("tj_max", ct.c_uint32 * 128),
        ("cores", ct.c_uint32), ("sockets", ct.c_uint32), ("temps", ct.c_float * 256),
        ("vid", ct.c_float), ("speed", ct.c_float), ("fsb", ct.c_float),
        ("multiplier", ct.c_float), ("cpu_name", ct.c_char * 100),
        ("fahrenheit", ct.c_uint8), ("delta", ct.c_uint8), ("tdp", ct.c_uint8),
        ("power", ct.c_uint8), ("version", ct.c_uint32),
    ]

    def readings(self, core_count):
        if self.version < 2 or self.sockets != 1 or not 2 <= self.cores <= 256 or self.cores != core_count:
            raise ValueError("Core Temp must report one socket and match the Windows physical-core count.")
        if self.delta:
            raise ValueError("Turn off 'Show delta to Tj. Max' in Core Temp to read absolute temperatures.")
        temps = tuple(self.temps[:core_count])
        if self.fahrenheit:
            temps = tuple((value - 32) / 1.8 for value in temps)
        loads = tuple(self.loads[:core_count])
        if any(not math.isfinite(t) or not 0 < t <= 125 for t in temps) or any(load > 100 for load in loads):
            raise ValueError("Core Temp returned an unavailable or invalid core reading.")
        return temps, loads


@dataclass(frozen=True)
class CoreTempTelemetry:
    temperatures: tuple
    loads: tuple
    clock_mhz: tuple
    package_watts: float | None


class CoreTempExtendedData(CoreTempData):
    _fields_ = [
        ("socket_tdp", ct.c_uint32 * 128),
        ("socket_power", ct.c_float * 128),
        ("core_multipliers", ct.c_float * 256),
    ]

    def telemetry(self, core_count):
        temperatures, loads = self.readings(core_count)
        clocks = tuple(
            value if math.isfinite(value) and 0 < value <= 10000 else None
            for value in (self.fsb * ratio for ratio in self.core_multipliers[:core_count])
        )
        watts = self.socket_power[0] if self.power else None
        if watts is not None and (not math.isfinite(watts) or watts < 0):
            watts = None
        return CoreTempTelemetry(temperatures, loads, clocks, watts)


def _decode_cpu_sets(data, mask):
    """Read only fields covered by each Windows CPU set record's own size."""
    processors = []
    offset = 0
    while offset < len(data):
        remaining = len(data) - offset
        if remaining < 8:
            raise ValueError("Windows returned an incomplete CPU set header.")
        size, kind = struct.unpack_from("<II", data, offset)
        if not 8 <= size <= remaining:
            raise ValueError("Windows returned an invalid CPU set record size.")
        if kind == 0:
            # The last field used below is AllFlags at byte 19 of this record.
            if size < 20:
                raise ValueError("Windows returned an incomplete CPU set record.")
            group, logical, physical, _, _, efficiency, flags = struct.unpack_from("<H6B", data, offset + 12)
            reserved_elsewhere = (flags & 2) and not (flags & 4)
            eligible = group == 0 and bool(mask & (1 << logical)) and not reserved_elsewhere
            processors.append(Processor(logical, physical, efficiency, eligible, bool(flags & 1)))
        offset += size
    return processors


class _SystemPowerStatus(ct.Structure):
    _fields_ = [
        ("ac_line_status", ct.c_ubyte),
        ("battery_flag", ct.c_ubyte),
        ("battery_life_percent", ct.c_ubyte),
        ("system_status_flag", ct.c_ubyte),
        ("battery_life_time", ct.c_uint32),
        ("battery_full_life_time", ct.c_uint32),
    ]


class WindowsHardware:
    def __init__(self):
        if sys.platform != "win32" or ct.sizeof(ct.c_void_p) != 8:
            raise ValueError("Run this hardware demo with 64-bit Python on Windows.")
        self.kernel = ct.WinDLL("kernel32.dll", use_last_error=True, winmode=_LOAD_LIBRARY_SEARCH_SYSTEM32)
        size = ct.c_size_t
        dword_ptr = ct.POINTER(wt.DWORD)
        size_ptr = ct.POINTER(size)
        signatures = {
            "GetActiveProcessorGroupCount": (wt.WORD, []),
            "GetCurrentProcess": (wt.HANDLE, []),
            "GetCurrentThread": (wt.HANDLE, []),
            "GetCurrentProcessorNumber": (wt.DWORD, []),
            "GetSystemPowerStatus": (wt.BOOL, [ct.POINTER(_SystemPowerStatus)]),
            "SetThreadIdealProcessor": (wt.DWORD, [wt.HANDLE, wt.DWORD]),
            "GetProcessAffinityMask": (wt.BOOL, [wt.HANDLE, size_ptr, size_ptr]),
            "SetThreadAffinityMask": (size, [wt.HANDLE, size]),
            "GetSystemCpuSetInformation": (wt.BOOL, [ct.c_void_p, wt.DWORD, dword_ptr, wt.HANDLE, wt.DWORD]),
            "OpenFileMappingW": (wt.HANDLE, [wt.DWORD, wt.BOOL, wt.LPCWSTR]),
            "MapViewOfFile": (ct.c_void_p, [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, size]),
            "UnmapViewOfFile": (wt.BOOL, [ct.c_void_p]),
            "CloseHandle": (wt.BOOL, [wt.HANDLE]),
        }
        for name, (result, args) in signatures.items():
            function = getattr(self.kernel, name)
            function.argtypes, function.restype = args, result
        if self.kernel.GetActiveProcessorGroupCount() != 1:
            raise ValueError("This milestone supports a single Windows processor group.")

    def processors(self):
        process = self.kernel.GetCurrentProcess()
        mask, system_mask = ct.c_size_t(), ct.c_size_t()
        if not self.kernel.GetProcessAffinityMask(process, ct.byref(mask), ct.byref(system_mask)):
            raise ct.WinError(ct.get_last_error())
        query = self.kernel.GetSystemCpuSetInformation
        length = wt.DWORD()
        query(None, 0, ct.byref(length), process, 0)
        data = ct.create_string_buffer(length.value)
        if not query(data, len(data), ct.byref(length), process, 0):
            raise ct.WinError(ct.get_last_error())
        if length.value > len(data):
            raise ValueError("Windows returned an invalid CPU set buffer length.")
        return _decode_cpu_sets(data.raw[:length.value], mask.value)

    def running_cpu(self):
        return self.kernel.GetCurrentProcessorNumber()

    def on_ac_power(self):
        status = _SystemPowerStatus()
        if not self.kernel.GetSystemPowerStatus(ct.byref(status)):
            raise ct.WinError(ct.get_last_error())
        return status.ac_line_status == 1

    def _set_ideal_cpu(self, cpu):
        previous = self.kernel.SetThreadIdealProcessor(self.kernel.GetCurrentThread(), cpu)
        if previous == 0xffffffff:
            raise ct.WinError(ct.get_last_error())
        return previous

    @contextmanager
    def preferred_cpu(self):
        """Apply a Windows scheduling hint while keeping the original affinity."""
        original = self._set_ideal_cpu(64)  # MAXIMUM_PROCESSORS queries the hint on x64.
        try:
            yield lambda cpu: self._set_ideal_cpu(original if cpu is None else cpu)
        finally:
            self._set_ideal_cpu(original)

    def _set_mask(self, mask):
        previous = self.kernel.SetThreadAffinityMask(self.kernel.GetCurrentThread(), mask)
        if not previous:
            raise ct.WinError(ct.get_last_error())
        return previous

    def move_to(self, logical_cpu):
        return self._set_mask(1 << logical_cpu)

    @contextmanager
    def pinned(self, logical_cpu):
        """Pin the worker and provide an early return to its original affinity."""
        original = self.move_to(logical_cpu)
        try:
            yield lambda: self._set_mask(original)
        finally:
            self._set_mask(original)

    def sample(self, core_count):
        return self._core_temp_snapshot(CoreTempData).readings(core_count)

    def sample_telemetry(self, core_count):
        return self._core_temp_snapshot(CoreTempExtendedData).telemetry(core_count)

    def _core_temp_snapshot(self, layout):
        # Open an existing mapping read-only on each sample so a closed publisher is detected.
        read_only = 4
        handle = self.kernel.OpenFileMappingW(read_only, False, "CoreTempMappingObjectEx")
        if not handle:
            error = ct.get_last_error()
            if error == 2:
                raise ValueError("Start Core Temp 1.21 or later in this Windows session and leave it open.")
            raise ct.WinError(error)
        try:
            size = ct.sizeof(layout)
            view = self.kernel.MapViewOfFile(handle, read_only, 0, 0, size)
            if not view:
                raise ct.WinError(ct.get_last_error())
            try:
                return layout.from_buffer_copy(ct.string_at(view, size))
            finally:
                self.kernel.UnmapViewOfFile(view)
        finally:
            self.kernel.CloseHandle(handle)
