"""Validated environment configuration.

Startup fails with a message that names the offending variables but never
echoes their values, so a bad secret cannot leak into logs.
"""

import sys
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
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

    # The shared cap on concurrent model calls (ADR 0012): in total, and how many of those
    # slots only live photos may use. A call that finds the cap full waits this many seconds
    # for a slot and then fails as busy. A guideline test call waits the test wait per try and
    # tries again until the call wait has passed; a test chat message tries once. The worker
    # wait must stay inside the margin of a worker's claim on its run, so a waiting worker is
    # not mistaken for a crashed one.
    model_call_cap: int = Field(16, ge=1, le=256)
    model_call_live_reserve: int = Field(4, ge=0)
    model_call_wait_seconds: float = Field(60, ge=0, le=600)
    model_call_test_wait_seconds: float = Field(10, ge=0, le=60)

    @field_validator("model_call_live_reserve")
    @classmethod
    def _reserve_leaves_room_for_other_calls(cls, value: int, info: ValidationInfo) -> int:
        cap = info.data.get("model_call_cap")
        if cap is not None and value >= cap:
            raise ValueError("must be below MODEL_CALL_CAP, or only live photos could ever run")
        return value

    # Sign-in rate limiting: failed attempts counted per window (seconds).
    login_max_failures_per_account: int = 5  # per email + client IP
    login_max_failures_per_ip: int = 20  # across all emails from one client IP
    login_failure_window_seconds: int = 900

    # Upload rate limits per user: requests allowed in one window (seconds). `live` counts live
    # uploads plus Retry presses on one photo; `batch` counts photo uploads into batches.
    upload_live_limit: int = Field(30, ge=1)
    upload_batch_limit: int = Field(600, ge=1)
    upload_limit_window_seconds: int = Field(60, ge=1, le=3600)
    # The most photo records one batch holds, accepted and rejected together.
    batch_max_photos: int = Field(1000, ge=1)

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

    # Any capable vision model behind an OpenAI-compatible API. Leave blank to disable
    # every model call. `timeout` is the guideline test's request timeout (at most 120 s);
    # the worker and the answer-card compile have their own.
    vision_model_base_url: str = ""
    vision_model_api_key: SecretStr = SecretStr("")
    vision_model_name: str = ""
    vision_model_timeout_seconds: float = Field(120, gt=0, le=120)
    # Answer-card generation runs in a worker, not a request, and takes minutes.
    vision_model_compile_timeout_seconds: float = Field(600, gt=0, le=1800)
    # One analysis model call in the worker.
    vision_model_worker_timeout_seconds: float = Field(180, gt=0, le=1800)
    # Caps a rule call's output budget (the smaller of this and 600 + 300 per rule).
    vision_model_max_output_tokens: int = Field(8192, ge=256, le=65536)
    # Ask for the log-probabilities of every rule call and store them with the raw replies,
    # for analysis only. They are never shown.
    vision_model_request_logprobs: bool = False
    # The photo copy sent to the model: longest side in pixels and JPEG quality.
    vision_model_image_max_side: int = Field(1024, ge=256, le=4096)
    vision_model_image_jpeg_quality: int = Field(92, ge=50, le=100)

    # Rules judged in one model call. 1 (the default) gives every rule its own call; 0 puts
    # all of a photo's rules in one call.
    analysis_rules_per_call: int = Field(1, ge=0, le=60)
    # One analysis run: tries in total, and the waits before the second, third, ...
    # try (the last wait repeats). Jitter adds up to this many seconds to each wait.
    analysis_max_tries: int = Field(3, ge=1, le=10)
    analysis_retry_waits_seconds: str = "10,30"
    analysis_retry_jitter_seconds: float = Field(3, ge=0, le=60)
    # A claim lasts the worker call timeout plus this margin (image prep and slack).
    analysis_claim_margin_seconds: int = Field(90, ge=10, le=3600)
    # A run sent to the queue but not claimed this long is sent again.
    analysis_unclaimed_resend_seconds: int = Field(300, ge=10, le=86400)
    # The most batch photos on the bulk queue at once (sent and not finished): the batch
    # worker's slots. The scheduler tops the queue up to this, fairly between users.
    analysis_batch_queue_capacity: int = Field(6, ge=1, le=1000)
    # The scheduling process wakes this often (seconds).
    analysis_scheduler_tick_seconds: float = Field(2, gt=0, le=60)
    # After this many outage-type failures in a row batch photos wait, and the
    # scheduler asks the model's /models endpoint every interval until it answers.
    model_down_failure_threshold: int = Field(5, ge=1, le=100)
    model_probe_interval_seconds: float = Field(10, gt=0, le=3600)

    @field_validator("analysis_claim_margin_seconds")
    @classmethod
    def _margin_covers_the_wait_for_a_model_slot(cls, value: int, info: ValidationInfo) -> int:
        wait = info.data.get("model_call_wait_seconds")
        if wait is not None and value <= wait:
            raise ValueError(
                "must be above MODEL_CALL_WAIT_SECONDS, or a worker waiting for a model slot "
                "would lose its claim on the photo"
            )
        return value

    @field_validator("analysis_retry_waits_seconds")
    @classmethod
    def _waits_are_positive_numbers(cls, value: str) -> str:
        try:
            waits = [float(part) for part in value.split(",")]
        except ValueError:
            raise ValueError("must be comma-separated numbers of seconds") from None
        if not waits or any(not 0 < wait <= 3600 for wait in waits):
            raise ValueError("each wait must be above 0 and at most 3600 seconds")
        return value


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
