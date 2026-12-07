# Axiom Research

A private research workbench for turning a question into an inspectable, citation-backed report. Axiom gives a team of specialized agents a bounded assignment, pauses for approval, and records the evidence and execution history you need to review the result.

Research assistants often return a polished answer before the reader can see which sources were retrieved, what failed, or how claims were checked. Axiom makes those details part of the deliverable. It uses OpenRouter's verified free models for inference, Keenable for discovery, and one isolated Neon PostgreSQL schema for persistence.

## What you can do

- Frame a topic, define a scope, choose a depth, and supply URLs.
- Edit, approve, or reject a generated research plan before discovery begins.
- Follow the worker through an event-driven stage map and inspect timings, model tokens, tool calls, retries, and source retrieval failures.
- Inspect excerpts and review model judgments alongside the exact quotation checks that govern report citations.
- Pause and resume at durable checkpoints, cancel a project, and reopen completed research from the library.
- Read reports and download PDF, Markdown, and JSON. Run deterministic checks on a completed report or use the offline benchmark.
- Set model, generation, depth, search, light or dark theme, and animation preferences.

## Architecture

```mermaid
flowchart LR
    Browser["React / Vite workspace"] -->|"HTTPS, session cookie, SSE"| API["FastAPI"]
    API -->|"Ownership, jobs, events, reports"| Neon[("Neon · axiom_research")]
    Worker["Independent Python worker"] -->|"Queue, event trace, checkpoints"| Neon
    Worker --> Graph["LangGraph supervisor"]
    Graph -->|"Sequential structured prompts"| OpenRouter["OpenRouter free models"]
    Graph -->|"Search queries"| Search["Keenable REST API"]
    Graph -->|"Pinned HTTP(S) and Trafilatura"| Sources["Public source pages"]
    API --> Export["ReportLab / Markdown / JSON"]
```

```mermaid
flowchart TD
    Begin["Objective and scope"] --> Planning["Planning agent"]
    Planning --> Approval{"Human plan approval"}
    Approval -->|Reject| Rejected["Rejected"]
    Approval -->|Approve or approve edits| Discovery["Research agent"]
    Discovery --> Analysis["Analysis agent"]
    Analysis --> Verifier["Verification agent"]
    Verifier -->|Material gaps and discovery budget| Discovery
    Verifier -->|Ready or budget exhausted| Writer["Report-writing agent"]
    Writer --> Complete["Stored report and trace"]
```

| Agent | Responsibility and tools |
| --- | --- |
| Planning | Generates structured scope, questions, and queries through OpenRouter. |
| Research | Searches Keenable and retrieves and extracts selected public webpages. It records retrieval failures, deduplicates by resolved URL and content hash, and persists each round’s retrieval progress. |
| Analysis | Proposes evidence-backed claims, information gaps, comparisons, and bounded numerical comparisons. |
| Verification | Judges whether evidence supports each proposed claim and flags unsupported or contradictory findings. A separate exact-quotation check enforces citation integrity. |
| Writing | Selects supported claims for the summary and produces inference and limitations. The application builds references from collected records and computes arithmetic only when its operands appear in accepted quotations. |

The supervisor persists graph state in PostgreSQL and consumes jobs from durable project rows. A session-level advisory lock serializes the worker’s OpenRouter inference. If the process exits, its replacement picks up running records from stored checkpoints. The UI receives persisted events through SSE and polls as a fallback. Approval and pause release the worker to run other projects.

| Depth | Source cap | Model attempt cap | Research round cap |
| --- | ---: | ---: | ---: |
| Quick (default) | 4 | 4 | 1 |
| Standard | 6 | 6 | 2 |
| Deep | 8 | 6 | 2 |

The attempt cap includes retries and is persisted before requests. The worker uses bounded generation, compact excerpts, a conservative context, short prompts, and a per-project retrieval cache. Pause and cancel take effect at the next workflow or retrieval boundary, so an already-running model call may finish first.

