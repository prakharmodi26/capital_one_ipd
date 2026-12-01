import os
import subprocess
import sys
from pathlib import Path

import pytest

from config.env import Env, load_env

BACKEND = Path(__file__).resolve().parents[1]

OLD_NAMES = ("QWEN_BASE_URL", "QWEN_API_KEY", "QWEN_MODEL", "GUIDELINE_REQUIRE_ANSWER_CARD")


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Start from a complete env and no .env file, so only the test's change matters.

    Every variable the settings read is cleared first, so a value exported in the
    developer's shell (a real model URL, say) cannot leak into a test.
    """
    monkeypatch.chdir(tmp_path)
    for name in [*(field.upper() for field in Env.model_fields), *OLD_NAMES]:
        monkeypatch.delenv(name, raising=False)
    for key, value in {
        "DJANGO_SECRET_KEY": "x" * 40,
        "POSTGRES_DB": "db",
        "POSTGRES_USER": "u",
        "POSTGRES_PASSWORD": "p",
        "REDIS_URL": "redis://localhost:6379/0",
    }.items():
        monkeypatch.setenv(key, value)


def test_missing_required_setting_exits_naming_variable(monkeypatch, capsys):
    monkeypatch.delenv("POSTGRES_PASSWORD")
    with pytest.raises(SystemExit) as exc:
        load_env()
    assert exc.value.code == 1
    assert "POSTGRES_PASSWORD" in capsys.readouterr().err


def test_invalid_value_is_never_echoed(monkeypatch, capsys):
    monkeypatch.setenv("POSTGRES_PORT", "super-secret-value")
    with pytest.raises(SystemExit):
        load_env()
    err = capsys.readouterr().err
    assert "POSTGRES_PORT" in err
    assert "super-secret-value" not in err


def test_the_model_and_pipeline_settings_default_to_todays_values():
    env = load_env()
    assert (env.vision_model_base_url, env.vision_model_name) == ("", "")
    assert (
        env.vision_model_timeout_seconds == 120 and env.vision_model_compile_timeout_seconds == 600
    )
    assert env.vision_model_worker_timeout_seconds == 180
    assert env.vision_model_max_output_tokens == 8192
    assert env.vision_model_request_logprobs is False
    assert env.analysis_rules_per_call == 1
    assert env.vision_model_image_max_side == 1024 and env.vision_model_image_jpeg_quality == 92
    assert env.analysis_max_tries == 3 and env.analysis_retry_waits_seconds == "10,30"
    assert env.analysis_retry_jitter_seconds == 3
    assert env.analysis_claim_margin_seconds == 90 and env.analysis_unclaimed_resend_seconds == 300
    assert env.analysis_scheduler_tick_seconds == 2
    assert env.model_down_failure_threshold == 5 and env.model_probe_interval_seconds == 10


def test_the_model_settings_are_read_from_vision_model_variables(monkeypatch):
    monkeypatch.setenv("VISION_MODEL_BASE_URL", "https://model.invalid/v1")
    monkeypatch.setenv("VISION_MODEL_API_KEY", "key")
    monkeypatch.setenv("VISION_MODEL_NAME", "some-model")
    env = load_env()
    assert env.vision_model_base_url == "https://model.invalid/v1"
    assert env.vision_model_api_key.get_secret_value() == "key"
    assert env.vision_model_name == "some-model"


def test_the_old_qwen_variables_are_ignored(monkeypatch):
    monkeypatch.setenv("QWEN_BASE_URL", "https://old.invalid/v1")
    monkeypatch.setenv("QWEN_MODEL", "old")
    env = load_env()
    assert env.vision_model_base_url == "" and env.vision_model_name == ""


def test_the_answer_card_switch_no_longer_exists(monkeypatch):
    monkeypatch.setenv("GUIDELINE_REQUIRE_ANSWER_CARD", "false")
    assert not hasattr(load_env(), "guideline_require_answer_card")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("VISION_MODEL_TIMEOUT_SECONDS", "121"),  # the guideline test stays within 120 s
        ("VISION_MODEL_WORKER_TIMEOUT_SECONDS", "0"),
        ("VISION_MODEL_MAX_OUTPUT_TOKENS", "10"),
        ("VISION_MODEL_IMAGE_MAX_SIDE", "100"),
        ("VISION_MODEL_IMAGE_JPEG_QUALITY", "101"),
        ("VISION_MODEL_REQUEST_LOGPROBS", "maybe"),
        ("ANALYSIS_MAX_TRIES", "0"),
        ("ANALYSIS_RETRY_WAITS_SECONDS", "ten,thirty"),
        ("ANALYSIS_RETRY_WAITS_SECONDS", "10,-5"),
        ("ANALYSIS_RETRY_WAITS_SECONDS", ""),
        ("ANALYSIS_RETRY_JITTER_SECONDS", "-1"),
        ("ANALYSIS_SCHEDULER_TICK_SECONDS", "0"),
        ("MODEL_DOWN_FAILURE_THRESHOLD", "0"),
        ("MODEL_PROBE_INTERVAL_SECONDS", "0"),
        ("ANALYSIS_BATCH_QUEUE_CAPACITY", "0"),
        ("UPLOAD_LIVE_LIMIT", "0"),
        ("UPLOAD_BATCH_LIMIT", "-5"),
        ("UPLOAD_LIMIT_WINDOW_SECONDS", "0"),
        ("BATCH_MAX_PHOTOS", "0"),
    ],
)
def test_bad_pipeline_values_stop_startup_and_name_the_variable(monkeypatch, capsys, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit):
        load_env()
    err = capsys.readouterr().err
    assert name in err


def test_the_worker_timeout_is_separate_from_the_guideline_test_timeout(monkeypatch):
    monkeypatch.setenv("VISION_MODEL_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("VISION_MODEL_WORKER_TIMEOUT_SECONDS", "300")
    env = load_env()
    assert (env.vision_model_timeout_seconds, env.vision_model_worker_timeout_seconds) == (60, 300)


def test_the_claim_outlives_a_model_call_and_the_broker_outlives_the_claim(settings):
    assert settings.ANALYSIS_CLAIM_TTL_SECONDS == (
        int(settings.VISION_MODEL_WORKER_TIMEOUT_SECONDS) + settings.ANALYSIS_CLAIM_MARGIN_SECONDS
    )
    visibility = settings.CELERY_BROKER_TRANSPORT_OPTIONS["visibility_timeout"]
    assert visibility > settings.ANALYSIS_CLAIM_TTL_SECONDS
    assert visibility > settings.ANSWER_CARD_COMPILE_TRIES * (
        settings.MODEL_CALL_WAIT_SECONDS + settings.VISION_MODEL_COMPILE_TIMEOUT_SECONDS
    )
    # Startup settings come from the shell, so check the parsed shape, not the default.
    waits = settings.ANALYSIS_RETRY_WAITS_SECONDS
    assert waits and all(isinstance(wait, float) and wait > 0 for wait in waits)
    assert not hasattr(settings, "CELERY_BEAT_SCHEDULE")


def test_the_broker_outlives_a_card_compile_that_waited_for_a_slot(settings):
    """With a long wait for a model-call slot the compile, not the claim, is the longest task:
    each of its tries waits for a slot and then calls the model. Settings are read once at
    startup, so they are loaded fresh in a separate process."""
    env = os.environ | {
        "MODEL_CALL_WAIT_SECONDS": "400",
        "ANALYSIS_CLAIM_MARGIN_SECONDS": "401",
        "VISION_MODEL_WORKER_TIMEOUT_SECONDS": "180",
        "VISION_MODEL_COMPILE_TIMEOUT_SECONDS": "600",
    }
    code = (
        "from config import settings; "
        "print(settings.CELERY_BROKER_TRANSPORT_OPTIONS['visibility_timeout'])"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout.split()[-1]) > settings.ANSWER_CARD_COMPILE_TRIES * (400 + 600)


def test_model_call_cap_defaults_to_16_with_4_kept_for_live(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    env = load_env()
    assert (env.model_call_cap, env.model_call_live_reserve) == (16, 4)


def test_live_reserve_must_leave_room_for_batch_photos(monkeypatch, capsys):
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("MODEL_CALL_CAP", "4")
    monkeypatch.setenv("MODEL_CALL_LIVE_RESERVE", "4")
    with pytest.raises(SystemExit):
        load_env()
    assert "MODEL_CALL_LIVE_RESERVE" in capsys.readouterr().err


def test_the_wait_for_a_model_slot_must_fit_inside_a_workers_claim(monkeypatch, capsys):
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("MODEL_CALL_WAIT_SECONDS", "90")
    monkeypatch.setenv("ANALYSIS_CLAIM_MARGIN_SECONDS", "90")
    with pytest.raises(SystemExit):
        load_env()
    assert "ANALYSIS_CLAIM_MARGIN_SECONDS" in capsys.readouterr().err


def test_the_upload_limits_and_the_batch_capacity_default_to_todays_values():
    env = load_env()
    assert (env.upload_live_limit, env.upload_batch_limit) == (30, 600)
    assert env.upload_limit_window_seconds == 60
    assert env.analysis_batch_queue_capacity == 6
    assert env.batch_max_photos == 1000


def test_the_upload_limits_and_the_batch_capacity_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("UPLOAD_LIVE_LIMIT", "5")
    monkeypatch.setenv("UPLOAD_BATCH_LIMIT", "50")
    monkeypatch.setenv("UPLOAD_LIMIT_WINDOW_SECONDS", "120")
    monkeypatch.setenv("ANALYSIS_BATCH_QUEUE_CAPACITY", "10")
    monkeypatch.setenv("BATCH_MAX_PHOTOS", "200")
    env = load_env()
    assert (env.upload_live_limit, env.upload_batch_limit) == (5, 50)
    assert env.upload_limit_window_seconds == 120 and env.analysis_batch_queue_capacity == 10
    assert env.batch_max_photos == 200
