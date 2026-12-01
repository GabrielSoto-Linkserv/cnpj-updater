"""SQLAlchemy engine factory from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from urllib.parse import quote_plus

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from sqlalchemy import Engine, create_engine

load_dotenv()

DRIVER = "ODBC Driver 18 for SQL Server"


class DbSettings(BaseModel):
    """Validated DB connection settings from .env."""

    user: str = Field(default="meu_usuario")
    secret: str = Field(default="minha_senha")
    server: str = Field(default="meu-servidor.database.windows.net")
    database: str = Field(default="minha_base")
    user_simple: str = Field(default="meu_usuario")
    live_database: str | None = Field(default=None)


def load_db_settings() -> DbSettings:
    return DbSettings(
        user=os.getenv("DB_USER", "meu_usuario"),
        secret=os.getenv("DB_SECRET", "minha_senha"),
        server=os.getenv("DB_SERVER", "meu-servidor.database.windows.net"),
        database=os.getenv("DB_DATABASE", "minha_base"),
        user_simple=os.getenv("DB_USER_SIMPLE", "meu_usuario"),
        live_database=os.getenv("DB_LIVE_DATABASE"),
    )


def _build_url(settings: DbSettings, database: str) -> str:
    user = quote_plus(settings.user)
    secret = quote_plus(settings.secret)
    driver = quote_plus(DRIVER)
    return (
        f"mssql+pyodbc://{user}:{secret}@{settings.server}/{database}"
        f"?driver={driver}&Encrypt=yes"
    )


@lru_cache(maxsize=8)
def get_engine(database: str | None = None) -> Engine:
    """Return a SQLAlchemy engine; defaults to DB_DATABASE."""
    settings = load_db_settings()
    db_name = database or settings.database
    return create_engine(
        _build_url(settings, db_name),
        fast_executemany=True,
        pool_pre_ping=True,
        pool_recycle=28000,
        connect_args={"connect_timeout": 28800},
    )
