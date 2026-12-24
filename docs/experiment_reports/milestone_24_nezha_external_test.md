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

Output JSON: `experiments/evaluation/nezha_external_v1/results.json` (protocol committed at `58f4668`). Zero roots were missing from candidates (`root_missing_from_candidates = 0` on all `101` cases).

### Unfiltered ranking accuracy (`n=101`, unchanged models)

| Slice | n | `M5E_v3` ranker | Upload formula | `cusum_max` only | Chance |
|---|---:|---:|---:|---:|---:|
| **All Nezha** | **101** | **`0.3267`** [0.2431, 0.4231] | **`0.3861`** [0.2970, 0.4836] | `0.2970` [0.2167, 0.3923] | `0.0651` |
| `NEZHA-OB` | 56 | `0.5179` [0.3901, 0.6433] | `0.6607` [0.5300, 0.7708] | `0.5000` [0.3733, 0.6267] | `0.1000` |
| `NEZHA-TT` | 45 | `0.0889` [0.0351, 0.2073] | `0.0444` [0.0123, 0.1483] | `0.0444` [0.0123, 0.1483] | `0.0217` |
| Code faults (`return`, `exception`) | 38 | `0.1579` [0.0744, 0.3042] | `0.2105` [0.1107, 0.3635] | `0.2368` [0.1299, 0.3921] | `0.0506` |
| Infra faults | 63 | `0.4286` [0.3140, 0.5514] | `0.4921` [0.3727, 0.6124] | `0.3333` [0.2295, 0.4563] | `0.0739` |

Per-fault Acc@1 (`M5E_v3` / upload formula / `cusum_max`):
- `cpu_consumed` (`n=10`): `0.7000` / `1.0000` / `0.4000`
- `cpu_contention` (`n=23`): `0.7826` / `0.7391` / `0.6522`
- `exception` (`n=20`): `0.1500` / `0.3000` / `0.3000`
- `network_delay` (`n=30`): `0.0667` / `0.1333` / `0.0667`
- `return` (`n=18`): `0.1667` / `0.1111` / `0.1667`

Paired difference (`M5E_v3 - upload_formula`): **`-0.0594`** [95% CI `-0.1584`, `0.0396`] (`9` newly right, `15` newly wrong) — interval includes `0`.

### Sufficiency gate behavior (unchanged thresholds)

| Model | Supported | Coverage [95% CI] | `Acc@1\|answered` |
|---|---:|---:|---:|
| `M5E_v3` (`min_top_score = 0.590887`) | `20/101` | `0.1980` [0.1320, 0.2862] | **`0.9500`** (`19/20`) |
| Upload formula (`min_top_score = 0.35`) | `59/101` | `0.5842` | `0.4915` (`29/59`) |

On the `4` split-half `construct_data` fault-free minutes (too small for a rate estimate; large-scale healthy FA on Nezha is **`NOT_MEASURED`**): `M5E_v3` supported `0/4`, upload formula supported `1/4`.

### Diagnosis & Limits

- **Known-app external check:** Even on Online Boutique and Train Ticket (both seen during `RE2` training), unfiltered Acc@1 dropped from `0.9056` (`RCAEval`) to **`0.3267`** (`M5E_v3`) on Nezha — lower than OpenRCA 2.0 (`0.4966`). Yet the evidence gate held `Acc@1|answered` at **`0.9500`** by abstaining on `81/101` cases.
- **Format & sparsity limits:**
  - Metrics are 1-minute cadence (`3–5` baseline points, `3` fault points; median `n_metrics = 6.0`).
  - Trace CSVs lack `statusCode` (left `null` per ADR-0006, removing span error signals for `return`/`exception`).
  - Each day ships only `1` fault-free minute of traces/logs (`construct_data/`), which may sit hours away from later faults (notably `2022-08-23`'s `17_00` vs faults starting `12_01`).
  - On `NEZHA-TT`, `has_logs = 0.583`, `has_traces = 0.605`, median `log_norm_count = 0.0`, and median `trace_norm_spans = 9.0` — half of Train Ticket's `46` services were silent in the single baseline minute.
  - Because both OB and TT appear in `RE2`, Nezha tests instrumentation/cadence/code-fault shift rather than unseen applications.
- `artifacts/m5_prod_v3/` and `generic_unsupervised_multimodal_v1` remain unchanged.

## Commands

```powershell
.\.venv\Scripts\python.exe scripts\download_nezha.py
.\.venv\Scripts\python.exe scripts\evaluate_nezha_external.py
```
