import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from threading import BoundedSemaphore, Event, Thread
from uuid import uuid4

import httpx
from anyio.to_thread import current_default_thread_limiter
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from . import fixture, openrouter, quota, reporting
from .config import StorageNotConfigured, settings
from .contracts import LIMITS, Plan, Preferences, ResearchInput, Short
from .db import artifacts, datasets, engine, evaluations, event, events, projects
from .db import rate_limits, sessions, users
from .worker import WORKER_LOCK, run, transition

COOKIE = "axiom_session"
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=32_768, parallelism=2)
DUMMY = PASSWORDS.hash(secrets.token_hex(32))
TERMINAL = {"completed", "failed", "cancelled", "rejected"}
BODY_LIMIT = 32768


class Credentials(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class Action(BaseModel):
    action: str
    plan: Plan | None = None


class Rename(BaseModel):
    title: Short


def create_app(embed_worker=False):
    config = settings()
    auth_slot = BoundedSemaphore(1)

    @asynccontextmanager
    async def lifespan(_app):
        if not embed_worker:
            yield
            return
        current_default_thread_limiter().total_tokens = 6
        stop = Event()
        worker = Thread(target=run, args=(stop, 5), name="axiom-research-worker", daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            await asyncio.to_thread(worker.join, 15)
            if worker.is_alive():
                logging.getLogger("axiom.worker").info("Active research will resume from its database checkpoint")

    app = FastAPI(title="Axiom Research", version="1.0", docs_url="/docs" if config.app_env == "development" else None,
                  redoc_url=None, openapi_url="/openapi.json" if config.app_env == "development" else None,
                  lifespan=lifespan)

    @app.middleware("http")
    async def request_guard(request, call_next):
        if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            if request.headers.get("origin") not in config.frontend_origins:
                return JSONResponse({"detail": "Request origin is not authorized."}, status_code=403)
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > BODY_LIMIT:
                    return JSONResponse({"detail": "Request exceeds the size limit."}, status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.add_middleware(CORSMiddleware, allow_origins=list(config.frontend_origins), allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                       allow_headers=["Content-Type", "Last-Event-ID"])

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_request, _error):
        return JSONResponse({"detail": "Research storage is temporarily unavailable."}, status_code=503)

    @app.exception_handler(StorageNotConfigured)
    async def unconfigured_storage(_request, error):
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.get("/healthz", include_in_schema=False)
    async def liveness():
        return {"status": "ok"}

    @app.get("/ready")
    def readiness():
        with engine().connect() as conn:
            ready = conn.scalar(text("""
                SELECT to_regclass('axiom_research.projects') IS NOT NULL
                   AND to_regclass('axiom_research.checkpoints') IS NOT NULL
                   AND to_regclass('axiom_research.inference_quota') IS NOT NULL
            """))
        return JSONResponse({"database": "connected", "migrations_ready": ready}, status_code=200 if ready else 503)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, error):
        detail = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse({"detail": detail}, status_code=422)

    def digest(token):
        return hmac.new(config.app_secret_key.get_secret_value().encode(), token.encode(), hashlib.sha256).hexdigest()

    def limit(key, maximum):
        window = int(time.time()) // 60
        with engine().begin() as conn:
            statement = insert(rate_limits).values(key=key, window=window, count=1)
            count = conn.scalar(statement.on_conflict_do_update(
                index_elements=[rate_limits.c.key, rate_limits.c.window],
                set_={"count": rate_limits.c.count + 1},
            ).returning(rate_limits.c.count))
            if count == 1:
                conn.execute(delete(rate_limits).where(rate_limits.c.window < window - 5))
        if count > maximum:
            raise HTTPException(429, "Too many requests. Try again in a minute.")

    def user(request: Request):
        token = request.cookies.get(COOKIE, "")
        if not token or len(token) > 100:
            raise HTTPException(401, "Sign in to continue.")
        with engine().connect() as conn:
            row = conn.execute(select(users.c.id, users.c.email, users.c.preferences).select_from(
                users.join(sessions, sessions.c.user_id == users.c.id)).where(
                    sessions.c.digest == digest(token), sessions.c.expires > func.now()
                )).mappings().first()
        if not row:
            raise HTTPException(401, "Your session has expired.")
        if request.method != "GET":
            limit("user:" + row["id"], 40)
        return dict(row)

    def authenticate(credentials, request, response, register):
        ip = request.client.host if request.client else "unknown"
        email = credentials.email.strip().lower()
        limit("auth:" + ip, 15)
        limit("account:" + hashlib.sha256(email.encode()).hexdigest(), 8)
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise HTTPException(422, "Enter a valid email address.")
        if register:
            identity = str(uuid4())
            encoded = password_operation(PASSWORDS.hash, credentials.password)
            with engine().begin() as conn:
                created = conn.scalar(insert(users).values(id=identity, email=email, password=encoded)
                                      .on_conflict_do_nothing(index_elements=[users.c.email]).returning(users.c.id))
            if not created:
                raise HTTPException(409, "This email is already registered.")
        else:
            with engine().connect() as conn:
                account = conn.execute(select(users).where(users.c.email == email)).mappings().first()
            try:
                password_operation(PASSWORDS.verify, account["password"] if account else DUMMY, credentials.password)
            except VerificationError:
                raise HTTPException(401, "Email or password is incorrect.") from None
            if not account:
                raise HTTPException(401, "Email or password is incorrect.")
            identity = account["id"]
        token = secrets.token_urlsafe(32)
        previous = request.cookies.get(COOKIE, "")
        with engine().begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.expires <= func.now()))
            if previous and len(previous) <= 100:
                conn.execute(delete(sessions).where(sessions.c.digest == digest(previous)))
            conn.execute(sessions.insert().values(digest=digest(token), user_id=identity,
                         expires=datetime.now(timezone.utc) + timedelta(days=7)))
        response.set_cookie(COOKIE, token, max_age=7 * 86400, httponly=True, secure=config.app_env == "production",
                            samesite="lax")
        return {"id": identity, "email": email}

    def password_operation(operation, *args):
        if not embed_worker:
            return operation(*args)
        if not auth_slot.acquire(blocking=False):
            raise HTTPException(429, "Sign-in capacity is busy. Try again in a moment.")
        try:
            return operation(*args)
        finally:
            auth_slot.release()

    @app.post("/auth/register", status_code=201)
    def register(credentials: Credentials, request: Request, response: Response):
        return authenticate(credentials, request, response, True)

    @app.post("/auth/login")
    def login(credentials: Credentials, request: Request, response: Response):
        return authenticate(credentials, request, response, False)

    @app.post("/auth/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get(COOKIE, "")
        if token and len(token) <= 100:
            with engine().begin() as conn:
                conn.execute(delete(sessions).where(sessions.c.digest == digest(token)))
        response.delete_cookie(COOKIE, secure=config.app_env == "production", httponly=True, samesite="lax")
        return {"signed_out": True}

    @app.get("/me")
    def me(account=Depends(user)):
        return {**account, "preferences": Preferences.model_validate(account["preferences"]).model_dump()}

    @app.put("/settings")
    def preferences(body: Preferences, account=Depends(user)):
        with engine().begin() as conn:
            conn.execute(update(users).where(users.c.id == account["id"]).values(preferences=body.model_dump()))
        return body

    def owned(conn, project_id, account, lock=False):
        statement = select(projects).where(projects.c.id == project_id, projects.c.user_id == account["id"])
        row = conn.execute(statement.with_for_update() if lock else statement).mappings().first()
        if row is None:
            raise HTTPException(404, "Research project was not found.")
        return dict(row)

    def all_artifacts(conn, project_id):
        return {row.kind: row.data for row in conn.execute(
            select(artifacts.c.kind, artifacts.c.data).where(artifacts.c.project_id == project_id,
                                                           artifacts.c.kind != "research_progress"))}

    def trace(conn, project_id, after=0, limit_count=1000):
        return [dict(row) for row in conn.execute(select(events).where(
            events.c.project_id == project_id, events.c.id > after
        ).order_by(events.c.id).limit(limit_count)).mappings()]

    @app.get("/health")
    def health(account=Depends(user)):
        def test(url, **kwargs):
            try:
                with httpx.Client(timeout=3, trust_env=False) as client:
                    return client.get(url, **kwargs).status_code == 200
            except httpx.HTTPError:
                return False

        from concurrent.futures import ThreadPoolExecutor

        with engine().connect() as conn:
            worker = conn.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_locks
                    WHERE locktype = 'advisory' AND granted AND objsubid = 1
                    AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
                    AND classid::bigint = :high AND objid::bigint = :low
                )
            """), {"high": WORKER_LOCK >> 32, "low": WORKER_LOCK & 0xffffffff})
            usage = quota.snapshot(conn, config, account["id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            inference = pool.submit(openrouter.connectivity, config)
            search = pool.submit(test, config.searxng_base_url.rstrip("/") + "/search",
                                 params={"q": "SearXNG", "format": "json"}, headers=config.searxng_headers)
            connected, reason, available = inference.result()
            return {"database": True, "worker": worker, "openrouter": connected, "search": search.result(),
                    "inference_message": reason, "available_models": available,
                    "models": openrouter.configured_models(config), "quota": usage,
                    "input_byte_limit": openrouter.INPUT_BYTES, "timeout_seconds": config.openrouter_timeout_seconds}

    @app.get("/projects")
    def list_projects(q: str = "", status: str = "", account=Depends(user)):
        statement = select(projects).where(projects.c.user_id == account["id"])
        if q:
            statement = statement.where(projects.c.title.icontains(q[:240], autoescape=True))
        if status:
            statement = statement.where(projects.c.status == status)
        with engine().connect() as conn:
            return [dict(item) for item in conn.execute(statement.order_by(
                projects.c.updated_at.desc()).limit(200)).mappings()]

    @app.get("/metrics")
    def metrics(account=Depends(user)):
        with engine().connect() as conn:
            counts = dict(conn.execute(select(projects.c.status, func.count()).where(
                projects.c.user_id == account["id"]).group_by(projects.c.status)).all())
            activity = dict(conn.execute(select(events.c.kind, func.count()).join(
                projects, projects.c.id == events.c.project_id).where(
                    projects.c.user_id == account["id"], events.c.kind.in_([
                        "model_started", "tool_started", "agent_completed", "agent_failed",
                    ])).group_by(events.c.kind)).all())
        return {"projects": counts, "activity": activity}

    @app.get("/benchmark")
    def benchmark(_account=Depends(user)):
        return {"name": fixture.FIXTURE_NAME, **fixture.DATASET}

    @app.post("/projects", status_code=201)
    def create_project(body: ResearchInput, account=Depends(user)):
        preference = Preferences.model_validate(account["preferences"]).model_dump()
        if body.fixture:
            body = ResearchInput(topic=fixture.FIXTURE_TOPIC, scope=fixture.DATASET["scope"], fixture=True,
                                 web_search=False)
        if not body.fixture and not body.web_search and not body.urls:
            raise HTTPException(422, "Add at least one source URL or enable web discovery.")
        if len(body.urls) > LIMITS[body.depth][0]:
            raise HTTPException(422, "The selected research depth allows fewer supplied URLs.")
        project_id = str(uuid4())
        payload = {**body.model_dump(), "model": body.model or preference["model"], "preferences": preference}
        with engine().begin() as conn:
            if body.fixture:
                conn.execute(insert(datasets).values(name=fixture.FIXTURE_NAME, data=fixture.DATASET)
                             .on_conflict_do_nothing())
            conn.execute(projects.insert().values(id=project_id, user_id=account["id"], title=body.topic,
                         input=payload, status="queued"))
            event(conn, project_id, "workflow", status="queued", fixture=body.fixture)
        return {"id": project_id}

    @app.get("/projects/{project_id}")
    def project(project_id: str, account=Depends(user)):
        with engine().connect() as conn:
            data = owned(conn, project_id, account)
            return {**data, "artifacts": all_artifacts(conn, project_id),
                    "events": trace(conn, project_id), "evaluations": [
                        dict(row) for row in conn.execute(select(evaluations).where(
                            evaluations.c.project_id == project_id
                        ).order_by(evaluations.c.id.desc()).limit(10)).mappings()
                    ]}

    @app.patch("/projects/{project_id}")
    def rename(project_id: str, body: Rename, account=Depends(user)):
        with engine().begin() as conn:
            owned(conn, project_id, account, lock=True)
            conn.execute(update(projects).where(projects.c.id == project_id).values(title=body.title,
                                                                                updated_at=func.now()))
        return {"title": body.title}

    @app.delete("/projects/{project_id}", status_code=204)
    def remove(project_id: str, account=Depends(user)):
        try:
            with engine().begin() as conn:
                row = owned(conn, project_id, account, lock=True)
                if row["status"] not in TERMINAL | {"paused", "awaiting_approval"}:
                    raise HTTPException(409, "Pause or cancel the project before deleting it.")
                # The same transaction removes application data and every checkpoint record.
                for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                    conn.exec_driver_sql(f"DELETE FROM axiom_research.{table} WHERE thread_id = %s", (project_id,))
                conn.execute(delete(projects).where(projects.c.id == project_id))
        except SQLAlchemyError:
            raise HTTPException(503, "Checkpoint storage is unavailable.") from None
        return Response(status_code=204)

    @app.post("/projects/{project_id}/actions")
    def action(project_id: str, body: Action, account=Depends(user)):
        with engine().begin() as conn:
            row = owned(conn, project_id, account, lock=True)
            status = row["status"]
            if body.action in {"approve", "reject"} and status == "awaiting_approval":
                plan = body.plan or all_artifacts(conn, project_id).get("plan")
                if plan is None:
                    raise HTTPException(409, "The plan is unavailable.")
                if isinstance(plan, BaseModel):
                    plan = plan.model_dump()
                transition(conn, project_id, "queued", decision={"approved": body.action == "approve", "plan": plan})
            elif body.action == "pause" and status in {"running", "queued"} and row["directive"] is None:
                if status == "queued":
                    transition(conn, project_id, "paused")
                else:
                    conn.execute(update(projects).where(projects.c.id == project_id).values(directive="pause"))
                    event(conn, project_id, "control", action="pause_requested")
            elif body.action == "cancel" and status not in TERMINAL and row["directive"] != "cancel":
                if status == "running":
                    conn.execute(update(projects).where(projects.c.id == project_id).values(directive="cancel"))
                    event(conn, project_id, "control", action="cancel_requested")
                else:
                    transition(conn, project_id, "cancelled", directive=None)
            elif body.action == "resume" and (status == "paused" or (status == "failed" and row["failures"] < 2)):
                transition(conn, project_id, "queued", directive=None)
                event(conn, project_id, "retry" if status == "failed" else "control", action="resume")
            else:
                raise HTTPException(409, "This action is unavailable in the current workflow state.")
        return {"accepted": True}

    @app.get("/projects/{project_id}/events")
    async def stream(project_id: str, request: Request, account=Depends(user)):
        def read(cursor):
            user(request)
            with engine().connect() as conn:
                row = owned(conn, project_id, account)
                return trace(conn, project_id, cursor, 100), row["status"]

        try:
            cursor = max(0, int(request.headers.get("last-event-id", request.query_params.get("after", "0"))))
        except ValueError:
            raise HTTPException(400, "Invalid event cursor.") from None
        await asyncio.to_thread(read, cursor)

        async def feed():
            nonlocal cursor
            yield "retry: 3000\n\n"
            for _ in range(60):
                if await request.is_disconnected():
                    return
                try:
                    batch, status = await asyncio.to_thread(read, cursor)
                except (HTTPException, SQLAlchemyError):
                    return
                for item in batch:
                    cursor = item["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(jsonable_encoder(item))}\n\n"
                if len(batch) < 100 and status in TERMINAL:
                    yield "event: end\ndata: {}\n\n"
                    return
                yield ": heartbeat\n\n"
                await asyncio.sleep(1.5)

        return StreamingResponse(feed(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.get("/projects/{project_id}/export/{format}")
    def export(project_id: str, format: str, account=Depends(user)):
        with engine().connect() as conn:
            row = owned(conn, project_id, account)
            report = all_artifacts(conn, project_id).get("report")
        if not report or row["status"] != "completed":
            raise HTTPException(409, "The final report is unavailable.")
        headers = {"Content-Disposition": f'attachment; filename="axiom-{project_id}.{format}"'}
        if format == "pdf":
            return Response(reporting.pdf(report), media_type="application/pdf", headers=headers)
        if format == "md":
            return Response(reporting.markdown(report), media_type="text/markdown", headers=headers)
        if format == "json":
            return JSONResponse(report, headers=headers)
        raise HTTPException(404, "Unknown export format.")

    @app.post("/projects/{project_id}/evaluate")
    def evaluation(project_id: str, account=Depends(user)):
        with engine().begin() as conn:
            row = owned(conn, project_id, account, lock=True)
            report = all_artifacts(conn, project_id).get("report")
            if not report or row["status"] != "completed":
                raise HTTPException(409, "Complete the report before running evaluation.")
            result = reporting.evaluate(report, trace(conn, project_id), row["status"])
            if report["fixture"]:
                result["benchmark"] = {
                    "expected_sources_met": len(report["references"]) == fixture.DATASET["expected_sources"],
                    "expected_support_found": all(
                        any(term in item["statement"] for item in report["findings"])
                        for term in fixture.DATASET["expected_support"]
                    ),
                    "expected_contradiction_found": any(
                        item["statement"] == fixture.DATASET["expected_contradicted"]
                        and item["result"] == "contradicted" for item in report["excluded"]
                    ),
                }
            conn.execute(evaluations.insert().values(project_id=project_id, data=result,
                         dataset=fixture.FIXTURE_NAME if report["fixture"] else None))
        return result

    return app

