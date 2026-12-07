# Implementation checklist

- [x] Inspect the empty repository and inventory the Windows environment.
- [x] Establish the dedicated Neon schema, Alembic revisions, LangGraph checkpoint tables, and configuration.
- [x] Implement authenticated API routes, ownership checks, and bounded request handling.
- [x] Implement five LangGraph agents, the human interrupt, bounded refinement, and source URL fallback.
- [x] Implement durable jobs, checkpoint pause/resume, cancellation, and stored execution events.
- [x] Implement the responsive research workspace, library, evidence, reports, observatory, evaluation, and settings.
- [x] Implement deterministic evaluation and a clearly labeled reproducible offline corpus.
- [x] Add isolated backend, frontend, and production-browser tests.
- [x] Run the offline fixture suite, production build and browser tests, and inspect light, dark, and approval screenshots.
- [x] Verify generated Alembic SQL names only the application schema.
- [x] Retrieve and verify readable extraction from a live public HTTPS source.
- [x] Verify authenticated Keenable discovery returns source URLs for Axiom to fetch and extract.
- [x] Resume an existing timed-out job at its analysis checkpoint and verify the citation-backed report.
- [ ] Apply migrations and run durable persistence checks against the configured Neon database.
- [x] Enforce explicitly free OpenRouter routing and durable shared and per-user quotas.
- [ ] Verify the self-hosted HTTPS API and Vercel cookie/SSE behavior on the deployment origins.

