# ADR 0004: Immutable guideline versions and pinned provenance

- **Status:** Accepted.
- **Date:** 2026-09-15.

## Context

Administrators need to edit and test portable Markdown instructions. Historical
results must remain understandable after the instructions, prompts, schemas,
policies, or model versions change.

## Decision

Make every saved guideline version immutable. `Save and use` creates and
activates a new version; rollback reactivates an existing version. Every
analysis pins the guideline, prompt-template, output-schema, decision-policy,
and model provenance used at submission time.

Temporary tests are not retained in ordinary product history.

## Consequences

- Historical results remain reproducible and auditable.
- Guideline changes do not automatically reprocess old submissions.
- Reanalysis creates a new run instead of rewriting an old result.
- The guideline grammar and analysis schema may evolve safely through explicit
  version readers and adapters.
- Storage grows with versions and runs, which is an accepted audit cost.

