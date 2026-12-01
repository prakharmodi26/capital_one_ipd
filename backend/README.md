# Backend

Django 5.2 + Django REST Framework. Python 3.12, managed with [uv](https://docs.astral.sh/uv/).

## Run it

### The whole product, with one command

Docker runs everything: Postgres, Redis, MinIO, the API, the live and batch workers,
the scheduling process and the web app. From the repo root:

```bash
cp backend/.env.example backend/.env      # PowerShell: Copy-Item backend/.env.example backend/.env
# Set the vision model in backend/.env: VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY, VISION_MODEL_NAME.
docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d --build
docker compose --env-file backend/.env -f infra/docker/compose.yaml exec api python manage.py bootstrap_admin
```

Open <http://localhost:8080> and sign in with the admin you just made. The API is also
on <http://localhost:8000>. `docker compose ... ps` shows every service; the API, the
workers and the web app have healthchecks, and `migrate` and `minio-init` are one-time
jobs that should show `Exited (0)`. Stop with `docker compose ... down` (add `-v` to
delete the database, the object storage and the queue too).

What runs, all from `infra/docker/compose.yaml` and the two Dockerfiles
(`backend/Dockerfile`, `frontend/Dockerfile`):

| Service | What it is |
| --- | --- |
| `postgres`, `redis`, `minio`, `minio-init` | The data services. `minio-init` makes the bucket and exits. |
| `migrate` | Applies the database migrations once, then exits. The rest wait for it. |
| `api` | Django on uvicorn (an ASGI server), `API_WORKERS` processes. |
| `live-worker` | Celery on the `live` queue only: a photo a person just uploaded never waits behind a batch. |
| `batch-worker` | Celery on the `bulk` and `live` queues: batches and live photos, taking the two queues in turn. |
| `scheduler` | The scheduling process (`manage.py run_scheduler`). There is no Celery beat service. |
| `web` | The production build of the React app on nginx, with `/api` passed to the API. |

The backend services read `backend/.env`; only the host names of Postgres, Redis and MinIO
are overridden for Docker. Every long-running service restarts unless stopped.

**Worker counts and ports** are variables with these defaults, set in `backend/.env` or in
the shell before `docker compose`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LIVE_WORKER_CONCURRENCY` | 2 | Photos the live worker processes at once. |
| `BATCH_WORKER_CONCURRENCY` | 6 | Photos the batch worker processes at once. The scheduler's batch queue capacity (`ANALYSIS_BATCH_QUEUE_CAPACITY`) follows it unless set on its own. |
| `API_WORKERS` | 2 | API server processes. |
| `API_PORT`, `WEB_PORT` | 8000, 8080 | Host ports of the API and the web app. |
| `POSTGRES_PORT`, `REDIS_PORT`, `MINIO_PORT`, `MINIO_CONSOLE_PORT` | 5432, 6379, 9000, 9001 | Host ports of the data services. |
| `WORKER_STOP_GRACE_PERIOD` | 300s | How long Docker lets a worker finish its photo on stop. Keep it above `MODEL_CALL_WAIT_SECONDS` plus `VISION_MODEL_WORKER_TIMEOUT_SECONDS`. |

To change a count, edit `backend/.env` (for example `BATCH_WORKER_CONCURRENCY=3`) and run
`docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d`. Compose
recreates the services that read `backend/.env` (all the backend ones), and a setting reaches
a service only that way, so run it after every change. The model-call cap
(`MODEL_CALL_CAP` and `MODEL_CALL_LIVE_RESERVE`, 16 and 4, see "Model calls" below) and the
other backend settings are read from `backend/.env` only; setting them in the shell has no
effect. A busier model needs a higher concurrency, not more worker containers, and the
model-call cap keeps the model from being overloaded either way.

### For development: infrastructure in Docker, the backend on your machine

```bash
cp backend/.env.example backend/.env
docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d postgres redis minio minio-init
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
  `uv run python manage.py bootstrap_admin` (in Docker, run it with
  `docker compose ... exec api`). Every endpoint reads and writes real database rows:
  user management, access requests, guidelines, uploads, submissions, history, the
  thumbnail and download, the analysis runs and the batches.
  The contract is in `docs/API_CONTRACT.md`.

## Run the workers by hand

Docker starts these for you (see above). To run them on your machine instead: live and
bulk analysis share one pipeline on two queues (`live` and `bulk`, the batch queue). Run
a dedicated live worker so a quick job never waits behind a batch, and the scheduling
process that sends retries, recovers crashed workers and watches the model:

```bash
uv run celery -A config worker -Q live -n live@%h --concurrency 2
uv run celery -A config worker -Q bulk,live -n bulk@%h --concurrency 6
uv run python manage.py run_scheduler
```

Worker concurrency is the `--concurrency` flag on each command (in Compose it is
`LIVE_WORKER_CONCURRENCY` and `BATCH_WORKER_CONCURRENCY`). 2 and 6 suit the current model
server: 8 photos at once, and the shared model-call cap (`MODEL_CALL_CAP`, 16) bounds how many
of their calls reach the model together. Postgres holds
every run and decides; Redis only carries run ids.

- **Workers** claim a run atomically, read the photo, make the model calls (one per
  rule, the picture-kind check when a rule names a kind, and the photo summary) in
  parallel, check every reply and save the result. Only the claim holder can save.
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

### Model calls

Every call to the vision model, from the analysis worker, answer-card generation and the
admin guideline test, takes one slot from a shared cap kept in Redis (`shared/model_cap.py`,
ADR 0017). `MODEL_CALL_CAP` (16) is the total and `MODEL_CALL_LIVE_RESERVE` (4) is how many
of those slots are kept for live photos. Batch photos, answer-card generation and guideline
tests share the other slots (12 at the defaults), so they cannot starve a live upload, and live
calls do not shrink that share while no more of them run than the reserve. A slot is held only
while the HTTP call runs and expires on its own if its holder dies. When the cap is full a call
waits for a free slot: up to `MODEL_CALL_WAIT_SECONDS` (60) in a worker, and up to
`MODEL_CALL_TEST_WAIT_SECONDS` (10) per try in the guideline test, whose calls try again until
`MODEL_CALL_WAIT_SECONDS` have passed since the test started and then answer
`503 MODEL_BUSY` (a chat message tries once). If
Redis cannot be reached the call goes ahead and a warning is logged; worker concurrency still
bounds the load. The log line "Model slot taken" carries `slots_in_use` and `slot_cap`; the
API's JSON logs show them, the workers' plain-text Celery logs only the message.
To count the slots from outside, remove the expired ones first, then count:

```bash
redis-cli ZREMRANGEBYSCORE brandphoto:model-call-slots -inf "$(date +%s)"
redis-cli ZCARD brandphoto:model-call-slots  # every call
redis-cli ZREMRANGEBYSCORE brandphoto:model-call-shared-slots -inf "$(date +%s)"
redis-cli ZCARD brandphoto:model-call-shared-slots  # the calls that are not live
```

### Batches and upload limits

The scheduler keeps the batch (`bulk`) queue topped up to
`ANALYSIS_BATCH_QUEUE_CAPACITY` photos (default 6, the batch worker's slots):
round-robin between users, the oldest batch first within a user, then the oldest
photo. Starting a batch only queues its runs in Postgres, so a cancel needs
nothing removed from Redis. Each photo it sends is logged as `Batch run sent`
with its run, batch and owner. Upload limits (`UPLOAD_LIVE_LIMIT`,
`UPLOAD_BATCH_LIMIT`, `UPLOAD_LIMIT_WINDOW_SECONDS`) are counted in Redis per
user. `BATCH_MAX_PHOTOS` (default 1,000) caps the photo records of one batch.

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
