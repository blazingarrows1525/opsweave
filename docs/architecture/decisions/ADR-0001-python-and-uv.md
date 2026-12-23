# ADR-0001: Python 3.12 and `uv` Package Management
- **Date:** 2026-12-23 | **Status:** Accepted
- **Context:** Host has system Python 3.10.11 and `uv 0.11.17` with CPython 3.12.13/3.13.13. `scikit-learn 1.10.0`, `scipy 1.18.1`, and `networkx 3.7` require `>=3.12`.
- **Decision:** Pin `requires-python = ">=3.12,<3.14"` and use `uv` with committed `uv.lock`.
- **Rejected:** Python 3.10 (incompatible with current scientific stack), Python 3.13/3.14 (Windows ML wheel lag risk), raw `pip`.