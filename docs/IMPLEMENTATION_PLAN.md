# MVP implementation plan

## Planning principles

- Build vertical slices that leave the repository runnable.
- Establish immutable/versioned boundaries before storing model results.
- Use one live/bulk analysis pipeline from the beginning.
- Keep the exact guideline and output contracts evolvable behind versions.
- Prefer measurable acceptance criteria over elapsed-time estimates.

This plan defines sequencing. It does not override the product specification.

**Rule levels** (decision record 0019) take precedence over the phase text below
where they differ: the card is the admin's rules (Meets, Misses, Mixed, Not a
fault), each rule is judged in its own model call as meets, mixed or misses with
a justification, and there are no scores, weights, must-pass flags, confidence,
mood words or photo summary.

**Sprint 3 changes** (decision records 0011 to 0016) take precedence over the
phase text below where they differ: there is no repair of invalid model output
and no exact-result reuse; the scope of the analysis phases ends at a validated
answer card and photo summary, so the verdict, the review queue and the review
endpoints of Phase 4 are deferred; pixel measurements are built last; batch
photos share workers fairly through a scheduling process with a shared model-call
cap; and the model is replaceable behind `VISION_MODEL_*` settings.

The prototype in `prototype/` is the reference for the guideline-to-answer-card and
photo-analysis flow. The capability checklist in `prototype/README.md` is the
parity target: each item must be present in `backend/` and `frontend/` by the
end of phases 2 and 3, and the prototype's behavior is the starting point for
their tests.

## Phase 0: Repository foundation

### Deliverables

- Python project configuration and dependency locking.
- React/Vite frontend and Python/Django backend scaffolding.
- Domain-focused Django applications and shared Python modules.
- Django REST Framework, Celery, Pydantic, Pillow, NumPy, OpenCV, scikit-image,
  OpenAI Python SDK, and pytest foundations.
- Docker Compose with PostgreSQL, Redis, and MinIO.
- Django baseline migrations.
- Validated environment configuration and `.env.example`.
- Python linting, formatting, unit-test, migration-check, and React/Vite build
  scripts.
- Continuous integration running repository checks.
- Health/readiness endpoints and structured logging foundation.

### Acceptance criteria

- One documented command starts local infrastructure and applications.
- One documented command runs all static checks and tests.
- No production secret is committed.
- API, worker, and web can reach their required local dependencies.

## Phase 1: Identity and shared shell

### Deliverables

- Initial-admin bootstrap.
- Email/password sign-in and sign-out.
- Secure server-managed cookie sessions and CSRF protection.
- User/admin authorization guard.
- Admin user creation, deactivation, role change, and password reset.
- Shared navigation and protected application shell.
- Audit events for account administration.

### Acceptance criteria

- Deactivated users lose active sessions and cannot sign in.
- Users cannot invoke admin operations through direct API calls.
- Historical username attribution survives deactivation.
- Authentication and permission tests cover denial paths.

## Phase 2: Guideline management

### Deliverables

- Immutable guideline versions and one active pointer.
- Markdown editor with import/export.
- Temporary uploaded-image test and temporary chat.
- `Save and use` activation.
- Version history and rollback.
- Optimistic concurrent-edit protection.
- Answer card: the versioned meta-schema, the compile prompt, background
  generation (minutes long, so a job and not a request), code validation and
  the fixed photo summary block, old-format conversion on read.
- Card review editor: criteria with weight, must pass, definition and five score
  descriptions, mood words, readable preview, read-only raw JSON, Markdown
  preview, and a guideline template with writing guidance.
- Save guideline and card together; refuse without a valid card or on a hash
  mismatch.
- Initial versioned guideline parser, prompt template, and output schema. The
  decision-policy interface stays a placeholder until the policy is decided.

### Acceptance criteria

- Temporary tests never appear in ordinary history.
- Refreshing the editor discards temporary test state.
- Historical guideline content cannot be modified.
- Concurrent stale activation fails without lost work.
- A version cannot be saved without a valid card generated from exactly its
  text, and a card never regenerates silently.
- The temporary test runs the reviewed card, not a separate provisional contract.
- Rollback records an activation event.

## Phase 3: Live analysis vertical slice

### Deliverables

