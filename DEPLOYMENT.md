# Deploy Axiom Research

The deployed application uses Vercel Hobby for the frontend, Render Free for FastAPI and its embedded worker, Neon Free for durable state, OpenRouter free models for inference, and Keenable for discovery. Vercel Hobby is for personal or non-commercial use. [Vercel terms](https://vercel.com/legal/terms) [Render Free](https://render.com/docs/free)

## 1. Create a free Keenable API key

Create a key in the [Keenable console](https://app.keenable.ai). Keep the account on its free allowance without adding a card or enabling top-ups. The standard allowance is 100,000 requests per month at 10 requests per second per organization. Some privacy and disposable email domains receive 1,000 requests per month without a card. Check the allowance shown in your console. Search and fetch share it, though Axiom uses Keenable only for discovery. Axiom fetches the publisher pages directly. The health panel spends one request per check. [Pricing](https://docs.keenable.ai/pricing) [Rate limits](https://docs.keenable.ai/rate-limits)

## 2. Render Dashboard

On the existing service, save `KEENABLE_API_KEY` before deploying the updated backend. Remove `SEARXNG_BASE_URL` and `SEARXNG_BEARER_TOKEN` once the new deployment is healthy. Keep the existing Neon database and session key.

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

Docker paths are relative to the root directory above. Use the exact assigned Render URL. If the service name is unavailable, update the public upstream URL in `frontend/vercel.json` before deploying Vercel. [Render monorepo settings](https://render.com/docs/monorepo-support) [Render deploy lifecycle](https://render.com/docs/deploys)

| Environment variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | Copy the existing direct value from the ignored `.env`, or choose **Connect** in the Neon dashboard and turn connection pooling off. Use TLS (`sslmode=require` or stronger). The worker holds a session-level lock. |
| `DATABASE_SCHEMA` | `axiom_research` |
| `APP_SECRET_KEY` | Copy the existing value from the ignored `.env`. Keep the same key for existing sessions. |
| `FRONTEND_ORIGIN` | Copy the exact production HTTPS URL from the Vercel project's Domains page, without a trailing slash. Use the stable project domain. |
| `CUSTOM_FRONTEND_ORIGIN` | Set the exact custom HTTPS origin, for example `https://research.example.org`. If multiple custom aliases serve the app directly, list them separated by commas. Omit any alias that only redirects. |
| `OPENROUTER_API_KEY` | Copy the existing value from the ignored `.env`, or generate a replacement from [OpenRouter Keys](https://openrouter.ai/settings/keys). |
| `OPENROUTER_MODEL` | `recursive/flint-v1.1:free` was used in live verification. Keep the existing default if it is currently available and verified free. |
| `OPENROUTER_ALTERNATIVE_MODEL` | `liquid/lfm-3-1.7b:free` passed the catalog and connectivity check. Keep your existing alternative if it is currently available and verified free. |
| `OPENROUTER_USER_DAILY_LIMIT` | `12` |
| `OPENROUTER_GLOBAL_DAILY_LIMIT` | `45` |
| `OPENROUTER_TIMEOUT_SECONDS` | `90` |
| `KEENABLE_API_KEY` | Free API key from the Keenable console. Set only on Render. |
| `PORT` | Leave unset. Use Render's assigned value (default 10000). |

See [.env.production.example](.env.production.example) for a copyable template. Add secrets through the Render environment controls. Axiom checks the configured free model catalog and price limits during inference. Availability can change, and a free model can reject or return unusable structured output. [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

## 3. Vercel

Create a Hobby project for the same repo with **Vite**, root `frontend`, production branch `main`, build command `npm run build`, and output `dist`. Use the default dependency install with the checked-in lockfile. Set the following variable for the Production environment and build again after changing it:

```env
VITE_API_URL=/api
```

The external rewrite in `frontend/vercel.json` forwards `/api/*` to `https://autonomous-research-platform-v56c.onrender.com` before the SPA fallback. This gives the browser a same-origin API and preserves its existing Secure, HttpOnly, SameSite=Lax session cookie. Leave preview environments disconnected from production unless you explicitly configure a trusted preview origin. Put only public configuration in Vercel. The current SSE endpoint closes after about 90 seconds; the browser reconnects and the workspace polls when streaming is unavailable. Verify that both work through the deployed rewrite. [Vercel external rewrites](https://vercel.com/docs/routing/rewrites) [Vercel proxy limits](https://vercel.com/docs/limits)

## 4. Verify the deployment

Axiom issues a browser-session cookie with no persistent expiry and enforces a 12-hour absolute lifetime on the server. Browsers that restore session cookies can resume the same session within that window. Logout revokes the server session immediately. Users with an older persistent cookie need to sign in again after deploying this change.

1. Check `GET /healthz` on Render and `GET /api/ready` on the frontend hostname. Readiness should report that Neon is connected and migrations are ready.
2. Open the custom frontend domain in a browser. Check that the sign-in page shows startup connection status. Confirm that refreshing and navigating retain an active session, a fresh browser context opens at sign-in, and logout invalidates the session. In the browser Network panel, sign-in should call `/api/auth/login` on the frontend domain with the exact browser `Origin`. A 403 with `Request origin is not authorized.` means the Origin received by Render is missing or absent from its explicit allowlist. Verify `CUSTOM_FRONTEND_ORIGIN` for the final hostname after redirects and redeploy Render. Keep the same-origin rewrite and session security settings.
3. In **System health**, check that Keenable is connected. Start research with discovery enabled and an empty source list, approve the plan, and confirm the trace includes `keenable.search`. Verify that report citations refer to extracted evidence and export the PDF.
4. On an isolated deployment, the live test exercises registration, approval, discovery, citation checks, and PDF export.

```powershell
$env:AXIOM_LIVE_API_URL = 'https://research.example.org/api'
$env:AXIOM_LIVE_ORIGIN = 'https://research.example.org'
$env:AXIOM_LIVE_DISCOVERY = '1'
Push-Location backend
..\.venv\Scripts\python.exe -m pytest tests/test_live.py -q
Pop-Location
Remove-Item Env:AXIOM_LIVE_API_URL, Env:AXIOM_LIVE_ORIGIN, Env:AXIOM_LIVE_DISCOVERY
```

Render Free spins down after 15 minutes without inbound traffic. The first API request after idle can take about a minute. Axiom renders the sign-in screen with backend connection status while checking the session. If search calls hit the allowance, experience rate limiting, or time out, the report records the issue and can still use supplied public URLs. [Render Free](https://render.com/docs/free)
