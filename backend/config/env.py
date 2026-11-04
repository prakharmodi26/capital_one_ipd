"""Validated environment configuration.

Startup fails with a message that names the offending variables but never
echoes their values, so a bad secret cannot leak into logs.
"""

import sys
from typing import Literal

from pydantic import Field, SecretStr, ValidationError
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

    # Sign-in rate limiting: failed attempts counted per window (seconds).
    login_max_failures_per_account: int = 5  # per email + client IP
    login_max_failures_per_ip: int = 20  # across all emails from one client IP
    login_failure_window_seconds: int = 900

    # How long a sign-in lasts before the user must sign in again (seconds).
    session_lifetime_seconds: int = 8 * 60 * 60

    # Object storage (MinIO locally). The root user, password and bucket are the same
    # values infra/docker/compose.yaml uses to start MinIO and create the bucket.
    storage_backend: Literal["s3", "memory"] = "s3"
    storage_endpoint_url: str = "http://localhost:9000"
    storage_region: str = "us-east-1"
    minio_root_user: str = "minioadmin"
    minio_root_password: SecretStr = SecretStr("")
    minio_bucket: str = "brand-images"

    # Off until the editor sends a card with every save (backlog 3.3 and 5.8).
    guideline_require_answer_card: bool = False

    qwen_base_url: str = ""
    qwen_api_key: SecretStr = SecretStr("")
    qwen_model: str = ""
    qwen_timeout_seconds: float = Field(120, gt=0, le=120)
    # Answer-card generation runs in a worker, not a request, and takes minutes.
    qwen_compile_timeout_seconds: float = Field(600, gt=0, le=1800)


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
