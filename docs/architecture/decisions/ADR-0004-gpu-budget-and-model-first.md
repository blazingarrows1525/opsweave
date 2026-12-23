# ADR-0004: Hardware Budget & CPU-First Milestone 1
- **Date:** 2026-12-23 | **Status:** Accepted
- **Context:** RTX 3060 Laptop GPU (6144 MiB total, ~4.5 GiB free with display attached); 15.25 GiB RAM (2.67 GiB free).
- **Decision:** Keep Milestone 1 CPU-bound and bounded-memory (stream one case at a time). Defer GPU PyTorch (`cu126`), Ollama benchmarking, and OTel Demo Docker until RAM headroom permits.