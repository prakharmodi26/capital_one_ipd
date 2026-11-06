# ADR 0011: Analysis worker pipeline: two calls, checked replies, queue retries

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Amends:** ADR 0009 (how the card is answered per photo, and that a card is
  always required) and ADR 0010 (probabilities are now stored).
- **Supersedes:** the rule "invalid output receives up to two repair attempts"
  in `AI_INTEGRATION.md`, `ARCHITECTURE.md` and `PRODUCT_SPEC.md`, and the
  "exact-result reuse" and "two repair attempts" items of Phase 3 in
  `IMPLEMENTATION_PLAN.md`.

## Context

The pipeline that runs one analysis was specified in outline: a card call and a
summary call, validation, and repair of invalid output. A design session
(Sprint 3) fixed the details, using a benchmark of the provided endpoint
(about 79 calls, the 24-criterion card, see `AI_INTEGRATION.md`, Endpoint
facts):

- Identical requests at temperature 0 gave byte-identical replies, so asking
  again after a bad reply cannot help.
- Guided JSON enforced the schema in every adversarial call. The real failure
  is a cut-off reply (`finish_reason=length`).
- The card call takes about 32 s and the summary call about 8 s. Run in
  parallel they take as long as the card call alone. One combined call took
  37 to 47 s and shifted 1 of 72 scores and 3 of 24 mood answers.

## Decision

**Inputs.**

- One image-prep step is shared by the analysis worker and the admin guideline
  test: EXIF orientation, ICC to sRGB, alpha on white, a capped longest side, a
  metadata-free JPEG, and the whitelisted metadata (`VISUAL_ANALYSIS.md`). The
  model copy is stored once per image and reused on retries. A display
  thumbnail of about 320 px is made at upload and served by
  `GET /submissions/{id}/thumbnail`.
- Optional user context (at most 2,000 characters) on a live upload or a batch
  start is stored with each run and passed to both model calls.
- A guideline version is only ever saved together with its answer card; there
  is no switch to turn that off. Live uploads and batch starts are refused with
  `409 NO_ANSWER_CARD` when the active version has no card (versions saved
  before cards existed). A worker that meets such a run fails it as
  `answer_card_missing`.

**Two calls, all or nothing.**

- The card call answers every criterion and the mood words, with score
  probabilities. The summary call writes the photo summary, plus
  `response_to_user` when context was given. That reply answers from what is
  visible and never judges pass or fail. The two calls run in parallel.
- A run succeeds only when both replies are valid. A partial answer is never
  saved as a success.

**Every reply is checked.** The stop reason must be a normal stop, the reply
must pass the full schema, and every criterion of the pinned card must be
answered exactly once. A reply that fails the check fails the run at once as
`model_output_invalid`, or `model_output_too_long` when it was cut off. There is
no automatic repair or re-ask. A person can still retry the run by hand.

**Automatic retries** happen only for connection errors, timeouts and 429/5xx,
up to 3 tries in total. The attempt is recorded and the run goes back to
`queued` with a `retry_at` time (defaults 10 s, then 30 s, with small random
jitter), so no worker waits idle. If one of the two calls already succeeded,
only the failed call is redone.

**Failure codes.** Every failed run carries `error_code`, a fixed safe
`error_message` and `can_retry`, on both the status and the full run:

| Code | Meaning | `can_retry` |
| --- | --- | --- |
| `model_unreachable` | Could not connect | true |
| `model_timeout` | The call timed out | true |
| `model_busy` | 429 or 503 | true |
| `model_error` | Other 5xx | true |
| `model_output_invalid` | The reply broke the schema | true |
| `model_output_too_long` | The reply was cut off | false |
| `image_missing` | The photo is not in storage | false |
| `answer_card_missing` | The guideline has no card | false |
| `abandoned` | A worker crashed and tries ran out | true |
| `internal_error` | Anything else | true |

**Attempt records.** Each try keeps its outcome, error code, latency, model
request id and the raw model replies. Raw replies are never written to logs.
`GET /analysis-runs/{id}/attempts` shows each attempt's number, times, outcome
and error code to everyone; the raw replies and the model request id are shown
to admins only.

**Status.** `GET /analysis-runs/{id}/status` returns the status, the try number
and maximum tries, `retry_at` while waiting to retry, `error_code`,
`error_message` and `can_retry` when failed, and the created, started and
finished times. It has no queue position.

**Retry of one failed photo.** `POST /analysis-runs/{id}/retry` keeps the run's
pinned versions and puts the same run back on the live queue. Only the photo's
uploader or an admin may use it. It counts against that user's live upload
limit (ADR 0014). It accepts any failed run: `can_retry` is a hint for the UI,
which offers the Retry button only when it is true, and the server does not
enforce it. A run that is not failed, including a second press, gets `409`, and
so does a batch photo whose batch is `cancelling` (`BATCH_CANCELLING`, as for
retry failures). A retried photo of a completed batch makes the batch read
`processing` again until no photo is queued or processing (ADR 0014). A manual
retry starts a new round with a fresh budget of tries, and attempt numbers keep
counting up, so history is never rewritten.

**Score probabilities.** Each criterion answer stores the probability of every
possible answer plus the chosen answer's confidence. Both are null when the
model gives no log-probabilities.

The API shapes are in `API_CONTRACT.md`. The exact prompts, schemas and result
version stay evolving contracts owned by `AI_INTEGRATION.md`.

## Consequences

- A person sees one of ten stable failure codes and a retry decision; no raw
  provider text reaches the browser.
- A bad reply costs one model call, not three.
- Retry waits do not hold workers, so the batch worker's six slots stay useful
  during a model outage (ADR 0012 adds the outage pause).
- Raw replies are sensitive data in PostgreSQL. They are admin-only and are
  covered by the retention rules for restricted data.
- A card that the model keeps answering badly fails with the same code every
  time; the person's recourse is a changed guideline or card, not another call.
- Two calls cost more tokens than one combined call (5.8k against 5.1k prompt
  tokens in the benchmark) but no more time.

## Alternatives considered

- **Repair by re-asking with the validation errors.** Rejected: identical
  requests return identical replies, and the failure that does occur (a
  cut-off reply) is not repairable by asking again.
- **One combined call.** Rejected: 5 to 15 s slower than the card call alone,
  and it shifted one score and three mood answers.
- **Two calls in series.** Rejected: adds about 8 s to every photo.
- **Waiting out a retry delay inside the worker.** Rejected: it holds a model
  slot and a worker for nothing. Re-queueing with a due time frees both.
- **A partial success** (card answered, summary failed). Rejected by the
  product rule that a partial analysis never becomes a successful result.
