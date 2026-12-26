"""Settings for the Tidy Matter core.

Fail closed: if a required setting is missing, the backend refuses to start.
It must never run quietly without login checks or without its database.
"""
import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

# backend/.env (never committed; see backend/.env.example)
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

REQUIRED = ("SUPABASE_URL", "DATABASE_URL", "SUPABASE_SECRET_KEY")


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    supabase_url: str          # e.g. http://127.0.0.1:54321 (local) or https://<project>.supabase.co
    database_url: str          # direct Postgres connection for the backend only
    supabase_secret_key: str   # server-only key: create client accounts, store files
    frontend_url: str          # where email links send people back to

    @property
    def token_issuer(self) -> str:
        return f"{self.supabase_url}/auth/v1"

    @property
    def jwks_url(self) -> str:
        return f"{self.token_issuer}/.well-known/jwks.json"


@lru_cache
def settings() -> Settings:
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        raise ConfigError(
            f"Missing required settings: {', '.join(missing)}. "
            "Copy backend/.env.example to backend/.env and fill them in."
        )
    return Settings(
        supabase_url=os.environ["SUPABASE_URL"].rstrip("/"),
        database_url=os.environ["DATABASE_URL"],
        supabase_secret_key=os.environ["SUPABASE_SECRET_KEY"],
        frontend_url=os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/"),
    )
