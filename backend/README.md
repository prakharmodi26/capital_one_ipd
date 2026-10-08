# Backend

Django 5.2 + Django REST Framework. Python 3.12, managed with [uv](https://docs.astral.sh/uv/).

## Run it

```bash
cp backend/.env.example backend/.env      # then set real local passwords
set -a; . backend/.env; set +a
docker compose -f infra/docker/compose.yaml up -d   # Postgres, Redis, MinIO

cd backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

- Is it running? `GET http://localhost:8000/api/v1/health`
- Is the database connected? `GET http://localhost:8000/api/v1/ready` (503 if not)
- Logs print to the terminal as JSON, one line per event. Change how much you
  see with `LOG_LEVEL` in `backend/.env`. More in "Logging" in `CONTRIBUTING.md`.
- Interactive API docs: <http://localhost:8000/api/docs> (schema at `/api/schema`)
- Sprint 1 endpoints are stubs with fixed fake data. Sign in as
  `user@example.com` or `admin@example.com` with password `password`.
  See "Sprint 1 stubs" in `docs/API_CONTRACT.md`.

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
