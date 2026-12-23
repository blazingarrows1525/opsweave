# New Engineer Onboarding Map (Graphify Index)

Generated from the live **Graphify** index of `blazingarrows1525/opsweave` (`commit f77dd76`, **`905` nodes**, **`2,081` edges**, **`70` communities**).

## 1. Where to Start Reading (Top Graphify-Ranked Entry Points)

1. **`src/opsweave/api/service.py` (`OpsWeaveBackendService`, rank `#1`, score `1.6778`)** — Central modular-monolith hub decoupling FastAPI routes from ML artifacts (`M5C_tri_blend_oof_v1`), `NativeTreeShapExplainer`, `HybridKnowledgeIndex` / optional `DenseQdrantIndex`, SQLAlchemy persistence, and LangGraph.
2. **`src/opsweave/agents/workflow.py` (`load_telemetry()`, `build_investigation_graph()`, rank `#2`, score `1.3631`)** — Explicit bounded 19-node LangGraph workflow with deterministic verifier, sufficiency/abstention gates, and provenance tracking.
3. **`frontend/lib/api.ts` (`getSessionConfig()`, `setSessionConfig()`, rank `#3`, score `1.2888`)** — Typed client API wrapper and session configuration driving the 10-route Next.js 15 Command Centre.
4. **`src/opsweave/config/settings.py` (`OpsWeaveSettings`, `load_yaml_model()`, rank `#4`, score `1.2496`)** — Pydantic environment and YAML experiment configuration contracts.
5. **`src/opsweave/api/app.py`**, **`src/opsweave/api/schemas.py`**, **`src/opsweave/api/auth.py`**, **`src/opsweave/agents/state.py`** — FastAPI factory, RBAC (`viewer`/`analyst`/`admin`), rate limiting (`429`), security headers, SSE stream, and typed LangGraph state (`NodeTiming`).
6. **`tests/integration/test_api_real_data.py`** & **`tests/unit/test_coverage_gaps.py`** — Best executable walkthroughs of the entire request-to-report lifecycle.

## 2. Architecture Flow

```text
CLI / Alertmanager / UI
        │
        ▼
FastAPI (`api/app.py`) ──► Auth / RBAC (`api/auth.py`)
        │
        ▼
`OpsWeaveBackendService` (`api/service.py`)
   ├── Generic BYO / RCAEval Ingestion (`ingestion/generic/`, `ingestion/rcaeval/`)
   ├── Signal Extractors (`metrics/`, `logs/`, `traces/`, `graph/`)
   ├── Rankers & Calibration (`fusion/`, `evaluation/conformal.py`)
   ├── Attribution & Post-Mortem (`api/attribution.py` — native TreeSHAP)
   ├── Knowledge RAG (`retrieval/hybrid.py`, optional `retrieval/dense_qdrant.py`)
   └── Bounded LangGraph (`agents/workflow.py` + `llm/provider.py` + `verification/`)
```

## 3. Code Hygiene Note Caught by Graphify

- Graphify `mode=findings` flagged duplicated `CrossModalGatedMLP.__init__` (`33` removable lines) between `src/opsweave/fusion/m5c_hybrid.py:82-114` and `src/opsweave/fusion/neural_ranker.py:91-123` (`finding 0cd7bc43`). Refactored in Milestone 8 into shared `build_cross_modal_gated_mlp()`.
