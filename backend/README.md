# Backend

Django 5.2 + Django REST Framework. Python 3.12, managed with [uv](https://docs.astral.sh/uv/).

## Run it

```bash
cp backend/.env.example backend/.env      # PowerShell: Copy-Item backend/.env.example backend/.env
docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d   # Postgres, Redis, MinIO
docker compose --env-file backend/.env -f infra/docker/compose.yaml ps -a   # check status

cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

After starting, Postgres and Redis should show `(healthy)`, MinIO should show `Up`, and `minio-init` should show `Exited (0)` once it has created the `brand-images` bucket. The MinIO console is at <http://localhost:9001> (log in with the MinIO values in `backend/.env`).

The official `minio/minio` and `minio/mc` images were removed from Docker Hub in September 2026, so local development uses the `pgsty/silo` community fork of MinIO and the `amazon/aws-cli` image to create the bucket. The app will use storage only through the standard S3 interface, so this image can be swapped without code changes.

- Is it running? `GET http://localhost:8000/api/v1/health`
- Is the database connected? `GET http://localhost:8000/api/v1/ready` (503 if not)
- Logs print to the terminal as JSON, one line per event. Change how much you
  see with `LOG_LEVEL` in `backend/.env`. More in "Logging" in `CONTRIBUTING.md`.
- Interactive API docs: <http://localhost:8000/api/docs> (schema at `/api/schema`)
- Sign-in is real. Create the first admin once (prompts for the password, or
  set `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_USERNAME` and
  `BOOTSTRAP_ADMIN_PASSWORD`; it does nothing if an admin already exists):
  `uv run python manage.py bootstrap_admin`. User management, access requests,
  guidelines, uploads, the thumbnail and the analysis run endpoints (detail,
  status, attempts, retry) also use real database rows. The submission reads,
  history and batch endpoints still return fixed fake data in their final
  shapes. See "Stubs and the final contract" in `docs/API_CONTRACT.md`.

## Run the workers

Live and bulk analysis share one pipeline on two queues (`live` and `bulk`, the
batch queue). Run a dedicated live worker so a quick job never waits behind a
batch, and the scheduling process that sends retries, recovers crashed workers and
watches the model:

```bash
uv run celery -A config worker -Q live -n live@%h --concurrency 2
uv run celery -A config worker -Q bulk,live -n bulk@%h --concurrency 6
uv run python manage.py run_scheduler
```

Worker concurrency is the `--concurrency` flag on each command, not a setting yet.
2 and 6 suit the current model server (at most 16 model calls at once, 2 + 6
photos with two calls each). Change them to match another model. Postgres holds
every run and decides; Redis only carries run ids.

- **Workers** claim a run atomically, read the photo, make the two model calls
  (card and summary) in parallel, check both replies and save the result. Only the
  claim holder can save.
- **`run_scheduler`** ticks every `ANALYSIS_SCHEDULER_TICK_SECONDS`. It sends new
  runs the API could not send, retries whose wait is over and runs sent but never
  claimed, and it recovers a run whose worker died (its claim expired). It keeps
  the model's health: after `MODEL_DOWN_FAILURE_THRESHOLD` outage-type failures in
  a row it stops sending batch photos and probes the model until it answers. It is
  safe to run twice, and the API still sends new live uploads itself, so live work
  continues without it. It replaces Celery beat. Use `--once` for a single tick.
- The model, call, image, retry, scheduler and model-health values are settings.
  See `VISION_MODEL_*`, `ANALYSIS_*` and `MODEL_*` in `backend/.env.example`.

On Windows, Celery's default pool does not work. Add `--pool=solo` (one task at
a time per worker process) for local development.

On macOS the default pool can stop at start with `ValueError: not enough values
to unpack (expected 3, got 0)`. Put `FORKED_BY_MULTIPROCESSING=1` in front of the
`celery` command.

Still to come, each in its own change:

- **Docker services:** a shared Redis cap limits all model calls to 16 at once
  with 4 kept for live photos; the cap, the live reserve and the worker
  concurrency become settings; and a backend Dockerfile with Compose services for
  the API, both workers and the scheduler lets one `docker compose up` start the
  product. Until then, run the commands above.
- **Batches:** the scheduler tops up the batch queue fairly, round-robin between
  users with the oldest batch first, up to a configured batch capacity, and the
  upload rate limits are enforced. Until then the scheduler sends due batch runs
  oldest first.

## Check it

```bash
uv run ruff check . && uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run pytest
```

Tests need Postgres running and the `POSTGRES_*` variables set, from
`backend/.env` locally or the environment in CI.

If a required setting is missing the app refuses to start and names the
variable (never its value).
