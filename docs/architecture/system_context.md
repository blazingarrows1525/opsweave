# System Context Architecture

**Status:** Draft v1 (Milestone 1 — Phases 0-4 metrics baseline active)

OpsWeave v1 is a **read-only investigation assistant**, not an autonomous remediation system. It never executes shell commands, mutates production infrastructure, or sends telemetry to remote LLMs without explicit configuration.

```mermaid
flowchart LR
    subgraph Sources["External Telemetry & Knowledge (Untrusted Data)"]
        RCA["RCAEval HF Benchmark\n(RE1/RE2/RE3 Parquet)"]
        OTEL["OpenTelemetry Demo\n(Deferred live lab)"]
        LH["LogHub\n(Deferred log-only)"]
        DOCS["Runbooks & Postmortems\n(Phase 7)"]
    end

    subgraph OpsWeave["OpsWeave Modular Monolith"]
        ING["Ingestion & Validation\n(Canonical Pydantic/Parquet)"]
        MOD["Signal Models & Fusion\n(M0/M1/M2/M3/M4/M5)"]
        GRAPH["Temporal Service Graph\n(Phase 6: NetworkX + PG)"]
        RAG["Hybrid RAG & Evidence Pack\n(Phase 7: Qdrant)"]
        AGENT["Bounded LangGraph Workflow\n+ Claim Verifier (Phase 8)"]
        API["FastAPI Backend\n(Phase 9)"]
    end

    UI["Next.js Web UI\n(Phase 10 - deferred)"]
    SRE["SRE / Platform Engineer"]

    RCA --> ING
    OTEL -.-> ING
    LH -.-> ING
    DOCS -.-> RAG
    ING --> MOD
    MOD --> GRAPH
    GRAPH --> AGENT
    RAG -.-> AGENT
    AGENT -.-> API
    API -.-> UI
    UI -.-> SRE
```