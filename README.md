# Alignly

Alignly checks brand photos against a company's photo guidelines. An admin turns a written guideline into an answer card: one entry per rule, describing what a photo that meets, partly meets, or misses that rule looks like. For each photo, a vision model first picks the rules that apply, then checks the photo against each one. Every rule gets meets, mixed or misses, with a short reason.

We built it with Capital One's Brand Tech team for the Virginia Tech Industry Project course, Fall 2026.

Demo video: https://youtu.be/KblSG5zBQPU

## What's in the repo

| Folder | What it is |
|---|---|
| `packages/alignlyphotos/` | The alignlyPhotos Python package (on PyPI), our main deliverable |
| `backend/` | Django API and background workers for the web app |
| `frontend/` | React web app |
| `infra/docker/` | Docker Compose file that starts the whole web app |
| `docs/` | Spec, architecture, API and data model. `decisions/` has our decision records, `research/` our research notes and Capital One reference material |

## What you need

- Docker Desktop, to run the web app
- Python 3.12 and [uv](https://docs.astral.sh/uv/), for the package and the backend tests
- Node.js 22, for the frontend tests
- A vision model with an OpenAI-compatible API: its address, key and model name. We used Qwen3-VL on our own server. The tests don't need a model.

## Run the web app

1. Copy the settings file:
   `cp backend/.env.example backend/.env`
2. In `backend/.env`, fill in `VISION_MODEL_BASE_URL`, `VISION_MODEL_API_KEY` and `VISION_MODEL_NAME`. Also set `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_USERNAME` and `BOOTSTRAP_ADMIN_PASSWORD` for your first admin account.
3. Start everything:
   `docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d --build`
4. Create the admin account:
   `docker compose --env-file backend/.env -f infra/docker/compose.yaml exec api python manage.py bootstrap_admin`
5. Open http://localhost:8080 and sign in with that account.
6. To try it:
   - In **Brand guidelines**, import `packages/alignlyphotos/examples/capital-one-guideline.md`, then press **Build rules** and **Save and use**.
   - In **Analyze image**, upload a photo.

To stop it: `docker compose --env-file backend/.env -f infra/docker/compose.yaml down`

## Use the package on its own

```
pip install alignlyPhotos
export VISION_MODEL_BASE_URL=... VISION_MODEL_API_KEY=... VISION_MODEL_NAME=...
alignlyphotos make-card packages/alignlyphotos/examples/capital-one-guideline.md -o capital-one-guideline-card.md
alignlyphotos check photos/ --card capital-one-guideline-card.md --html report.html
```

The full guide is in `packages/alignlyphotos/README.md`.

## Run the tests

**Package** (111 tests, about 20 seconds):
```
cd packages/alignlyphotos
uv venv && uv pip install -e ".[test,mcp,anthropic]"
uv run --no-sync pytest
```

**Backend** (902 tests, 5 to 20 minutes depending on the machine; needs the database from Docker):
```
docker compose --env-file backend/.env -f infra/docker/compose.yaml up -d postgres
cd backend
uv sync --group dev
uv run pytest
```

**Frontend** (125 tests):
```
cd frontend
npm ci
npm test
```

GitHub runs the backend and frontend tests on every push, and the package tests on every push that changes the package.

## Team

Alejandro Castillo Valero, Prakhar Modi, Samir Ghafoori, Sreeram Ravichandran, Gayatri Kamtala
