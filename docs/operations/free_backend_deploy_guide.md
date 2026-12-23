# Free Backend Deployment, PyPI Publishing & Dependabot Guide

Your **Vercel Command Centre** (`https://opsweave-one.vercel.app`) is already live using the read-only static release snapshot (`frontend/public/demo/`, `600.7 KiB`). Follow any step below when you want a live dynamic backend, PyPI package, or local Docker run.

---

## Option A — Hugging Face Spaces (Free Docker CPU, Recommended)

1. Go to `https://huggingface.co/new-space`.
2. Name: `opsweave-api` | License: `MIT` | SDK: **Docker** | Template: **Blank** | Hardware: **CPU basic (free)**.
3. Upload/connect this repository's `docker/api/Dockerfile`, `src/`, `docs/runbooks/`, `experiments/`, `configs/`, `examples/`, `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE` (or push via Git remote to the Space).
4. In Space **Settings → Variables and secrets**, add:
   - `OPSWEAVE_ENV=production`
   - `OPSWEAVE_PUBLIC_DEMO_READONLY=true`
   - `OPSWEAVE_SEED_DEMO_SAMPLES=true`
   - `OPSWEAVE_ALLOW_REMOTE_LLM=false`
   - `OPSWEAVE_CORS_ORIGINS=https://opsweave-one.vercel.app,https://opsweave-blazingarrows1525s-projects.vercel.app`
5. Wait for build, then test `https://<user>-opsweave-api.hf.space/api/v1/health`.

## Option B — Render Free Web Service (`render.yaml`)

1. Sign in at `https://dashboard.render.com` → **New → Blueprint**.
2. Select `blazingarrows1525/opsweave` (Render auto-reads [render.yaml](../../render.yaml)).
3. Click **Apply** and wait for health check `/api/v1/health` to turn green.

## Step 2 — Connect Your Live Backend to Vercel

1. Open `https://vercel.com/blazingarrows1525s-projects/opsweave/settings/environment-variables`.
2. Add `NEXT_PUBLIC_API_BASE_URL` = `<your-backend-https-url>` (no trailing slash) for **Production**.
3. Trigger a redeploy in Vercel (or open `/settings` inside `https://opsweave-one.vercel.app` and paste the backend URL to test immediately without redeploying!).

---

## Option C — Local Docker Desktop Test (`E12` Prep)

1. Open **Docker Desktop** (free RAM recommendation: `>= 4 GiB` free for `core`, `>= 5 GiB` for `full-demo`).
2. In PowerShell at repo root:
   ```powershell
   $env:OPSWEAVE_API_KEY_VIEWER = "dev-viewer-key-local"
   $env:OPSWEAVE_API_KEY_ANALYST = "dev-analyst-key-local"
   $env:OPSWEAVE_API_KEY_ADMIN = "dev-admin-key-local"
   docker compose --profile core up --build -d
   curl.exe http://127.0.0.1:8000/api/v1/health
   ```
3. Clean shutdown: `docker compose --profile core down`.

---

## Option D — PyPI Trusted Publishing (Zero API Tokens)

1. Create an account on `https://pypi.org` → **Your account → Publishing → Add a new pending publisher**:
   - PyPI Project Name: `opsweave`
   - Owner: `blazingarrows1525` | Repository: `opsweave` | Workflow: `release.yml` | Environment: `pypi`.
2. Push tag `v0.1.1` (after checking `release.yml` publish job if added).

---

## Open Dependabot PRs Triage (Checked 2026-12-23)

All 8 Dependabot PRs are **major** version bumps — review changelogs before merging:
- **CI actions (superseded):** `#1` (`setup-node` 4→7), `#2` (`setup-uv` 5→7), `#3` (`checkout` 4→7) only touch `ci.yml`; the same bumps are applied to `ci.yml` and `release.yml` together.
- **Review breaking changes first (major JS bumps):** `#4` (`next` 15→16), `#5` (`lucide-react` 0.475→1.94), `#6` (`@xyflow/react` 12→13), `#7` (`echarts` 5→6), `#8` (`@types/node` 22→26).
