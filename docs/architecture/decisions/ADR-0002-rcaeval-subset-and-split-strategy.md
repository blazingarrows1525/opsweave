# ADR-0002: RCAEval RE1-OB Initial Subset & Incident-Grouped Splits
- **Date:** 2026-12-23 | **Status:** Accepted
- **Context:** Full HF RCAEval is 3,282.84 MiB (RE2: 2,850.84 MiB); host has 2.67 GiB free RAM.
- **Decision:** Pin HF SHA `8b6c06a7a15bcecdbf70b611a13b789c5925dc17`; ingest `cases.parquet` + `re1ob_*` (125 cases, 30.64 MiB) first. Use three leakage-resistant CV schemes: event-grouped (`{dataset}:{service}:{fault}`), leave-one-fault-out (`{dataset}:{fault}`), and leave-one-service-out (`{dataset}:{service}`).
- **Rejected:** Full 3.21 GiB download upfront; random row/case splits that leak repetitions.