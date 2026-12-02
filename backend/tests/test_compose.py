"""infra/docker/compose.yaml: the Compose file parses and wires the product as documented.

One `docker compose up` must start the API, both workers, the scheduling process and the web
app next to Postgres, Redis and MinIO (ADR 0012, D-25).
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from config.env import Env

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "infra" / "docker" / "compose.yaml"

BACKEND_SERVICES = ["migrate", "api", "live-worker", "batch-worker", "scheduler"]
WORKERS = ("live-worker", "batch-worker")
# The variables these tests set. A value in the caller's own shell must not leak in.
WORKER_VARIABLES = (
    "LIVE_WORKER_CONCURRENCY",
    "BATCH_WORKER_CONCURRENCY",
    "WORKER_STOP_GRACE_PERIOD",
    "ANALYSIS_BATCH_QUEUE_CAPACITY",
)
# The only settings the file requires; everything else takes its default.
REQUIRED_ONLY = "POSTGRES_PASSWORD=change-me\nMINIO_ROOT_PASSWORD=change-me-too\n"

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="docker is not installed")


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load(COMPOSE.read_text())


def command_of(service):
    command = service["command"]
    return command.split() if isinstance(command, str) else command


def render(tmp_path, backend_env, **shell):
    """The services as `docker compose config` resolves them, from a copy of the repo layout
    that has only what the file reads: `backend_env` as backend/.env, and the build folders.
    `shell` holds variables set in the shell before `docker compose`, as an operator would."""
    (tmp_path / "infra" / "docker").mkdir(parents=True)
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    shutil.copy(COMPOSE, tmp_path / "infra" / "docker" / "compose.yaml")
    (tmp_path / "backend" / ".env").write_text(backend_env)
    env = {k: v for k, v in os.environ.items() if k not in WORKER_VARIABLES} | shell
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            "backend/.env",
            "-f",
            "infra/docker/compose.yaml",
            "config",
            "--format",
            "json",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def concurrency(service):
    command = command_of(service)
    return int(command[command.index("--concurrency") + 1])


def seconds(duration):
    """A duration as `docker compose config` writes it, such as `5m0s`, in seconds."""
    units = {"h": 3600, "m": 60, "s": 1}
    return sum(int(n) * units[unit] for n, unit in re.findall(r"(\d+)([hms])", duration))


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
        assert service["build"]["additional_contexts"] == {
            "alignlyphotos": "../../packages/alignlyphotos"
        }, name


def test_the_live_worker_serves_only_live_and_the_batch_worker_both(compose):
    live = command_of(compose["services"]["live-worker"])
    batch = command_of(compose["services"]["batch-worker"])
    assert live[live.index("-Q") + 1] == "live"
    assert batch[batch.index("-Q") + 1] == "bulk,live"


@needs_docker
def test_worker_concurrency_and_stop_grace_period_have_the_agreed_defaults(tmp_path):
    services = render(tmp_path, REQUIRED_ONLY)
    assert concurrency(services["live-worker"]) == 2
    assert concurrency(services["batch-worker"]) == 6
    # Longer than a full wait for a model-call slot plus one worker model call.
    longest_call = (
        Env.model_fields["model_call_wait_seconds"].default
        + Env.model_fields["vision_model_worker_timeout_seconds"].default
    )
    for name in WORKERS:
        assert seconds(services[name]["stop_grace_period"]) == 300 > longest_call, name


@needs_docker
def test_worker_concurrency_and_stop_grace_period_follow_the_settings(tmp_path):
    services = render(
        tmp_path,
        REQUIRED_ONLY + "BATCH_WORKER_CONCURRENCY=3\n",
        LIVE_WORKER_CONCURRENCY="1",
        WORKER_STOP_GRACE_PERIOD="400s",
    )
    assert concurrency(services["live-worker"]) == 1
    assert concurrency(services["batch-worker"]) == 3
    for name in WORKERS:
        assert seconds(services[name]["stop_grace_period"]) == 400, name


def test_every_long_running_service_restarts(compose):
    for name in [*BACKEND_SERVICES, "web", "postgres", "redis", "minio"]:
        service = compose["services"][name]
        expected = "no" if name == "migrate" else "unless-stopped"
        assert service["restart"] == expected, name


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


@needs_docker
def test_compose_config_renders_with_the_example_settings(tmp_path):
    services = render(tmp_path, (REPO / "backend" / ".env.example").read_text())
    assert set(WORKERS) <= set(services)


@needs_docker
def test_the_batch_queue_capacity_follows_the_batch_workers_slots(tmp_path):
    services = render(tmp_path, REQUIRED_ONLY)
    assert services["scheduler"]["environment"]["ANALYSIS_BATCH_QUEUE_CAPACITY"] == "6"
    services = render(tmp_path / "three", REQUIRED_ONLY + "BATCH_WORKER_CONCURRENCY=3\n")
    assert services["scheduler"]["environment"]["ANALYSIS_BATCH_QUEUE_CAPACITY"] == "3"
    assert concurrency(services["batch-worker"]) == 3


@needs_docker
def test_the_batch_queue_capacity_can_be_set_on_its_own(tmp_path):
    services = render(
        tmp_path, REQUIRED_ONLY + "BATCH_WORKER_CONCURRENCY=3\nANALYSIS_BATCH_QUEUE_CAPACITY=5\n"
    )
    assert services["scheduler"]["environment"]["ANALYSIS_BATCH_QUEUE_CAPACITY"] == "5"
