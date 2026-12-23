# Troubleshooting Guide

## Windows PowerShell 5.1 Quirks
- Do not chain commands with `&&` or `||`; use `;` and check `$LASTEXITCODE`.
- Write multiline files via UTF-8 Python (`pathlib.Path.write_text`) rather than huge CLI strings (avoids Windows filename/command-length limits).
- Force UTF-8 when redirecting logs if older PowerShell produces garbled output.

## Low Free RAM (1.5-2.7 GiB on 15.25 GiB host)
- Close heavy GUI browsers/apps before starting Docker Desktop, OpenTelemetry Demo (~3-6 GiB RAM), or local LLMs.
- Process RCAEval cases sequentially per partition (`metrics_long/<case>.parquet`), never concatenating all 13.4M rows in memory.

## Display-Attached RTX 3060 VRAM (~4.1-4.5 GiB free)
- Do not load embedding, reranker, and LLM models simultaneously.
- Use CPU fallback for classical ML, embeddings, or small test runs when free VRAM dips below model budget.

## Revision Mismatch in `downloader.py`
- `downloader.py` intentionally refuses to overwrite a different pinned `hf_revision`. Version `raw_dir` and `dataset_name` explicitly instead of deleting silently.

## `re1ob_productcatalogservice_cpu_3` Missing Values
- Known upstream RCAEval artefact: `*_load` and `*_error` only populated for first 63 s (`4,138/4,201` missing), alongside stale Sock Shop entity series (`carts`, `catalogue`, `front-end`, `orders`, `InboundPassthroughClusterIpv4`). Never silently drop; check `unsupervised_valid_only_diagnostic` vs `unsupervised_warning_only_diagnostic`.
