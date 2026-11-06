# ADR 0014: Batches, uploads, permissions, rate limits and history

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Amends:** `PRODUCT_SPEC.md` (Bulk analysis, History and search) and
  ADR 0003 (bulk cancellation, retry and fairness).

## Context

Batches were specified as a draft of up to 1,000 JPEG/PNG files with start,
cancel, retry, rename, export and invalid files as per-item failures. The
design session fixed how photos reach a batch, who may act on it, how it is
started and counted, how uploads are limited, and what the history reads from.

## Decision

**Batch flow.**

- Create a draft batch, then upload one photo per request; the browser sends a
  few at a time (up to 4). Zip files are opened in the browser and never sent to
  the server: the backend accepts no zip.
- A photo is accepted when it is a real JPEG or PNG, at most 20 MB and 40 MP,
  that decodes cleanly, and is stored. Otherwise it is recorded on the batch as
  a rejected photo with a stable `rejection_code` and a safe message (no image
  is stored), so it still shows after a refresh. A rejected file is a `201`
  response, not an error.
- A batch holds at most 1,000 photo records, accepted and rejected together.
  More gets `409 BATCH_FULL`.
- Start, with optional context (at most 2,000 characters), pins the active
  guideline, locks membership and queues every accepted photo. It is refused
  with `409 BATCH_EMPTY` when there are no accepted photos, and with
  `409 NO_ANSWER_CARD` when the active version has no card.
- List batches newest first, filterable by creator and status. Get one batch
  with progress counts and list its photos with their status.
- Cancel a started batch: queued and waiting photos are cancelled at once and
  running ones finish. Retry the failed photos, all of them whatever their
  `can_retry` (ADR 0011); they go back through the fair rotation (ADR 0012), not
  the live queue.
- A batch is `completed` when no photo is queued or processing (every photo is
  succeeded, failed, cancelled or rejected), and goes back to `processing` when
  failed photos are retried. Drafts stay
  until deletion exists.
- Batch export and rename come later.

**Permissions.** Everyone can see every batch. Only the creator or an admin can
upload into a draft, start it, cancel it, or retry its failed photos. Only a
photo's uploader or an admin can retry one failed photo (ADR 0011).

**Upload rate limits** per user, counted in Redis like the sign-in limit:

- Live uploads plus single-photo Retry presses: 30 per minute.
- Batch photo uploads: 600 per minute.
- Over a limit: `429 RATE_LIMITED` with `Retry-After`.
- If Redis is down, uploads are allowed and a warning is logged.
- Every number is a setting (ADR 0016).

**Real data.** Submissions, runs, history and batches come from the database.
Submission, history and batch-photo responses include `uploaded_by` (id and
username). History filters are: filename contains, status, uploader, date
range, batch, guideline version, and live or batch. History is newest first,
with the existing pages. There are no verdict or failed-criterion filters
(ADR 0015). The thumbnail and download endpoints require sign-in, like every
other read.

## Consequences

- One request per photo keeps each upload small and its result independent; a
  1,000-photo batch is many requests, so the rate limit is high (600 a minute).
- A batch with many bad files still shows every file and why it failed.
- The browser owns zip extraction and per-file checks before upload.
- Photos in a draft batch have a submission but no run until start, so they do
  not appear in history before then.
- Rejected items need their own record, since they have no image or submission
  (`DATA_MODEL.md`).

## Alternatives considered

- **One multi-file upload request.** Rejected: one bad or oversized file would
  fail or stall the whole request, and progress would not survive a refresh.
- **Accept zip files on the server.** Rejected: it adds an archive-bomb attack
  surface for no gain; the browser can do it.
- **Push every batch run to Redis at start.** Rejected in ADR 0012: it cannot be
  fair between users and makes cancel slow.
