"""Live CPU / RAM / Intel GPU readings for the Performance panel."""
from __future__ import annotations

import os
import sys


class GpuCounter:
    """Windows GPU utilisation via the same performance counters Task Manager uses."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ct, self.wt = ctypes, wintypes
        self.pdh = ctypes.WinDLL("pdh")
        self.pdh.PdhOpenQueryW.restype = wintypes.DWORD
        self.pdh.PdhAddEnglishCounterW.restype = wintypes.DWORD
        self.pdh.PdhCollectQueryData.restype = wintypes.DWORD
        self.pdh.PdhGetFormattedCounterArrayW.restype = wintypes.DWORD

        class Value(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

        class Item(ctypes.Structure):
            _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", Value)]

        self.Item = Item
        self.query = wintypes.HANDLE()
        self.counter = wintypes.HANDLE()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) != 0:
            raise OSError("PdhOpenQuery failed")
        if self.pdh.PdhAddEnglishCounterW(self.query, "\\GPU Engine(*)\\Utilization Percentage", None,
                                          ctypes.byref(self.counter)) != 0:
            raise OSError("GPU counters not available")
        self.pdh.PdhCollectQueryData(self.query)

    def read(self) -> tuple[float, float] | None:
        """(whole GPU %, Transkrip's own share %) like Task Manager, or None."""
        ct, wt = self.ct, self.wt
        if self.pdh.PdhCollectQueryData(self.query) != 0:
            return None
        size, count = wt.DWORD(0), wt.DWORD(0)
        r = self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x200, ct.byref(size), ct.byref(count), None)
        if r != 0x800007D2 or size.value == 0:      # PDH_MORE_DATA
            return None
        buf = (ct.c_byte * size.value)()
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, 0x200, ct.byref(size), ct.byref(count), buf) != 0:
            return None
        items = ct.cast(buf, ct.POINTER(self.Item))
        totals, mine = {}, {}
        me = f"pid_{os.getpid()}_"
        for i in range(count.value):
            it = items[i]
            if it.FmtValue.CStatus not in (0, 1):
                continue
            name = it.szName or ""
            kind = name.rsplit("engtype_", 1)[-1] if "engtype_" in name else "other"
            v = it.FmtValue.doubleValue
            totals[kind] = totals.get(kind, 0.0) + v
            if name.startswith(me):
                mine[kind] = mine.get(kind, 0.0) + v
        if not totals:
            return 0.0, 0.0
        return min(100.0, max(totals.values())), min(100.0, max(mine.values()) if mine else 0.0)


class SystemMonitor:
    def __init__(self):
        self.ok = False
        self.gpu = None
        try:
            import psutil
            self.ps = psutil
            self.proc = psutil.Process()
            self.ncpu = psutil.cpu_count() or os.cpu_count() or 1
            psutil.cpu_percent(None)
            self.proc.cpu_percent(None)
            self.ok = True
        except Exception:
            self.ps = None
        if sys.platform == "win32":
            try:
                self.gpu = GpuCounter()
            except Exception:
                self.gpu = None

    def sample(self) -> dict:
        d = {}
        if self.ok:
            vm = self.ps.virtual_memory()
            d["cpu_all"] = self.ps.cpu_percent(None)
            d["cpu_app"] = min(100.0, self.proc.cpu_percent(None) / self.ncpu)
            d["ram_used"] = (vm.total - vm.available) / 2**30
            d["ram_total"] = vm.total / 2**30
            d["ram_app"] = self.proc.memory_info().rss / 2**30
        if self.gpu is not None:
            try:
                g = self.gpu.read()
                if g is not None:
                    d["gpu_all"], d["gpu_app"] = g
            except Exception:
                self.gpu = None
        return d

    def set_low_priority(self, low: bool):
        if not self.ok:
            return
        try:
            if sys.platform == "win32":
                self.proc.nice(self.ps.BELOW_NORMAL_PRIORITY_CLASS if low else self.ps.NORMAL_PRIORITY_CLASS)
            else:
                self.proc.nice(10 if low else 0)
        except Exception:
            pass
