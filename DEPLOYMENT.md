# Axiom Research on Render Free

This deployment is for a personal portfolio or hobby project. It uses Vercel Hobby for the browser app, one Render Free Web Service for FastAPI and one research worker thread, Neon Free for durable state, free OpenRouter inference, and SearXNG on an existing always-on machine. Keep all accounts on their free plans without billing details or trial credits. Existing hardware, power, and internet access are prerequisites for hosting search this way. [Render Free](https://render.com/docs/free) · [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Neon plans](https://neon.com/pricing) · [OpenRouter free models](https://openrouter.ai/collections/free-models)

## Runtime and limits

Render Free provides **512 MB and 0.1 CPU**. The API and worker share one Python process, including the graph imports and database connection pool. The worker executes one job at a time, including during overlapping deploys, using its existing Neon advisory lock. The container limits concurrent password hashing to one and synchronous request handlers to six. Model inference runs remotely through free OpenRouter endpoints.

Keep SearXNG outside Render. SearXNG would add a second Python runtime and compete with Argon2 password verification, page extraction, and PDF rendering for memory and the same 0.1 CPU. This is the resource contention the split avoids. A combined peak has not been measured. A second Render Free service would share the 750 monthly instance hours and cannot receive private network traffic, so it is not the baseline. [Render compute plans](https://render.com/docs/compute-plans) · [Render Free limitations](https://render.com/docs/free)

Render can sleep after 15 minutes without inbound traffic and can restart an instance at any time. A fresh browser request wakes it. Background execution pauses while the service is asleep. The application takes no steps to defeat idling. PostgreSQL retains queued jobs, user approval, artifacts, and LangGraph checkpoints. A replacement worker takes the lock and recovers a running job. A step interrupted before its checkpoint may replay external requests. Free daily inference counters still charge attempts, and the worker releases the interrupted step’s per-project reservation when its checkpoint has not advanced. Free provider capacity can still delay research.

Startup runs Alembic and LangGraph schema setup under a separate advisory lock before starting Uvicorn. Both target only `axiom_research`. The container uses ephemeral local storage and needs no volume. On shutdown the worker stops claiming work and exits at a checkpoint boundary when possible. A forced shutdown relies on checkpoint recovery.

## 0. Publish the reviewed source to GitHub

Run these commands from Windows PowerShell. This checkout is on `main` with `origin` already configured. The read-only remote check found no `main` branch. Confirm the destination and ignored files before staging.

```powershell
Set-Location 'C:\Users\Administrator\Documents\GitHub\autonomous-research-platform'
git remote get-url origin
git status --short --branch
git check-ignore .env .env.production .env.render frontend/.env.local
git add -- .gitignore .env.example .env.production.example .github DEPLOYMENT.md IMPLEMENTATION.md README.md backend compose.yaml docs frontend infra
git diff --cached --name-only
git diff --cached --check
```

Expect the remote to be `https://github.com/isle27/autonomous-research-platform.git`. The staged list should include the `.example` files and should exclude private environment files, `.venv`, `node_modules`, and build output. If Git reports missing author details, set those for this checkout using `git config user.name` and `git config user.email` with your GitHub name and email. After reviewing the staged changes:

```powershell
git commit -m "Prepare Axiom Research for Render Free deployment"
git push -u origin main
git status --short --branch
```

Complete any Git Credential Manager browser sign-in prompt. If Git rejects the push because the remote already has commits, inspect the remote branch and reconcile its history before pushing. Avoid force-pushing. [GitHub instructions for publishing an existing project](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=windows)

## 1. Put SearXNG behind authenticated HTTPS

Use the existing SearXNG host. Preserve the repository’s JSON-enabled `infra/searxng/settings.yml`. SearXNG must listen on loopback, for example at `127.0.0.1:8080`. With Docker Compose on that host, start only search with `docker compose up -d searxng`. On the existing Windows installation, run `.\.venv\Scripts\python.exe .\infra\searxng\start_windows.py` from the repository root. On a fresh Windows search host, follow the README’s backend setup and run that command with `--install` the first time. Set the existing `SEARXNG_SECRET` on the search host. This is SearXNG's own service secret and is separate from the gateway token.

If the machine already has an authenticated HTTPS reverse proxy, map its `GET /search` to the local SearXNG endpoint and require the same bearer token as Render. Otherwise, install Caddy and Tailscale on the existing host and select Tailscale’s free Personal plan. Funnel is available on Personal and provides a public HTTPS URL for the **authenticated gateway**. Keep the tunnel pointed at Caddy on port 8180. Port 8080 remains local. [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) · [Tailscale pricing](https://tailscale.com/pricing) · [Caddy installation](https://caddyserver.com/docs/install)

PowerShell, from the repository root on the search host:

```powershell
# For initial setup, generate the gateway token and copy it for Render.
$gatewayBytes = New-Object byte[] 32
$gatewayRandom = [Security.Cryptography.RandomNumberGenerator]::Create()
try { $gatewayRandom.GetBytes($gatewayBytes) } finally { $gatewayRandom.Dispose() }
$env:SEARXNG_BEARER_TOKEN = [BitConverter]::ToString($gatewayBytes).Replace('-', '')
Set-Clipboard -Value $env:SEARXNG_BEARER_TOKEN
caddy validate --adapter caddyfile --config infra/searxng/Caddyfile.render
caddy run --adapter caddyfile --config infra/searxng/Caddyfile.render
```

Keep the same private token in a protected service environment for unattended restarts. In another terminal, after enrolling the machine in Tailscale:

```powershell
tailscale funnel --bg 8180
tailscale funnel status
```

Approve Funnel activation in the Tailscale console if prompted. Put the HTTPS URL from Funnel into Render’s `SEARXNG_BASE_URL` and the copied token into `SEARXNG_BEARER_TOKEN`. Test from outside the search machine. The same request without a token should return 404, and the authorized request should return actual result URLs.

```powershell
$searchUrl = 'https://YOUR_SEARCH_HOST.ts.net'
curl.exe -i "$searchUrl/search?q=Python&format=json"
$token = [System.Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'SearXNG bearer token')).Password
(Invoke-RestMethod "$searchUrl/search?q=Python&format=json" -Headers @{Authorization="Bearer $token"}).results |
    Select-Object -First 3 title,url
Remove-Variable token
```

## 2. Render Dashboard

Connect a Git repository containing the reviewed branch. This checkout has no commits yet. Review and commit the application before linking it to Render. The table assumes the initial deployment branch will be `main`.

| Field | Enter |
| --- | --- |
| Service type | Web Service |
| Service name | `axiom-research-api` |
| Language / Runtime | Docker |
| Branch | `main` |
| Region | Frankfurt (Germany), near the existing Neon database in London |
| Root Directory | `backend` |
| Instance Type | Free |
| Docker Build Context Directory | `.` |
| Dockerfile Path | `./Dockerfile.render` |
| Docker Command | Leave empty. Uses the image CMD. |
| Health Check Path | `/healthz` |
| Build Command | Leave empty / Docker-managed. |
| Pre-Deploy Command | Leave empty. Free Web Services do not support it. |
| Environment Variables | Use the table below. |
| Secret Files | Leave empty. |
| Auto-Deploy | Off. Deploy a reviewed commit manually. |
| Build Filters | Leave included and ignored lists empty. |

Docker paths are relative to the root directory above. Use the exact assigned Render URL. If the service name is unavailable, update the public upstream URL in `frontend/vercel.json` before deploying Vercel. [Render monorepo settings](https://render.com/docs/monorepo-support) · [Render deploy lifecycle](https://render.com/docs/deploys)

| Environment variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | Copy the existing direct value from the ignored `.env`, or choose **Connect** in the Neon dashboard and turn connection pooling off. Use TLS (`sslmode=require` or stronger). The worker holds a session-level lock. |
| `DATABASE_SCHEMA` | `axiom_research` |
| `APP_SECRET_KEY` | Copy the existing value from the ignored `.env`. Keep the same key for existing sessions. |
| `FRONTEND_ORIGIN` | Copy the exact production HTTPS URL from the Vercel project's Domains page, without a trailing slash. Use the stable project domain. |
| `CUSTOM_FRONTEND_ORIGIN` | Leave unset initially. When adding a custom domain, enter the exact HTTPS frontend origin. |
| `OPENROUTER_API_KEY` | Copy the existing value from the ignored `.env`, or generate a replacement from [OpenRouter Keys](https://openrouter.ai/settings/keys). |
| `OPENROUTER_MODEL` | `baidu/ernie-5.5-flash-preview:free` |
| `OPENROUTER_ALTERNATIVE_MODEL` | `liquid/lfm-3-1.7b:free` |
| `OPENROUTER_USER_DAILY_LIMIT` | `12` |
| `OPENROUTER_GLOBAL_DAILY_LIMIT` | `45` |
| `OPENROUTER_TIMEOUT_SECONDS` | `90` |
| `SEARXNG_BASE_URL` | Actual HTTPS gateway URL from step 1 |
| `SEARXNG_BEARER_TOKEN` | Same token used by the SearXNG gateway |
| `PORT` | Leave unset. Use Render’s assigned value (default 10000). |

See [.env.production.example](.env.production.example) for a copyable template. Add secrets through the Render environment controls. Keep the local `.env` as it is. Axiom checks the configured free model catalog and price limits during inference. Availability can change, and a free model can reject or return unusable structured output. [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

## 3. Vercel

Create a Hobby project for the same repo with **Vite**, root `frontend`, production branch `main`, build command `npm run build`, and output `dist`. Use the default dependency install with the checked-in lockfile. Set the following variable for the Production environment and build again after changing it:

```env
VITE_API_URL=/api
```

The external rewrite in `frontend/vercel.json` forwards `/api/*` to `https://autonomous-research-platform-v56c.onrender.com` before the SPA fallback. This gives the browser a same-origin API and preserves its existing Secure, HttpOnly, SameSite=Lax session cookie. Leave preview environments disconnected from production unless you explicitly configure a trusted preview origin. Put only public configuration in Vercel. The current SSE endpoint closes after about 90 seconds; the browser reconnects and the workspace polls when streaming is unavailable. Verify that both work through the deployed rewrite. [Vercel external rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel proxy limits](https://vercel.com/docs/limits)

## 4. Validate before publishing

The production-mode Windows smoke test verified secure sessions, the origin guard, Neon readiness, real local SearXNG results, a free OpenRouter JSON request, and a separate fixture workflow through PDF export. Startup migrations ran twice. The production frontend build and the eight browser contract checks passed. A lightweight native Windows sample peaked at 163.7 MiB and used 3.17 CPU seconds over 12.87 wall seconds. These are host measurements.

After the planning fix, the live Windows run completed in 232 seconds using free OpenRouter inference, human approval, SearXNG discovery, and real source extraction. It paused on an upstream rate limit during verification, resumed the same project after the cooldown, verified citation quotations against stored excerpts, and exported a PDF. The regular backend regression suite passed 32 tests. Docker and a Linux runtime were unavailable, so the capped container, forced container restart, deployed Vercel proxy, and remote search gateway still need verification. Treat the following checks as release gates.

Use a disposable verification account and project. Existing records are never needed as test data. Before the constrained run, create an ignored `.env.render` from the production template and fill it with the intended Neon values, search URL, and gateway token. Start a local runtime with Docker in Linux container mode:

```powershell
docker build --file backend/Dockerfile.render --tag axiom-render:local backend
docker run --detach --name axiom-render-smoke --cpus 0.1 --memory 512m --memory-swap 512m --env-file .env.render --env PORT=10000 --publish 127.0.0.1:18014:10000 axiom-render:local
docker logs axiom-render-smoke
Invoke-RestMethod http://localhost:18014/healthz
Invoke-RestMethod http://localhost:18014/ready
docker stats --no-stream axiom-render-smoke
```

Measure idle, concurrent login and research, extraction, and PDF export. Record the peak memory and CPU observed over the run, plus `docker inspect --format '{{.State.OOMKilled}} {{.RestartCount}}' axiom-render-smoke`. The loopback HTTP endpoint is sufficient for the public probes. Browser auth should be verified through HTTPS, such as the Vercel preview or a trusted local HTTPS reverse proxy. Do not infer success at the resource cap from an unconstrained Windows run.

After deploying a reviewed build, open the production Vercel URL, sign in and reload, verify the three connections in Settings, and run a real discovery project through approval, evidence extraction, and PDF export. Confirm that discoveries use SearXNG, references match the collected evidence, and the trace identifies OpenRouter. The documented live test uses the same-origin path:

```powershell
Set-Location backend
$env:AXIOM_LIVE_API_URL = 'https://YOUR_VERCEL_PROJECT.vercel.app/api'
$env:AXIOM_LIVE_ORIGIN = 'https://YOUR_VERCEL_PROJECT.vercel.app'
$env:AXIOM_LIVE_DISCOVERY = '1'
$env:AXIOM_LIVE_RESUME_ON_RATE_LIMIT = '1'
..\.venv\Scripts\python.exe -m pytest -q tests/test_live.py
Remove-Item Env:AXIOM_LIVE_API_URL,Env:AXIOM_LIVE_ORIGIN,Env:AXIOM_LIVE_DISCOVERY,Env:AXIOM_LIVE_RESUME_ON_RATE_LIMIT
```

To check recovery in the disposable environment, stop any other worker using the test database, approve a test project, wait until the first research step starts, and then run `docker restart --time 1 axiom-render-smoke`. After startup, confirm the same project records a recovery event, retains its previous plan and approval artifacts, and exports its report. A separate idle-cycle check on Render uses a real browser visit after the service sleeps. Do not add a keep-alive job.

### Troubleshooting

- **Invalid Render configuration** — Read the setting named in the startup log and correct it under **Environment**. Enter just the value in each field. For `DATABASE_URL`, copy the direct Neon URI with pooling off and TLS on. Omit any surrounding quotes or the `psql` command shown by Neon. For `FRONTEND_ORIGIN`, use the exact Vercel HTTPS origin without a trailing slash. For `SEARXNG_BASE_URL`, use the public HTTPS gateway rather than the local SearXNG listener. Set the matching `SEARXNG_BEARER_TOKEN` separately. Leave `PORT` unset on Render.
- **Cold start or 503** — Check Render logs and `/healthz`, then `/ready`. If configuration validation passes but database startup fails, check Neon connectivity and permissions in `axiom_research`. Keep the Alembic revision table and LangGraph version tables intact.
- **Sign-in loops or 403** — Check the app’s browser requests go to `/api` on the Vercel origin and that the exact origin is configured in Render. Check the response sets the Secure session cookie and the next `/api/me` request sends it. Never expose the key or loosen the cookie policy to work around a wrong upstream URL.
- **Search unavailable** — Check the SearXNG host, Caddy, Funnel, token, JSON output, and upstream engines in that order. Keep the search host available for discovery. A failed search is reported in the workflow.
- **Inference paused** — Check the free catalog, Settings quota, and project trace. Resume from the checkpoint after the recorded retry time or once a verified free model is available.
- **Worker appears inactive** — Check Render logs and Neon connectivity. A local development worker using the same database can hold the shared worker lock. Stop it when switching ownership to Render.
- **Resource or free allowance exhausted** — Check Render usage and process metrics. Free services may suspend or slow down. Verify the peak under the cap before relying on the deployment.

### Rollback

Turn off auto-deploy before changing environments. Roll back Render to a previous successful, schema-compatible image or manually deploy a reviewed compatible commit. Roll back Vercel to the matching production deployment. Keep Neon, the session secret, and the search gateway unchanged. Do not run migration downgrades, change schema ownership, or restore a database snapshot over current records as part of a routine application rollback. [Render rollbacks](https://render.com/docs/rollbacks)
