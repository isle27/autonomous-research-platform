from alembic import context
from sqlalchemy import text

from axiom.db import SCHEMA, engine, metadata


def include_name(name, kind, parent_names):
    return name == SCHEMA if kind == "schema" else parent_names.get("schema_name") == SCHEMA


options = {"target_metadata": metadata, "version_table_schema": SCHEMA,
           "include_schemas": True, "include_name": include_name}

if context.is_offline_mode():
    context.configure(dialect_name="postgresql", **options)
    with context.begin_transaction():
        context.execute("CREATE SCHEMA IF NOT EXISTS axiom_research")
        context.run_migrations()
else:
    with engine().connect() as conn:
        with conn.begin():
            conn.execute(text("CREATE SCHEMA IF NOT EXISTS axiom_research"))
        context.configure(connection=conn, **options)
        with context.begin_transaction():
            context.run_migrations()

