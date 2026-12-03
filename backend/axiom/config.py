from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

class StorageNotConfigured(RuntimeError):
    pass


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
            raise ValueError("DATABASE_URL must be a PostgreSQL connection URL")
        if self.app_secret_key.get_secret_value() and len(self.app_secret_key.get_secret_value()) < 32:
            raise ValueError("APP_SECRET_KEY must contain at least 32 characters")
        if self.app_env == "production":
            self.require_storage()
        if not self.frontend_origin:
            raise ValueError("FRONTEND_ORIGIN is required")
        for value in self.frontend_origins:
            origin = urlsplit(value)
            if (origin.scheme not in {"http", "https"} or not origin.hostname or
                    origin.path or origin.query or origin.fragment or origin.username is not None or
                    (self.app_env == "production" and origin.scheme != "https")):
                raise ValueError("Frontend origins must be exact origins, using HTTPS in production")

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
                   ("APP_SECRET_KEY", self.app_secret_key.get_secret_value())) if not value]
        if missing:
            raise StorageNotConfigured("Set " + " and ".join(missing) + " in the backend .env, then restart the API.")


@lru_cache
def settings():
    return Settings()