If a free model is unavailable, times out, or hits a rate limit, the worker pauses the project. Use **Resume** to retry the same stage when inference is available. Prior approval, sources and completed steps remain in the LangGraph checkpoint. Invalid model output after evidence collection can still use the existing deterministic recovery and report its limitations.

**Stack**  React, TypeScript, Vite, Tailwind CSS, Motion, Lucide, TanStack Query, Recharts / FastAPI, LangGraph, Pydantic, SQLAlchemy, Alembic, Psycopg, HTTPX / Neon, OpenRouter, Keenable, Trafilatura, ReportLab / Docker Compose, GitHub Actions, Pytest, Vitest, Playwright.

A free OpenRouter API key is required only for live inference. Python direct dependencies and the npm dependency tree are pinned.

## Screenshots

The local design preview lets you inspect the interface without provisioning Neon. Its synthetic sample is labeled in the header. Open **Settings → Appearance** to switch themes, or choose **View sign-in** in the header.

```powershell
$env:VITE_DESIGN_PREVIEW = '1'
npm.cmd run dev --prefix frontend -- --host localhost --port 5173 --strictPort
```

Use a fresh PowerShell terminal for regular startup, or remove `VITE_DESIGN_PREVIEW` from the current terminal. The preview is available only in Vite development mode.

![Axiom Research command center with its research composer, workflow queue, and animated signal pathways](docs/screenshots/overview-light.png)

[Sign-in](docs/screenshots/sign-in.png) · [Dark mobile overview](docs/screenshots/overview-dark-mobile.png) · [Plan approval](docs/screenshots/workspace-approval.png)

## Windows PowerShell setup

Use Python 3.13, Node 24, and Git. From the repository root, create the ignored environment file and copy the generated secret into `APP_SECRET_KEY`.

```powershell
Copy-Item .env.example .env
py -3.13 -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd ci --prefix frontend
Copy-Item frontend\.env.example frontend\.env.local
```

