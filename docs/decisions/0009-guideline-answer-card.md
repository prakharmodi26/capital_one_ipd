# ADR 0009: Guideline answer card compiled once and reviewed by a human

- **Status:** Accepted.
- **Date:** 2026-10-25.
- **Amends:** ADR 0004 (what a guideline version contains) and ADR 0007 (which
  calls the analysis makes).

## Context

The product needs one fixed list of questions to ask about every photo for a
brand, and that list has to follow the brand's own guideline text. Experiments
found that showing the model the whole guideline on every call adds cost
without better answers, that a fixed card of described answers is stable and
auditable, and that one compile of a guideline is structurally stable but not
word-for-word repeatable (`research/answer-card-research.md`). A prototype
(`prototype/`) built the whole flow and is the reference for it.

## Decision

- A guideline version carries an **answer card**: the list of criteria that a
  photo is scored on. The Markdown guideline stays the source of truth.
- The admin **generates** the card from the Markdown with one Qwen call that
  uses guided JSON against a fixed **meta-schema**. Code, not the model, adds the
  card version, the SHA-256 of the guideline text and the fixed photo summary
  block.
- Code validates the generated card (schema, unique ids, hash). A card that
  fails is retried once with the problems as feedback; if it still fails, no
  card exists.
- A **human reviews and edits** the card, and the admin saves guideline and card
  together. Saving fails when there is no card, the card breaks the meta-schema,
  or the card was generated from different guideline text than the one being
  saved.
- A guideline version cannot be used without its approved card. The card is
  immutable with its version and is never regenerated silently.
- Every analysis answers the whole card in **one model call**, plus a separate
  call for the fixed photo summary. The model sees the criteria and their
  score descriptions, not the guideline text.
- The user may add **context and instructions** for a submission. They are
  passed, clearly delimited, to every model call of that analysis, stored with
  the analysis provenance, and never change the guideline version, the card or
  any verdict. The summary then also returns a short response to the user.
- Per-photo subject grounding and sending measurements to the model are not part
  of the first version (see ADR 0010 and `VISUAL_ANALYSIS.md`).

The contract (card fields, prompts, call structure) is owned by
`AI_INTEGRATION.md`. The flow is in `WORKFLOWS.md`.

## Consequences

- Guideline authors who write rule IDs, weights, must-pass flags and score
  descriptions get a card that is copied almost verbatim. Plain prose also
  works but needs more review because the compiler merges, splits and weights
  rules on its own.
- Compiling takes minutes on the shared endpoint, longer than the synchronous
  cap in ADR 0008, so it runs as a background job with visible progress, not in
  the request and not per photo.
- The compile prompt, meta-schema and validator are versioned contracts and
  part of guideline provenance.
- A very long guideline can exceed the model context; the admin gets a clear
  error and shortens it.

## Alternatives considered

- **Give the model the full guideline on every analysis.** Roughly doubled
  input tokens with no measured accuracy gain.
- **A fixed card written by hand for all brands.** Cannot follow a guideline
  change and ignores brand-specific rules.
- **Let the model name and weight everything without review.** Names, weights
  and wording varied between compiles; human review is what makes the card
  trustworthy.
