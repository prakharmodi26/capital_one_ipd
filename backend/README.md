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
  `uv run python manage.py bootstrap_admin`. User management, access requests
  and guidelines also use real database rows. Analysis endpoints still return
  fixed fake data. See "Sprint 1 stubs" in `docs/API_CONTRACT.md`.

## Run the workers

Live and bulk analysis share one pipeline on two queues. Run a dedicated live
worker so a quick job never waits behind a batch:

```bash
uv run celery -A config worker -Q live -n live@%h --concurrency 2
uv run celery -A config worker -Q bulk,live -n bulk@%h --concurrency 4
uv run celery -A config beat    # periodic sweep that re-sends lost queued runs
```

On Windows, Celery's default pool does not work. Add `--pool=solo` (one task at
a time per worker process) for local development.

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
