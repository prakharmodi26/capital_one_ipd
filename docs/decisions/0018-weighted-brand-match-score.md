# ADR 0018: A weighted brand match score per photo, without pass or fail

- **Status:** Accepted.
- **Date:** 2026-11-07.
- **Amends:** ADR 0010 and ADR 0015 (what a run returns before a decision
  policy exists). Backlog 9.3.

## Context

ADR 0015 removed the per-criterion Passed/Failed and the review queue until a
decision policy exists. Capital One still asked for one number per photo that
says how close it is to the brand, such as "82% match", next to the score and
confidence of each criterion. The team agreed to give a score instead of pass
or fail.

## Decision

- Each run gets `brand_score`: the weighted average of its numeric criterion
  scores. High weight counts 3, medium 2 and low 1, matching the card's weight
  words.
- `cannot_assess` and `not_applicable` are left out of the average, not counted
  as 0, and are counted separately.
- A must-pass criterion is meant to be met fully, so every must-pass criterion
  below 100 is listed next to the score and caps it. The worst one sets the
  cap: 80 for a 75, 60 for a 50, 40 for a 25 or 0. Without a cap, a photo that
  is perfect on every other rule but breaks a strict one would show about 90%.
  The average before the cap is returned as `uncapped_score`, with `capped`
  and `cap`, so people can see what the cap changed (`score-2`).
- Averages round halves up (12.5 becomes 13).
- The score is worked out when a run is read (`modules/analysis/brand_score.py`)
  and never stored. Old runs get it, the stored result is unchanged, and
  changing the formula means bumping `score_version` (now `score-2`).
- The admin guideline test returns the same score.
- It is not a verdict. There is no threshold, no pass or fail and no review
  queue. ADR 0005 and ADR 0010 still govern those, once labeled photos exist to
  set a policy.

## Consequences

- The UI shows "Brand match N%" above the criteria and lists must-pass
  criteria below 100 and the cap.
- The weights 3, 2 and 1 and the caps (80, 60, 40) are a starting point, not calibrated. Labeled photos
  can tune them later with a new `score_version`.

## Alternatives considered

- **A provisional pass/fail per criterion.** Rejected by the team: a threshold
  without labeled data would be read as a decision.
- **Only list low must-pass criteria, without a cap** (`score-1`). Replaced: a
  photo that broke a strict rule could still show 90%, which reads as on-brand.
- **Drop the score to 0 when a must-pass rule fails.** Rejected: that is a
  pass/fail decision in disguise, which ADR 0015 defers. The caps keep a
  photo with a broken strict rule clearly low while the rest of the score still
  means something. The values are a starting point to check against the
  labelled dataset.
