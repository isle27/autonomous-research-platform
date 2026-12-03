from functools import lru_cache

from sqlalchemy import (
    BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Identity, Index, Integer,
    MetaData, String, Table, Text, create_engine, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from psycopg import connect
from psycopg.rows import dict_row

from .config import settings

SCHEMA = "axiom_research"
metadata = MetaData(schema=SCHEMA)


def timestamp(name):
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


users = Table(
    "users", metadata, Column("id", String(36), primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("password", Text, nullable=False),
    Column("preferences", JSONB, nullable=False, server_default="{}"), timestamp("created_at"),
)
sessions = Table(
    "sessions", metadata, Column("digest", String(64), primary_key=True),
    Column("user_id", ForeignKey(users.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("expires", DateTime(timezone=True), nullable=False, index=True),
)
projects = Table(
    "projects", metadata, Column("id", String(36), primary_key=True),
    Column("user_id", ForeignKey(users.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("title", String(240), nullable=False),
    Column("input", JSONB, nullable=False),
    Column("status", String(32), nullable=False, index=True),
    Column("directive", String(16)),
    Column("decision", JSONB),
    Column("failures", Integer, nullable=False, server_default="0"),
    timestamp("created_at"), timestamp("updated_at"),
    CheckConstraint("status IN ('queued','running','awaiting_approval','paused','completed','failed','cancelled','rejected')",
                    name="ck_project_status"),
    CheckConstraint("directive IN ('pause','cancel')", name="ck_project_directive"),
    CheckConstraint("failures >= 0", name="ck_project_failures"),
)
Index("ix_projects_owner_updated", projects.c.user_id, projects.c.updated_at.desc())
artifacts = Table(
    "artifacts", metadata,
    Column("project_id", ForeignKey(projects.c.id, ondelete="CASCADE"), primary_key=True),
    Column("kind", String(32), primary_key=True), Column("data", JSONB, nullable=False),
    timestamp("updated_at"),
)
events = Table(
    "events", metadata, Column("id", BigInteger, Identity(), primary_key=True),
    Column("project_id", ForeignKey(projects.c.id, ondelete="CASCADE"), nullable=False),
    Column("kind", String(32), nullable=False), Column("data", JSONB, nullable=False),
    timestamp("created_at"),
)
Index("ix_events_project_cursor", events.c.project_id, events.c.id)
datasets = Table(
    "evaluation_datasets", metadata, Column("name", String(80), primary_key=True),
    Column("data", JSONB, nullable=False),
)
evaluations = Table(
    "evaluations", metadata, Column("id", BigInteger, Identity(), primary_key=True),
    Column("project_id", ForeignKey(projects.c.id, ondelete="CASCADE"), nullable=False, index=True),
    Column("dataset", ForeignKey(datasets.c.name)),
    Column("data", JSONB, nullable=False), timestamp("created_at"),
)
rate_limits = Table(
    "rate_limits", metadata, Column("key", String(160), primary_key=True),
    Column("window", BigInteger, primary_key=True), Column("count", Integer, nullable=False),
)
Index("ix_rate_limits_window", rate_limits.c.window)
inference_quota = Table(
    "inference_quota", metadata, Column("scope", String(64), primary_key=True),
    Column("day", BigInteger, primary_key=True), Column("used", BigInteger, nullable=False),
)


@lru_cache
def engine():
    settings().require_storage()
    url = settings().dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url, pool_size=3, max_overflow=0, pool_pre_ping=True,
                         pool_timeout=10, connect_args={"connect_timeout": 8})


def checkpoint_connection():
    settings().require_storage()
    return connect(settings().dsn, autocommit=True, row_factory=dict_row, connect_timeout=8,
                   options="-csearch_path=axiom_research", prepare_threshold=None)


def event(conn, project_id, kind, **data):
    conn.execute(events.insert().values(project_id=project_id, kind=kind, data=data))


def put_artifact(conn, project_id, kind, data):
    from sqlalchemy.dialects.postgresql import insert

    statement = insert(artifacts).values(project_id=project_id, kind=kind, data=data)
    conn.execute(statement.on_conflict_do_update(
        index_elements=[artifacts.c.project_id, artifacts.c.kind],
        set_={"data": statement.excluded.data, "updated_at": func.now()},
    ))

