---
title: OpsWeave API
emoji: "🔍"
colorFrom: blue
colorTo: green
sdk: docker
app_port: 8000
license: mit
---

# OpsWeave Read-Only API (Hugging Face Spaces Docker Blueprint)

Deploy this repository's `docker/api/Dockerfile` as a free Docker Space with:

- `OPSWEAVE_ENV=production`
- `OPSWEAVE_PUBLIC_DEMO_READONLY=true`
- `OPSWEAVE_SEED_DEMO_SAMPLES=true`
- `OPSWEAVE_ALLOW_REMOTE_LLM=false`
- `OPSWEAVE_CORS_ORIGINS=https://opsweave-one.vercel.app`
