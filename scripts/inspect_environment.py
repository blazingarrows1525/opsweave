"""Inspect host OS, CPU, RAM, disk, Python, and GPU capabilities (redacted)."""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def _run_cmd(args: list[str]) -> str | None:
    exe = shutil.which(args[0])
    if exe is None:
        return None
    try:
        out = subprocess.check_output(
            [exe, *args[1:]], text=True, stderr=subprocess.STDOUT, timeout=10
        )
        return out.strip()
    except Exception:
        return None


def main() -> None:
    disk = shutil.disk_usage(Path.cwd())
    gpu_csv = _run_cmd(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,temperature.gpu,power.draw,power.limit",
            "--format=csv,noheader",
        ]
    )
    nvcc_out = _run_cmd(["nvcc", "--version"])
    payload = {
        "captured_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_count_logical": __import__("os").cpu_count(),
        "disk_cwd_total_gib": round(disk.total / (1024**3), 2),
        "disk_cwd_free_gib": round(disk.free / (1024**3), 2),
        "nvidia_smi_summary": gpu_csv or "UNAVAILABLE",
        "nvcc_version": nvcc_out.splitlines()[-1] if nvcc_out else "UNAVAILABLE",
        "docker_version": _run_cmd(["docker", "--version"]) or "UNAVAILABLE",
        "uv_version": _run_cmd(["uv", "--version"]) or "UNAVAILABLE",
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
