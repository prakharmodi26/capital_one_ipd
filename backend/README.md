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
