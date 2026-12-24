# Milestone 24: Second external test on Nezha (FSE 2023)

## Protocol

Written and committed **before** any Nezha case was converted or scored. Only the verified file tree, the four `*-fault_list.json` counts/schemas, `construct_data/` minute names, and the headers/first rows of one metric, trace, and log file per day were inspected.

### Data & Provenance

- **Source:** `https://github.com/IntelligentDDS/Nezha` (MIT licence), pinned at commit `d8140101fdb4e7dfb60d3ef9f64706f382b68470`.
- **Verification:** `1,172` files (`3,038,162,628` bytes) under `LICENSE`, `construct_data/`, and `rca_data/` verified against GitHub's published Git tree blob SHA-1s (`data/manifests/nezha_manifest.json`, `tree_sha256 = 3008c1b094f177fcbe5232fc6e658510553a4cc19227980b337507bd064b73ab`).
- **Cases:** `101` single-pod fault injections across `4` collection days:
  - `Nezha-OB` (Online Boutique, `56` faults): `2022-08-22` (`24`), `2022-08-23` (`32`). Types: `cpu_contention` (`16`), `cpu_consumed` (`10`), `network_delay` (`16`), `return` (`7`), `exception` (`7`).
  - `Nezha-TT` (Train Ticket, `45` faults): `2023-01-29` (`28`), `2023-01-30` (`17`). Types: `cpu_contention` (`7`), `network_delay` (`14`), `return` (`11`), `exception` (`13`).
- **Code faults:** `return` and `exception` (`38` total: `14` OB, `24` TT).
- **Important scope note:** Both Online Boutique and Train Ticket appear in `RE2` training data (`RE2-OB`, `RE2-TT`). Nezha therefore tests **cross-dataset, cross-instrumentation, and code-fault transfer** on known applications — not unseen applications.

### Format Quirks Caught Before Conversion

1. Metric CSV `TimeStamp` is shifted by `+200,000,000` s relative to `Time` UTC; we parse `Time` UTC directly.
2. On `2023-01-29`, `fault_list.json`'s `inject_timestamp` is shifted by `-28,740` s relative to `inject_time` UTC, whereas `inject_time` parsed as UTC matches trace filenames (`08_43`, `08_44`, `08_45`), `StartTimeUnixNano` (`08:42:48`), `TimeUnixNano`, and metric `Time` (`08:41:09`) across all 4 days. We parse `inject_time` as UTC.
3. Pod names map to canonical services by stripping `-<replicaset>-<pod>` (`r"-[a-f0-9]{8,10}-[a-z0-9]{5}$"`), verified to match `10/10` OB pods and `46/46` TT pods.
4. Trace CSVs carry no `statusCode` column; `statusCode` is left `null` (unset per ADR-0006, never treated as error).
5. `Duration` in trace CSVs is microseconds (`EndTimeUnixNano - StartTimeUnixNano` / 1,000).

### Conversion Rules (label never read during feature extraction)

- **Candidates:** all services with metric CSVs on that day (`10` OB, `46` TT). A root missing from candidates counts as a miss.
- **Traces & Logs:**
  - `normal` baseline: the day's designated fault-free 1-minute file in `construct_data/<day>/` (`2022-08-22: 03_51`, `2022-08-23: 17_00`, `2023-01-29: 08_50`, `2023-01-30: 11_39`), shifted in timestamp to immediately precede `inject_s` while preserving relative timing.
  - `fault` window: the 3 minute files `[inject_min, inject_min + 1, inject_min + 2]`, filtered strictly to `timestamp >= inject_s` (~120–180 s).
  - Log JSON wrappers (`{"log": "..."}`, and nested JSON `{"severity", "message"}` on Online Boutique) are unwrapped before Drain3.
- **Metrics (1-minute native cadence, no interpolation):**
  - Mapped columns: `CpuUsageRate(%) -> cpu`, `MemoryUsageRate(%) -> mem`, `PodServerLatencyP90(s) -> latency-90`, `PodServerLatencyP95(s) -> latency`, `PodWorkload(Ops) -> workload`, `100 - PodSuccessRate(%) -> error` (leaving `NaN` intact). `socket` and `diskio` and `latency-50` are absent and left out.
  - Window: `[inject_s - 300, inject_s)` as baseline (clipped to `>= prev_fault_inject_s + 180` if needed while keeping at least `2` baseline samples by falling back to `[inject_s - 180, inject_s)`), and `[inject_s, inject_s + 180]` as fault window.
- **No-fault evaluation:** Nezha ships only `1` fault-free minute of traces/logs per day (`4` total across the dataset), which is far too small for a statistically meaningful false-alarm rate; large-scale healthy-window FA on Nezha is marked `NOT_MEASURED` (we record the `4` split-half `construct_data` outcomes only for transparency).

### Models Evaluated (unchanged, zero tuning, zero retraining)

1. **Served ranker `M5E_knn_gated_oof_v3_jsd_min10`** (`artifacts/m5_prod_v3/`, trained on `RE2` only, `69` features, stored dual gate `min_top_score = 0.590887`, `QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517`).
2. **Upload formula `generic_unsupervised_multimodal_v1`** (`build_signal_input_from_files`, `min_top_score = 0.35`, `score_is_probability = False`).

No model promotion or code change is tied to Nezha; it is purely a held-out external benchmark report matching Milestone 21 Part 1.

## Results

_Pending evaluation._
