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
- Must-pass criteria that scored 25 or 0 are listed next to the score, so a
  high average cannot hide a broken must-pass rule.
- The score is worked out when a run is read (`modules/analysis/brand_score.py`)
  and never stored. Old runs get it, the stored result is unchanged, and
  changing the formula means bumping `score_version` (`score-1`).
- The admin guideline test returns the same score.
- It is not a verdict. There is no threshold, no pass or fail and no review
  queue. ADR 0005 and ADR 0010 still govern those, once labeled photos exist to
  set a policy.

## Consequences

- The UI shows "Brand match N%" above the criteria and lists low must-pass
  criteria.
- The weights 3, 2 and 1 are a starting point, not calibrated. Labeled photos
  can tune them later with a new `score_version`.

## Alternatives considered

- **A provisional pass/fail per criterion.** Rejected by the team: a threshold
  without labeled data would be read as a decision.
- **Let a failed must-pass rule cap the score.** Rejected for now: it mixes a
  policy into the number. Listing the low must-pass criteria keeps them visible
  without deciding for the reader.
