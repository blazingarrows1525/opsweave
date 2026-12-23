# ADR-0007: Temporal Service Graph Storage (NetworkX + SQL) vs Neo4j
- **Date:** 2026-12-23 | **Status:** Accepted
- **Context:** Online Boutique (~12 services) and Train Ticket (~64 services) graphs contain tens of nodes and hundreds of edges per incident. Host free RAM is ~1.5-2.0 GiB.
- **Decision:** Model observed edges (`edge_semantics="observed_call"`, `is_causal=False`) in Parquet/SQL and traverse/featurize via `networkx 3.7`. Defer Neo4j until graph size or multi-hop cross-incident query latency demonstrates a concrete bottleneck.