"""Container entry point for the Render Free web service."""
import ipaddress
import os
import sys
from urllib.parse import urlsplit

from pydantic import ValidationError
from psycopg import ProgrammingError

from .config import ConfigurationError, Settings, StorageNotConfigured, settings

MIGRATION_LOCK = 721479620121318


def public_https(value):
    try:
        url = urlsplit(value)
        host = (url.hostname or "").rstrip(".").lower()
        port = url.port
    except ValueError:
        return False
    if (url.scheme != "https" or "." not in host or url.username is not None
            or any(char.isspace() for char in value) or "?" in value or "#" in value
            or port == 0 or host.endswith((".local", ".internal", ".localhost"))):
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return True


def validate():
    from psycopg.conninfo import conninfo_to_dict

    config = settings()
    if config.app_env != "production":
        raise ConfigurationError("APP_ENV must be production on Render.")
    for name, origin in (("FRONTEND_ORIGIN", config.frontend_origin),
                         ("CUSTOM_FRONTEND_ORIGIN", config.custom_frontend_origin)):
        if origin and not public_https(origin):
            raise ConfigurationError(f"{name} must be a publicly reachable HTTPS frontend origin.")
    if not public_https(config.searxng_base_url):
        raise ConfigurationError("SEARXNG_BASE_URL must be the public HTTPS search gateway URL.")
    token = config.searxng_bearer_token.get_secret_value()
    if not token or any(not 33 <= ord(char) <= 126 for char in token):
        raise ConfigurationError("SEARXNG_BEARER_TOKEN must contain the Caddy gateway token without whitespace.")
    if not config.openrouter_api_key.get_secret_value().strip():
        raise ConfigurationError("OPENROUTER_API_KEY is required.")
    try:
        database = conninfo_to_dict(config.dsn)
    except (ProgrammingError, ValueError):
        raise ConfigurationError("DATABASE_URL must be a valid Neon connection URI. Copy the direct URI from Neon.") from None
    host = database.get("host", "").lower()
    if (not host.endswith(".neon.tech") or "-pooler." in host or "," in host
            or "hostaddr" in database or "service" in database):
        raise ConfigurationError("DATABASE_URL must use a single direct Neon endpoint. Turn connection pooling off in Neon.")
    if database.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
        raise ConfigurationError("DATABASE_URL requires sslmode=require, verify-ca, or verify-full.")


def render_port():
    try:
        port = int(os.getenv("PORT", "10000"))
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigurationError("PORT must be an integer from 1 to 65535. Leave it unset on Render.")
    return port


def field_diagnostics(error):
    requirements = {
        "app_env": "must be production on Render",
        "database_schema": "must be axiom_research",
        "openrouter_model": "must be an OpenRouter model ID ending in :free",
        "openrouter_alternative_model": "must be an OpenRouter model ID ending in :free",
        "openrouter_user_daily_limit": "must be an integer from 1 to 50",
        "openrouter_global_daily_limit": "must be an integer from 1 to 50",
        "openrouter_timeout_seconds": "must be an integer from 10 to 180",
    }
    details = []
    for entry in error.errors(include_input=False, include_context=False, include_url=False):
        name = next(iter(entry["loc"]), None)
        if name in Settings.model_fields:
            details.append(f"{name.upper()} {requirements.get(name, 'has an invalid value')}.")
    return " ".join(dict.fromkeys(details)) or "Settings could not be validated."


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
        port = render_port()
    except ValidationError as error:
        raise SystemExit(f"Invalid Render configuration. {field_diagnostics(error)}") from None
    except StorageNotConfigured as error:
        raise SystemExit(f"Invalid Render configuration. Set {' and '.join(error.missing)} in Render Environment.") from None
    except ConfigurationError as error:
        raise SystemExit(f"Invalid Render configuration. {error}") from None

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
