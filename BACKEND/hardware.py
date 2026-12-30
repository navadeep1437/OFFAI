"""Hardware detection and automatic inference optimization for OFFAI."""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class HardwareProfile:
    cpu_name: str
    logical_cores: int
    total_ram_gb: float
    available_ram_gb: float
    gpu_name: str
    gpu_vram_mb: int
    vulkan_available: bool
    vulkan_device: str
    recommended_threads: int
    recommended_gpu_layers: int
    recommended_ctx_size: int
    recommended_batch_size: int
    backend_mode: str

    def to_dict(self) -> dict:
        return asdict(self)


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _get_memory_gb() -> tuple[float, float]:
    try:
        stat = _MemoryStatusEx()
        stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            total = round(stat.ullTotalPhys / (1024**3), 2)
            avail = round(stat.ullAvailPhys / (1024**3), 2)
            return total, avail
    except Exception:
        pass
    return 8.0, 4.0


def _get_cpu_name() -> str:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return str(val).strip()
    except Exception:
        return os.environ.get("PROCESSOR_IDENTIFIER", "x86_64 CPU")


def _detect_vulkan_devices(llama_server_path: Path) -> tuple[bool, str, str, int]:
    """Use llama-server --list-devices to check Vulkan GPU availability and VRAM."""
    if not llama_server_path.exists():
        return False, "", "CPU Only", 0

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            [str(llama_server_path), "--list-devices"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=creationflags,
            cwd=str(llama_server_path.parent),
        )
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        # Example line: Vulkan1: NVIDIA GeForce RTX 2050 (3962 MiB, 3367 MiB free)
        best_dev = ""
        best_name = ""
        best_vram = 0
        for line in output.splitlines():
            m = re.search(
                r"(Vulkan\d+):\s*(.+?)\s*\((\d+)\s*MiB", line, re.IGNORECASE
            )
            if m:
                dev = m.group(1).strip()
                name = m.group(2).strip()
                vram = int(m.group(3))
                if vram > best_vram:
                    best_vram = vram
                    best_name = name
                    best_dev = dev
        if best_vram > 0:
            return True, best_dev, best_name, best_vram
    except Exception:
        pass
    return False, "", "CPU Only", 0


def detect_hardware(llama_server_path: Path) -> HardwareProfile:
    cores = os.cpu_count() or 4
    total_ram_gb, avail_ram_gb = _get_memory_gb()
    cpu_name = _get_cpu_name()
    vulkan_ok, vulkan_dev, gpu_name, gpu_vram_mb = _detect_vulkan_devices(llama_server_path)

    # Optimal thread count: avoid oversubscribing SMT threads
    rec_threads = max(2, min(cores // 2 if cores >= 8 else cores - 1, 8))

    # Llama-3.2-1B Q4_K_M needs ~1.1 GB VRAM including KV cache at 4k ctx
    if vulkan_ok and gpu_vram_mb >= 1536:
        rec_gpu_layers = 99
        rec_batch = 512
        mode = f"Vulkan GPU ({gpu_name})"
    elif vulkan_ok and gpu_vram_mb >= 768:
        rec_gpu_layers = 12
        rec_batch = 256
        mode = f"Hybrid GPU+CPU ({gpu_name})"
    else:
        rec_gpu_layers = 0
        rec_batch = 256
        mode = "CPU (AVX2)"

    if total_ram_gb >= 6.0:
        rec_ctx = 4096
    else:
        rec_ctx = 2048

    return HardwareProfile(
        cpu_name=cpu_name,
        logical_cores=cores,
        total_ram_gb=total_ram_gb,
        available_ram_gb=avail_ram_gb,
        gpu_name=gpu_name,
        gpu_vram_mb=gpu_vram_mb,
        vulkan_available=vulkan_ok,
        vulkan_device=vulkan_dev,
        recommended_threads=rec_threads,
        recommended_gpu_layers=rec_gpu_layers,
        recommended_ctx_size=rec_ctx,
        recommended_batch_size=rec_batch,
        backend_mode=mode,
    )
