# The Django API, the Celery workers and the scheduling process all run from this one image;
# infra/docker/compose.yaml picks the command. Build context: this directory, plus the
# brandcheck package (the shared rule scorer) as the named context `brandcheck`:
#   docker build --build-context brandcheck=packages/brandcheck backend

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
# Dependencies first, so editing the code does not reinstall them. pyproject.toml finds the
# brandcheck package at ../packages/brandcheck; it is installed into the venv like any other.
COPY --from=brandcheck pyproject.toml README.md /packages/brandcheck/
COPY --from=brandcheck src /packages/brandcheck/src
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app . .
USER app
EXPOSE 8000
CMD ["uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000"]
