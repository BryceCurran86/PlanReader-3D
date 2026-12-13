"""Conservative RAM admission for optional source-reading parallelism."""
from __future__ import annotations
import os
from pathlib import Path


def available_physical_bytes() -> int | None:
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
                    (name, ctypes.c_ulonglong) for name in
                    ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                     "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullAvailPhys)
            return None
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return None


def automatic_source_workers(requested: int, available: int | None, cpu_count: int | None) -> int:
    """Reserve several GiB for the producer; never make unknown RAM parallel."""
    if available is None:
        return 0
    gib = available / (1024 ** 3)
    ram_limit = 0 if gib < 3 else 1 if gib < 6 else 2 if gib < 9 else 3
    return max(0, min(requested, ram_limit, max(0, (cpu_count or 1) - 1)))


def admissible_project_workers(requested: int, available: int | None, cpu_count: int | None) -> int:
    """Two independent roles can each occupy several GiB of physical memory."""
    return 2 if requested == 2 and available is not None and available >= 10 * 1024 ** 3 and (cpu_count or 1) >= 4 else 1
