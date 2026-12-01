# ADR 0020: The backend scores with the brandcheck package's rule scorer

- **Status:** Accepted.
- **Date:** 2026-12-01.
- **Amends:** ADR 0006 (what the backend's code is made of). Builds on ADR 0019
  (rule levels, one rule per call), whose scorer it moves into the package.

## Context

brandcheck (`packages/brandcheck`) is the Python package Capital One's team can
use without the app: they write a brand's rules in code and check photos. The
owner decided the app and the package must behave identically: the same rule
prompts, model calls, reply checks and answers for the same card and photo.
Two copies of that code would drift.

## Decision

- The rule scorer (card format and validation, prompts, request builders, the
  picture-kind check, reply checks and answer mapping) lives once, in
  `brandcheck.scorer`, plain Python with no Django, database or Celery imports.
  Image preparation lives once, in `brandcheck.images`.
- The backend depends on the package by path (`[tool.uv.sources]` in
  `backend/pyproject.toml`) and imports both. `modules/analysis/card_analysis.py`
  and `shared/image_prep.py` only feed them the app's settings and adapter.
- The backend image installs the package from the named build context
  `brandcheck` (`docker build --build-context brandcheck=packages/brandcheck backend`;
  compose passes it as an additional context).
- `backend/tests/test_package_parity.py` sends the same card and photo through
  the app's path and the package's `check_photo` and requires the same model
  calls and answers.

## Consequences

- A change to a prompt, schema or token budget is made once, in the package,
  and bumps `PROMPT_VERSION` for both.
- The package stays a library: no Django, storage or queue code goes into it.
- The display-only photo summary call (restored 2026-12-01) is app code in
  `modules/analysis/card_analysis.py`, not part of the package: the package's
  calls and results have no summary, and the parity test compares the rule
  calls only.
  The pipeline's claims, retries, partial results and provenance stay in the
  backend.
- Editing the package needs a `uv sync` in `backend/` before the backend sees it
  (the package's `cache-keys` make uv rebuild it when its source changes).
