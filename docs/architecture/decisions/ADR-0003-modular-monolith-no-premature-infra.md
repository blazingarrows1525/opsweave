# ADR-0003: Modular Monolith & Minimal Dependencies
- **Date:** 2026-12-23 | **Status:** Accepted
- **Decision:** Single `src/opsweave/` package installing only Milestone 1 dependencies. Defer Kafka, Redis, Neo4j, Kubernetes, PyTorch, Docling, Qdrant, LangGraph, FastAPI, and Next.js until their phase gates pass.