"""Container entry point for the Render Free web service."""
import ipaddress
import os
import sys
from urllib.parse import urlsplit

from .config import settings

MIGRATION_LOCK = 721479620121318


def public_https(value):
    url = urlsplit(value)
    host = (url.hostname or "").rstrip(".").lower()
    if (url.scheme != "https" or "." not in host or url.username is not None
            or url.query or url.fragment or host.endswith((".local", ".internal", ".localhost"))):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return True


def validate():
    from psycopg.conninfo import conninfo_to_dict

    config = settings()
    if config.app_env != "production":
        raise ValueError("Render requires APP_ENV=production")
    if not all(map(public_https, config.frontend_origins)):
        raise ValueError("Render requires public HTTPS frontend origins")
    if not public_https(config.searxng_base_url) or not config.searxng_headers:
        raise ValueError("Render requires HTTPS SEARXNG_BASE_URL and SEARXNG_BEARER_TOKEN")
    if not config.openrouter_api_key.get_secret_value().strip():
        raise ValueError("Set OPENROUTER_API_KEY")
    database = conninfo_to_dict(config.dsn)
    host = database.get("host", "")
    if not host.endswith(".neon.tech") or "-pooler." in host or database.get("sslmode") not in {
        "require", "verify-ca", "verify-full"
    }:
        raise ValueError("Use a direct Neon DATABASE_URL with TLS enabled")


def create_render_app():
    from .api import create_app

    return create_app(embed_worker=True)


def migrate():
    from alembic import command
    from alembic.config import Config
    from langgraph.checkpoint.postgres import PostgresSaver

    from .db import checkpoint_connection

    # The direct connection serializes startup during overlapping deploys.
    # Closing it also releases the migration lock after a failed startup.
    with checkpoint_connection() as conn:
        conn.execute("SET statement_timeout = '30s'")
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK,))
        command.upgrade(Config("alembic.ini"), "head")
        PostgresSaver(conn).setup()


def main():
    try:
        validate()
        port = int(os.getenv("PORT", "10000"))
        if not 1 <= port <= 65535:
            raise ValueError
    except Exception:
        raise SystemExit("Invalid Render configuration. Check PORT and the production environment template.") from None

    try:
        migrate()
    except Exception as error:
        raise SystemExit(f"Axiom database startup failed ({type(error).__name__}). Check the Neon connection and schema permissions.") from None

    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "axiom.render:create_render_app",
                            "--factory", "--host", "0.0.0.0", "--port", str(port),
                            "--workers", "1", "--timeout-graceful-shutdown", "8",
                            "--no-access-log"])


if __name__ == "__main__":
    main()
