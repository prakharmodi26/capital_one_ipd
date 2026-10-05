# ADR 0007: Hybrid measured and model analysis

- **Status:** Accepted.
- **Date:** 2026-10-01.

## Context

Qwen3-VL judges brand photography well on perceptual criteria but is unreliable on
numbers (brightness, dominant colors, geometry), over-trusts text that contradicts
the image, and reports high confidence when wrong. A literature and experiment
review (`docs/research/literature-review.md`) found that comparable systems either
pass the whole image and rules to one model, or measure in code and pass numbers on.
No source measured which is better.

## Decision

- Compute measurable attributes in code and pass them to Qwen as labeled,
  possibly-wrong measurements (`VISUAL_ANALYSIS.md`).
- Use two Qwen calls: subject grounding, then analysis.
- Use only a whitelist of numeric and enumerated metadata fields.
- Cross-check Qwen's judgments against the measurements. Disagreement leads to
  `needs_review`.
- Add a descriptive mood block to the analysis result.
- Use classical libraries only: Pillow, NumPy, OpenCV, scikit-image. No learned
  model other than Qwen in the MVP.
- Use only permissive licenses (MIT, Apache-2.0, BSD), because the project is
  open source.

## Consequences

- The measurement pack and cross-check rules are versioned and part of result
  provenance and reuse.
- Thresholds are decided during evaluation, not in documents.
- No new service or model hosting is added. A specialist model requires a new
  decision record.
- Perspective assessment, a specialist subject-box cross-check, C2PA reading, and
  CLIP phrase-pair scoring are deferred.

## Alternatives considered

- **Qwen alone with a rubric prompt.** Simplest, matches the published systems, but
  weak on measurable attributes and numbers.
- **Specialist aesthetic or quality models** (ArtiMuse, DeQA-Score, Q-Align,
  `pyiqa`). They score beauty or technical quality rather than guideline compliance,
  are heavy, and several have non-commercial or unclear licenses.
- **Specialist detectors as the primary subject box.** Better on clean single
  objects, worse on non-COCO subjects, and would add a GPU service.
