# Risk Register

| ID | Category | Risk | Likelihood | Impact | Mitigation | Status |
|---|---|---|---|---|---|---|
| R-01 | Hardware | Low free RAM (2.67 GiB) risks OOM during Docker/OTel Demo or RE2 traces | High | High | Start with RE1-OB (30.64 MiB), per-case streaming, defer Docker until RAM freed | Active |
| R-02 | Hardware | Display-attached RTX 3060 (~4.5 GiB free VRAM) OOMs with concurrent models | Medium | High | Defer GPU workloads to Phase 5+; single-model load + CPU fallback | Open |
| R-03 | Data | Proxy/sidecar prefixes (`PassthroughCluster`, `main`) distort ranking | High | Medium | Rank all observed entities as primary; secondary infra-filtered diagnostic | Mitigated |
| R-04 | Data/ML | Repetition or post-onset temporal leakage | Medium | Critical | Fit normalizers strictly on `t < inject_time`; grouped CV + unit assertions | Mitigated |
| R-05 | Research | RE1-OB is metric-only; cannot test multimodal fusion or RAG | Certain | High | Scope Milestone 1 honestly; schedule RE2-OB/RE3-OB for Phase 4-6 | Tracked |
| R-06 | Data | Sock Shop lacks traces; `re2tt_ts-auth-service_cpu_1` lacks logs | Certain | Medium | Explicit modality flags and masked inputs | Tracked |
| R-07 | Security | Prompt injection / PII in logs & runbooks (`emitRawPii`) | High | High | Redaction before embeddings/LLM; read-only tools only | Open |
| R-08 | Licensing | `arize-phoenix` Elastic-2.0; LogHub custom academic licence | Low | Medium | Documented in research reports; isolated optional deps | Tracked |
| R-09 | Process | pandas 3 `str` dtype / Windows PS 5.1 encoding quirks | Medium | Low | UTF-8 no-BOM IO, PyArrow explicit schemas, Ubuntu CI | Mitigated |
| R-10 | Scientific | Overstating uncalibrated scores as probabilities or correlation as causation | Medium | High | Check Brier score before probability claims; label scores honestly | Active |