# Hardware & Environment Capability Report

**Date measured:** 2026-12-23 (local UTC+05:30)  
**Machine identifiers / usernames:** Redacted per policy.

## Summary Hardware Table

| Resource | Measured Value | Notes |
|---|---|---|
| OS | Microsoft Windows 11 Home Single Language, 10.0.26300 (Build 26300, 64-bit) | Native PowerShell 5.1 host |
| CPU | AMD Ryzen 7 6800H with Radeon Graphics | 8 physical cores / 16 logical processors, 3201 MHz base |
| System RAM | 15.25 GiB total / **2.67 GiB free** at audit time | Heavy desktop apps running (Chrome, Claude, Teams, IDE, Copilot) |
| Disk C: | 421.33 GiB used / **277.63 GiB free** | Active workspace drive |
| Disk D: | 49.62 GiB used / 149.56 GiB free | Secondary storage |
| GPU | NVIDIA GeForce RTX 3060 Laptop GPU (WDDM) | **Display attached (`Disp.A = On`)** |
| GPU Dedicated VRAM | 6144 MiB total / **1642 MiB used** (~4502 MiB free at idle) | Shared with Windows compositor & GUI apps |
| GPU Driver / CUDA UMD | NVIDIA-SMI 621.47 / CUDA UMD 13.5 | Power cap 136 W (idle 28 W, 58 C, 3% util) |
| CUDA Toolkit (`nvcc`) | Release 12.6, V12.6.20 (`cuda_12.6.r12.6`) | Local toolkit aligns with PyTorch `cu126` wheels |
| PyTorch CUDA availability | `NOT_MEASURED` | Deferred until Phase 5 neural/embedding experiments |

## Installed Toolchains

| Tool | Version / Status |
|---|---|
| `git` | 2.56.1.windows.2 (workspace initially uninitialised, not a Git repo) |
| `uv` | 0.11.17 (`x86_64-pc-windows-msvc`) |
| Python (system default) | 3.10.11 (`py -V:3.10 *`) |
| Python (uv-managed) | CPython 3.12.13 and CPython 3.13.13 installed |
| Node.js / npm / pnpm | Node v25.2.1 / npm 11.17.0 / pnpm installed |
| Docker / Compose | Docker 29.9.3 / Compose v5.7.1 (**daemon NOT running**) |
| Ollama | Client 0.40.14 installed (server was not running at audit start) |
| GitHub CLI (`gh`) | Installed |

## Operating Constraints & Policies

1. **Free RAM bottleneck (critical):** Only 2.67 GiB RAM was free during audit. Downloading RE1-OB (30.64 MiB) and running bounded tabular/numpy/sklearn workloads is safe; starting Docker Desktop + OpenTelemetry Demo (~3 GiB minimal / ~6 GiB full) or running large local LLMs requires closing background GUI apps first.
2. **VRAM budget (critical):** Because the RTX 3060 Laptop GPU drives the display (~1.6 GiB consumed by GUI apps), effective available VRAM is **~4.0-4.5 GiB**, not 6.0 GiB. One heavyweight model at a time, CPU fallback, and 2B-4B quantised local LLM testing at 4K context only after measuring live free VRAM.
3. **Python version choice:** Select **Python 3.12** via `uv`. `scikit-learn 1.10.0`, `scipy 1.18.1`, and `networkx 3.7` require `>=3.12`.
4. **Re-audit script:** Run `uv run python scripts/inspect_environment.py` to refresh machine snapshots as JSON.