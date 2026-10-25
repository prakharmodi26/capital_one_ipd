# ADR 0010: Percentage scores and weights per criterion; no overall verdict yet

- **Status:** Accepted. The decision policy it defers is an open question
  (`research/answer-card-research.md`).
- **Date:** 2026-10-25.
- **Amends:** ADR 0005 (when a verdict exists) and ADR 0007 (grounding and
  measurements).

## Context

Experiments compared free text, anchored 0 to 100 numbers and described levels
as the form of a model's answer. Free text could not be mapped reliably, a free
0 to 100 number collapsed onto a handful of values, and described levels were
the clearest form. The same experiments found the model approves most photos
that break a rule, so any overall decision built on its answers now would not
be defensible. How to turn scores into a decision is a hard problem that needs
human-labeled data first.

## Decision

- Each criterion is answered on a fixed five-step scale: **100, 75, 50, 25 or
  0** percent. 100 is the guideline's desired condition for that criterion and
  0 its contrary; 75 and 25 lean toward them; 50 means both are visibly
  present. Every step has a written description in the card.
- Two further answers are not scores: **cannot assess** (the image or the
  supplied context does not settle it) and **not applicable** (the criterion
  does not apply to this photo). They are shown as "Can't assess" and "N/A" and
  never mapped to a number.
- Every criterion has a **weight** (`high`, `medium`, `low`) saying how much it
  counts, and a separate **must pass** flag for hard requirements. Weight
  replaces the earlier word "importance".
- The model gives the score first and one short evidence sentence second. The
  evidence is for people only and is never parsed.
- The adapter keeps the probabilities of the score token (`AI_INTEGRATION.md`).
  Because every score starts with a different token, they are exact. One small
  confidence number may be shown; probabilities are uncalibrated and decide
  nothing.
- **No overall verdict is computed until a decision policy is decided.** Results
  show per-criterion scores and weights. The backend remains the only place that
  may turn scores into a verdict, never the model or the browser, and the review
  workflow in `PRODUCT_SPEC.md` applies once a policy exists.
- The photo summary and the mood words are descriptive. Neither is a compliance
  signal.

## Consequences

- The result envelope is a list of criterion answers plus the summary, not a
  list of pass/fail statuses.
- Aggregation, thresholds, the meaning of must pass and the review band are
  open questions that need calibration data; they must not be invented in code.
- Scores can be compared across versions only when the scale and card version
  match.
- Downstream features that need a verdict (review queue, filters by verdict,
  CSV verdict column) wait for the policy.

## Alternatives considered

- **Free 0 to 100 number.** Compressed onto very few values and tied often.
- **Pass, fail, unsure statuses.** Hide the strength of a judgment and force a
  cutoff before data exists.
- **Model-authored overall verdict.** The model approved most rule-breaking
  examples and cannot be the authority.
