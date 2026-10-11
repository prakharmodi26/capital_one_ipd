"""Validated environment configuration.

Startup fails with a message that names the offending variables but never
echoes their values, so a bad secret cannot leak into logs.
"""

import sys
from typing import Literal

from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Env(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    django_secret_key: SecretStr
    debug: bool = False
    allowed_hosts: str = "localhost,127.0.0.1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    redis_url: str


def load_env() -> Env:
    try:
        return Env()
    except ValidationError as exc:
        problems = sorted({".".join(str(p) for p in e["loc"]).upper() for e in exc.errors()})
        sys.stderr.write(
            "Invalid or missing environment configuration: "
            + ", ".join(problems)
            + ". See backend/.env.example.\n"
        )
        raise SystemExit(1) from None
