# ADR 0015: Verdict, human review and pixel measurements deferred

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Amends:** ADR 0005 (verdicts and human review), ADR 0010 (what waits for a
  decision policy) and ADR 0007 (when measurements are computed and stored).

## Context

ADR 0010 already decided that no overall verdict is computed until a decision
policy exists, which needs human-labeled calibration data. The review workflow
and the fake `/review-queue` endpoint of the first sprint still sat in the API
and the specification as if they were coming next. Pixel measurements were
specified as part of every analysis.

## Decision

**Scope ends at a validated answer card and photo summary.** The pipeline ends
when the model has answered the answer card and written the photo summary, and
code has checked those answers for errors.

- There is no verdict, no per-criterion Passed/Failed, and no human-review
  queue or review endpoints for now. Verdict and human review come later as
  separate work, under ADR 0005 and ADR 0010 as written.
- The fake `GET /review-queue` endpoint and the verdict fields
  (`computed_verdict`, `effective_verdict`) are removed from the API. The
  existing database columns, the review-event table and the aggregate version
  stay, unused and empty. Nothing is migrated.
- The admin guideline test answers only the answer card. Its provisional
  `test-v0` analysis, with a preview verdict and pass/fail characteristics, is
  removed; guideline text with no matching answer card gets `409
  NO_ANSWER_CARD`, asking the admin to generate the card first.
- The history has no verdict or failed-criterion filter, and the role table has
  no "resolve" capability for now. The permission rules for review in ADR 0005
  stay the target for when review returns.
- Review work is paused as a whole, including the review UI.

**Pixel measurements are built last.**

- They are computed on the same prepared image the model sees (a port of the
  prototype's measurement pack), stored with the run, and returned by the API
  for optional display.
- They are never sent to the model.
- They are built and wired in only after a separate go-ahead and after every
  other Sprint 3 task. `opencv-contrib-python-headless` (the saliency module
  ships only in the contrib build), `scikit-image` and `numpy` are accepted at
  that time, not before.
- Until then the run's `measurements` and `measurement_pack_version` stay null.

## Consequences

- The frontend builds the result page from scores, weights, evidence, mood
  words and the summary only.
- The API contract already carries the measurement fields as null, so adding
  measurements later adds no breaking change.
- No decision-policy code, verdict calculation or review concurrency is built or
  tested in this phase.
- The first-sprint tests of the review queue are removed with the endpoint.

## Alternatives considered

- **Keep the review queue as a placeholder.** Rejected: a queue that is always
  empty, or fed by a fake verdict, misleads the team.
- **Compute measurements now, show them later.** Rejected: the measured
  attributes did not improve model answers in the experiments, and the libraries
  are heavy; deferring them keeps the first pipeline small.
