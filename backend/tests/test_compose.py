"""infra/docker/compose.yaml: the Compose file parses and wires the product as documented.

One `docker compose up` must start the API, both workers, the scheduling process and the web
app next to Postgres, Redis and MinIO (ADR 0012, D-25).
"""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "infra" / "docker" / "compose.yaml"

BACKEND_SERVICES = ["migrate", "api", "live-worker", "batch-worker", "scheduler"]


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load(COMPOSE.read_text())


def command_of(service):
    command = service["command"]
    return command.split() if isinstance(command, str) else command


def test_one_up_starts_the_whole_product(compose):
    assert set(compose["services"]) == {
        "postgres",
        "redis",
        "minio",
        "minio-init",
        "migrate",
        "api",
        "live-worker",
        "batch-worker",
        "scheduler",
        "web",
    }


def test_there_is_no_celery_beat_service(compose):
    commands = [command_of(s) for s in compose["services"].values() if "command" in s]
    assert not any("beat" in command for command in commands)


def test_backend_services_read_backend_env_and_use_docker_hosts(compose):
    for name in BACKEND_SERVICES:
        service = compose["services"][name]
        assert service["env_file"] == ["../../backend/.env"], name
        assert service["environment"]["POSTGRES_HOST"] == "postgres", name
        assert service["environment"]["REDIS_URL"] == "redis://redis:6379/0", name
        assert service["environment"]["STORAGE_ENDPOINT_URL"] == "http://minio:9000", name
        assert service["build"]["context"] == "../../backend", name


def test_the_live_worker_serves_only_live_and_the_batch_worker_both(compose):
    live = command_of(compose["services"]["live-worker"])
    batch = command_of(compose["services"]["batch-worker"])
    assert live[live.index("-Q") + 1] == "live"
    assert batch[batch.index("-Q") + 1] == "bulk,live"


def test_worker_concurrency_comes_from_settings_with_the_agreed_defaults(compose):
    live = command_of(compose["services"]["live-worker"])
    batch = command_of(compose["services"]["batch-worker"])
    assert live[live.index("--concurrency") + 1] == "${LIVE_WORKER_CONCURRENCY:-2}"
    assert batch[batch.index("--concurrency") + 1] == "${BATCH_WORKER_CONCURRENCY:-6}"


def test_every_long_running_service_restarts_and_workers_get_time_to_finish(compose):
    for name in [*BACKEND_SERVICES, "web", "postgres", "redis", "minio"]:
        service = compose["services"][name]
        expected = "no" if name == "migrate" else "unless-stopped"
        assert service["restart"] == expected, name
    for name in ("live-worker", "batch-worker"):
        grace = compose["services"][name]["stop_grace_period"]
        # above a 60 s wait for a model-call slot plus one 180 s model call
        assert grace == "${WORKER_STOP_GRACE_PERIOD:-300s}", name


def test_services_with_something_to_probe_have_healthchecks(compose):
    for name in ("postgres", "redis", "api", "live-worker", "batch-worker", "web"):
        assert compose["services"][name]["healthcheck"]["test"], name


def test_the_product_waits_for_the_migrations(compose):
    for name in ("api", "live-worker", "batch-worker", "scheduler"):
        depends = compose["services"][name]["depends_on"]
        assert depends["migrate"]["condition"] == "service_completed_successfully", name
    assert compose["services"]["web"]["depends_on"]["api"]["condition"] == "service_healthy"


def test_the_api_runs_on_an_asgi_server(compose):
    command = command_of(compose["services"]["api"])
    assert command[0] == "uvicorn" and "config.asgi:application" in command


def test_the_scheduler_runs_the_scheduling_process(compose):
    assert command_of(compose["services"]["scheduler"]) == ["python", "manage.py", "run_scheduler"]


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")
def test_compose_config_parses_with_the_example_settings(tmp_path):
    """The file renders with `docker compose config` from a copy of the repo layout that has
    only what it reads: the example settings as backend/.env, and the build folders."""
    (tmp_path / "infra" / "docker").mkdir(parents=True)
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    shutil.copy(COMPOSE, tmp_path / "infra" / "docker" / "compose.yaml")
    shutil.copy(REPO / "backend" / ".env.example", tmp_path / "backend" / ".env")
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            "backend/.env",
            "-f",
            "infra/docker/compose.yaml",
            "config",
            "--quiet",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
