# ADR 0013: No duplicate result reuse

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Supersedes:** the "Duplicate reuse" workflow in `WORKFLOWS.md`, the result
  reuse rule in `PRODUCT_SPEC.md` (Duplicate handling) and `AI_INTEGRATION.md`
  (Result reuse), and pipeline step 4 in `ARCHITECTURE.md`.

## Context

The specification allowed a new submission to copy an earlier successful result
when the image hash, guideline, model, prompt, schema, decision policy and
measurement pack all matched, and recorded `reused_from_analysis_id`.

## Decision

Every upload, retry and reanalysis calls the model. A result is never copied
from an earlier run of the same image.

- Each upload still creates an independent submission, run, chat and deletion
  lifecycle (unchanged).
- Storage may still keep one physical image object while records reference it.
  That is a storage detail; it does not share results.
- The `reused_from` column on `AnalysisRun` stays in the schema, unused. It is
  not removed by a migration in this change.
- Uploading the same bytes twice therefore costs two analyses.

## Consequences

- The pipeline has one path: no reuse check, no eight-way version match to keep
  correct, and no "reused" marker in technical metadata.
- Repeated uploads of the same file use model capacity. The upload rate limits
  and the model-call cap (ADR 0012, ADR 0014) bound that cost.
- Because identical requests return identical replies at temperature 0, two
  runs of one image with the same pinned versions normally agree; a changed
  guideline, model or prompt gives a different result, which is the point of a
  reanalysis.

## Alternatives considered

- **Keep reuse keyed on the hash and every version.** Rejected: it adds a rule
  and a state to the pipeline for a saving the product does not need now.
