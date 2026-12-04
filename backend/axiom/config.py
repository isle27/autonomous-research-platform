from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

class StorageNotConfigured(RuntimeError):
    def __init__(self, missing):
        self.missing = tuple(missing)
        super().__init__("Set " + " and ".join(self.missing) + " in the backend .env, then restart the API.")


class ConfigurationError(Exception):
    """A configuration failure with a message safe to show in startup logs."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", hide_input_in_errors=True)
    database_url: SecretStr = SecretStr("")
    database_schema: Literal["axiom_research"] = "axiom_research"
    app_secret_key: SecretStr = SecretStr("")
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_model: str = Field("baidu/ernie-5.5-flash-preview:free", pattern=r"^[\w.~\-]+/[\w.\-]+:free$")
    openrouter_alternative_model: str = Field("liquid/lfm-3-1.7b:free", pattern=r"^[\w.~\-]+/[\w.\-]+:free$")
    openrouter_user_daily_limit: int = Field(12, ge=1, le=50)
    openrouter_global_daily_limit: int = Field(45, ge=1, le=50)
    openrouter_timeout_seconds: int = Field(90, ge=10, le=180)
    searxng_base_url: str = "http://localhost:8080"
    searxng_bearer_token: SecretStr = SecretStr("")
    app_env: Literal["development", "production"] = "development"
    frontend_origin: str = "http://localhost:5173"
    custom_frontend_origin: str = ""

    def model_post_init(self, _context):
        if self.dsn and not self.dsn.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ConfigurationError("DATABASE_URL must be a PostgreSQL connection URL.")
        if self.app_secret_key.get_secret_value() and len(self.app_secret_key.get_secret_value()) < 32:
            raise ConfigurationError("APP_SECRET_KEY must contain at least 32 characters.")
        if self.app_env == "production":
            self.require_storage()
        for name, value in (("FRONTEND_ORIGIN", self.frontend_origin),
                            ("CUSTOM_FRONTEND_ORIGIN", self.custom_frontend_origin)):
            if not value and name == "CUSTOM_FRONTEND_ORIGIN":
                continue
            scheme = "an exact HTTPS origin" if self.app_env == "production" else "an exact HTTP or HTTPS origin"
            error = ConfigurationError(f"{name} must be {scheme} without credentials, path, or trailing slash.")
            try:
                origin = urlsplit(value)
                origin.port  # Reject invalid port numbers as well as invalid URL syntax.
            except ValueError:
                raise error from None
            if (origin.scheme not in {"http", "https"} or not origin.hostname or
                    origin.path or origin.query or origin.fragment or origin.username is not None or
                    any(char.isspace() for char in value) or "?" in value or "#" in value or
                    (self.app_env == "production" and origin.scheme != "https")):
                raise error

    @property
    def frontend_origins(self):
        return tuple(dict.fromkeys(filter(None, (self.frontend_origin, self.custom_frontend_origin))))

    @property
    def searxng_headers(self):
        token = self.searxng_bearer_token.get_secret_value()
        return {"Authorization": "Bearer " + token} if token else {}

    @property
    def dsn(self):
        return self.database_url.get_secret_value().replace("postgresql+psycopg://", "postgresql://", 1)

    def require_storage(self):
        missing = [key for key, value in (("DATABASE_URL", self.dsn),
                   ("APP_SECRET_KEY", self.app_secret_key.get_secret_value())) if not value.strip()]
        if missing:
            raise StorageNotConfigured(missing)


@lru_cache
def settings():
    return Settings()