Set `DATABASE_URL` to the **direct Neon connection string** with SSL enabled. Use a runtime role with access restricted to Axiom where possible. The role applying the first migration must be able to create `axiom_research` in the database or own a schema prepared by your database administrator. Keep `DATABASE_SCHEMA=axiom_research`. Alembic tracks its version inside that schema. Psycopg starts its checkpoint connection with a search path containing only `axiom_research`. Use a direct endpoint because the worker holds a session-level lock. [Neon direct and pooled connections](https://neon.com/docs/connect/connection-pooling)

Initialize the schema and checkpointer from the repository root:

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m axiom.migrate
Pop-Location
```

Open three PowerShell terminals in the repository root.

```powershell
# API
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn axiom.api:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
# Durable research worker
Set-Location backend
..\.venv\Scripts\python.exe -m axiom.worker
```

```powershell
# Frontend
npm.cmd run dev --prefix frontend -- --host localhost
```

Open [Axiom Research locally](http://localhost:5173), create an account, and check **System health**. Use `localhost` consistently for both the browser URL and `VITE_API_URL` so the session cookie works. To try the workflow before connecting OpenRouter, start **Evaluation lab → Run offline fixture** and approve its plan. The fixture still uses Neon and the worker for application storage and execution.

### Search and OpenRouter

Create a key on [Keenable](https://app.keenable.ai) and set `KEENABLE_API_KEY` in the ignored backend `.env`. Keep the account on its free allowance without adding a payment method. The standard allowance is 100,000 requests per month at 10 requests per second per organization. Some signup email domains receive 1,000 requests per month without a card. The health check spends one search request. If discovery is unavailable, supply public URLs and turn off **Enable Keenable discovery**. Discovery and extraction failures appear in the workspace and report. [Keenable pricing and restrictions](https://docs.keenable.ai/pricing)

Put `OPENROUTER_API_KEY` in the backend's ignored `.env`. Restart the API and worker after changing the key or model configuration. Never add it to Vercel, browser storage, or a `VITE_` variable. OpenRouter is the sole inference endpoint, so model requests leave the backend and go to OpenRouter with the minimal prompt and evidence needed for each stage.

- `OPENROUTER_MODEL` and `OPENROUTER_ALTERNATIVE_MODEL` select explicitly free model IDs. Axiom checks the public catalog for zero pricing and JSON support, disables fallback routing, and requests zero maximum prices for input tokens, output tokens, and per-request charges. It pauses when a configured option becomes unavailable.
- `OPENROUTER_USER_DAILY_LIMIT` defaults to 12. `OPENROUTER_GLOBAL_DAILY_LIMIT` defaults to 45 across the application. Both are capped at 50, and both counters reset at midnight UTC. The counters reserve each outbound inference request atomically in Neon, including failed attempts that OpenRouter may count against its free quota. They do not measure activity from other projects or keys on the same account.
- `OPENROUTER_TIMEOUT_SECONDS` defaults to 90. Requests use capped input and per-stage output budgets, with a single inference call in flight. The API and worker need outbound HTTPS access to `openrouter.ai`.

[OpenRouter free model limits](https://openrouter.ai/collections/free-models) and [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

### API

Development OpenAPI is available at [FastAPI docs](http://localhost:8000/docs). Mutating requests require the configured frontend `Origin`. API responses use the authenticated session cookie.

| Endpoint | Use |
| --- | --- |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout` | Account and session lifecycle |
| `GET /me`, `PUT /settings` | Identity and preferences |
| `GET /health`, `GET /metrics` | Provider connectivity and user-owned usage |
| `GET /projects`, `POST /projects` | Search/list or create a durable research job |
| `GET /projects/{id}`, `PATCH /projects/{id}`, `DELETE /projects/{id}` | Inspect, rename, or remove research |
| `POST /projects/{id}/actions` | Approve, reject, pause, resume, or cancel |
| `GET /projects/{id}/events` | Credentialed SSE, with event IDs and reconnect cursors |
| `GET /projects/{id}/export/{pdf,md,json}` | Download the stored completed report |
| `GET /benchmark`, `POST /projects/{id}/evaluate` | Inspect benchmark metadata or evaluate a completed report |

### Evaluation methodology

Deterministic evaluation measures quote-to-reference integrity, coverage of the source set, excluded unsupported claims and contradictions, report sections, workflow completion, tool outcomes, failures, and observed agent latency. The **Evidence** view exposes the verifier’s separate model judgments, including its stated reasons. These judgments use the supplied excerpts and may miss errors or context that sits outside them.

The offline corpus is a fictional two-room lighting exercise with one reference passage, two supported measurements, one intentionally contradictory candidate, and a deterministic difference calculation. It replaces live model outputs and HTTP retrieval with explicit fixture adapters. The graph, approval boundary, evidence validation, export, and evaluation code still execute. Fixture events and reports carry a synthetic label. [Benchmark dataset](backend/axiom/fixture.py)

### Automated verification

```powershell
Push-Location backend
..\.venv\Scripts\python.exe -m pytest -q
# After applying migrations, on a development Neon database:
$env:AXIOM_NEON_INTEGRATION = '1'
..\.venv\Scripts\python.exe -m pytest -q -k neon_persistence
Remove-Item Env:AXIOM_NEON_INTEGRATION
# With the API and worker running, and a free OpenRouter model available:
$env:AXIOM_LIVE_API_URL = 'http://localhost:8000'
..\.venv\Scripts\python.exe -m pytest -q tests/test_live.py
Remove-Item Env:AXIOM_LIVE_API_URL
Pop-Location

npm.cmd test --prefix frontend
$env:VITE_API_URL = 'http://localhost:8000'
npm.cmd run build --prefix frontend
Push-Location frontend
npx.cmd playwright install chromium
$env:AXIOM_TEST_DIST = '1'
npm.cmd run e2e
Pop-Location
```

The browser suite serves the actual Vite build and intercepts backend requests with labeled test data. The opt-in Neon test reopens PostgreSQL checkpoints and tests persistence and ownership. The opt-in live test runs against a real API and worker and verifies that a public source provides the cited excerpts. Each integration test creates disposable accounts and projects in the Axiom schema. Use a development deployment for these tests.

To exercise live discovery as well, run the live test with the following values for the local Axiom instance on ports 8014 and 5174. This starts with an empty source list and requires a recorded Keenable call and a citation tied to retrieved evidence.

```powershell
Push-Location backend
$env:AXIOM_LIVE_API_URL = 'http://localhost:8014'
$env:AXIOM_LIVE_ORIGIN = 'http://localhost:5174'
$env:AXIOM_LIVE_DISCOVERY = '1'
..\.venv\Scripts\python.exe -m pytest -q tests/test_live.py
Remove-Item Env:AXIOM_LIVE_API_URL,Env:AXIOM_LIVE_ORIGIN,Env:AXIOM_LIVE_DISCOVERY
Pop-Location
```

The local run passed 18 Pytest, three Vitest, and three Playwright checks. Two infrastructure tests were skipped. The fixture verified two of two citation quotations, excluded the controlled contradiction, and computed an 8 kWh difference. Axiom also retrieved and extracted 6,957 characters from the live [Python virtual environments tutorial](https://docs.python.org/3/tutorial/venv.html).

The production browser test sampled 30 frames in Chrome after the overview entrance transition. The longest sampled interval was 17.2 ms, with zero additional layout passes. This is a local sample for the overview ambient animation.

## Deployment

For the Vercel Hobby and Render Free deployment, use the [Render deployment guide](DEPLOYMENT.md).

### Self-host the API and worker

Allow outbound HTTPS from the API and worker to OpenRouter and Keenable. Set both API keys only in the backend environment.

On the HTTPS backend host, provide the same `.env` with `APP_ENV=production`, the production frontend origin, the direct Neon URL, and independent secrets. Build and initialize before starting services:

```sh
docker compose build
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m axiom.migrate
docker compose up -d
```

Terminate TLS at an existing reverse proxy on the backend host. Forward the API to `127.0.0.1:8000`, disable response buffering and compression for SSE, and keep proxy read timeouts above 90 seconds. For example, with nginx inside the HTTPS virtual host:

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_cache off;
    gzip off;
    proxy_read_timeout 120s;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $remote_addr;
    client_max_body_size 32k;
}
```

### Vercel frontend

Use the [deployment guide](DEPLOYMENT.md) for the exact Render and Vercel settings, including the same-origin API rewrite and custom domain allowlist.

## Security and limits

- Argon2id password hashes, hashed opaque sessions, strict origin checks, auth and mutation rate limits, bounded request bodies, and project ownership checks protect the API. Production cookies require HTTPS.
- Source retrieval checks schemes, ports, and every DNS address. It connects to a validated address with the original hostname for TLS and revalidates each redirect. Add network-level egress restrictions on deployments that share a sensitive LAN.
- Retrieved content is untrusted. Agents receive bounded JSON data and fixed tool permissions. Only the research node can fetch URLs, and its inputs pass through the same URL policy. The report reader renders text as escaped React content.
- Citation integrity proves that an excerpt exists in the collected evidence. Source quality, semantic entailment, representativeness, and adversarial text still need human review.
- HTML and plain text are supported. Paywalls, PDFs, JavaScript-only pages, some anti-bot protections, and complex tables may limit extraction. The PDF export uses built-in fonts with limited Unicode coverage.
- Jobs are sequential. A long request can delay queued work, and a worker crash can replay an unfinished operation within the remaining budget.
- A running worker polls Neon for jobs. Stop idle development services when you want to conserve your project’s compute allowance.
- This deployment has no email service. Account verification, password reset by email, and organization sharing are outside its scope.

[Implementation and verification checklist](IMPLEMENTATION.md)