- JPEG/PNG upload with 20 MB validation.
- Object storage, SHA-256, metadata, thumbnail, and inference derivative.
- Submission and analysis-run state machine.
- Celery high-priority live queue through Redis.
- Qwen adapter using the OpenAI Python SDK, with a deterministic test stub.
- Whitelisted metadata extraction and the versioned measurement pack
  (`VISUAL_ANALYSIS.md`), tested on fixture images.
- One shared image preparation step feeding both the model derivative and the
  measurements; measurements stored with the run, not sent to the model.
- The card call (all criteria and mood words in one request) and the photo
  summary call, with the optional user context passed to both.
- Score-token probabilities read in the adapter (storing them is an open
  question).
- Structured-output validation and two repair attempts.
- Output sanitization.
- Result page (summary and response first, then criterion scores, weights and
  mood words), provenance view, status polling, and original download.
- Decision-policy execution is deferred until a policy is decided.
- Manual retry and exact-result reuse.

### Acceptance criteria

- Browser disconnects do not lose submitted work.
- Invalid model output cannot become a successful analysis.
- The user's context reaches every model call, is stored with the run, and
  never changes the card or the guideline version.
- Answers outside the allowed set, missing criteria and duplicate ids are
  rejected.
- Free-text image metadata never reaches a prompt.
- Result reuse requires every specified version match.
- Duplicate submissions retain independent history.
- A failed newer run does not replace a successful primary run.

## Phase 4: Review, history, and shared chat

### Deliverables

- Shared paginated history and agreed filters.
- Shared `needs_review` queue.
- Append-only human review events with comments and username signatures.
- Admin override and return-to-review flow.
- Optimistic review concurrency.
- One immutable shared conversation per successful run.
- Streaming when supported and context summarization when required.
- Reanalysis using original or current versions.

### Acceptance criteria

- Regular users can transition only from `needs_review`.
- Admins can make every agreed transition with a comment.
- Concurrent stale review writes return a conflict.
- Chat never changes analysis or verdict data.
- Reanalysis creates a new conversation and isolated review history.

## Phase 5: Bulk analysis

### Deliverables

- Draft batch creation and browser multi-select upload.
- Maximum 1,000 items with per-file validation.
- Membership lock at processing start.
- Bulk-priority jobs on the same analysis pipeline.
- Per-item and aggregate progress.
- Cancel pending work and finish running work.
- Retry failed items.
- Batch naming/notes and agreed editing restrictions.
- Flattened CSV and lossless JSON export.

### Acceptance criteria

- One invalid file does not fail valid items.
- Live jobs receive priority without preempting active work.
- Progress survives API and browser restarts.
- Cancellation behavior is deterministic and audited.
- Export represents mixed success/failure states accurately.

## Phase 6: Deletion and hardening

### Deliverables

- Admin deletion with required reason.
- Recently Deleted view and ten-day restoration.
- Idempotent purge worker and minimal tombstones.
- Reference-safe physical image deletion.
- Audit UI and restricted raw-response access.
- Queue recovery, orphan-job reconciliation, and dependency failure handling.
- Operational metrics, dashboards, and runbooks.
- Security review and upload abuse limits.

### Acceptance criteria

- Normal users cannot access scheduled records.
- Batch restore restores its complete logical group.
- Purging one duplicate never breaks retained submissions.
- Logs contain no prohibited payloads or secrets.
- Recovery tests cover process crashes between database and queue operations.

## Deferred work

- Email notifications.
- Development-side evaluation suite and datasets (`VISUAL_ANALYSIS.md` lists
  the planned datasets and tests).
- Perspective assessment, a subject-grounding step or specialist subject
  detector, measurement-based cross-checks, and AI-provenance (C2PA) reading.
- The decision policy and verdict, which wait for human-labeled calibration data
  (`research/answer-card-research.md`).
- Model training or fine-tuning.
- Corporate single sign-on.
- External service credentials and integration documentation.
- Webhooks, server-side ZIP upload, and campaign/project metadata.
- Multi-brand tenancy.

## Cross-cutting test matrix

Every phase must consider:

- Happy path.
- Authentication and authorization denial.
- Invalid input.
- Stale concurrent writes.
- Dependency timeout and recovery.
- Idempotent retry.
- Audit-event creation.
- Scheduled-deletion visibility.
- Historical version readability.

## Definition of MVP complete

The MVP is complete when all included product behaviors are implemented, the
critical end-to-end workflows pass in a Dockerized environment, permission and
concurrency boundaries are tested, and the documentation matches the shipped
behavior. Deferred features do not block MVP completion.
