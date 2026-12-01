# ADR 0019: Rules judged as meets, mixed or misses, one rule per model call

- **Status:** Accepted.
- **Date:** 2026-12-01.
- **Supersedes:** ADR 0018 (the brand match score) and, in ADR 0010, the
  0 to 100 scores, weights, must-pass flags and score probabilities. ADR 0010's
  "no overall verdict yet" stands. Amends ADR 0009 (the card is written by the
  admin; drafting it with the model is secondary) and ADR 0011 (a run makes one
  call per rule, plus one picture-kind check, instead of a card call and a
  summary call). Amends ADR 0017 (the guideline test's calls wait for model-call
  slots as long as an analysis call).

## Context

The owner rethought scoring on the `prakhar-new-scoring` branch
(`docs/research/answer-card-research.md` holds the earlier evidence; the newer
experiments are recorded with the owner's decisions). Experiments on the
Capital One guideline's own Do and Don't photos showed:

- A described level per rule with a reason written first catches more Don'ts
  than an anchored score, and the reason is what a reviewer reads.
- In one call that answers every rule, the model gives an overall impression
  and denies the very fault a rule names. Judged alone, the same rules catch
  more Don'ts with no Do lost (27 of 37 graded photos against 22 to 23 for one
  call). Sent in parallel, one call per rule took no longer than one call for
  all rules (about 4 s against 12 to 14 s per photo), at about 3 times the
  prompt tokens.
- Offering "not applicable" alone still left most inapplicable rules with a
  level. A separate check of what kind of picture it is, per photo, fixes that.

The owner decided: no overall photo score, no weights, no must-pass, no
confidence or percentage on screen, no mood words, no photo summary for now,
one rule format for the guideline and the card, and one rule per call as the
base with grouping as a setting.

Note (2026-12-01): the owner brought the photo summary back, unchanged, as
display only. One summary call per photo (prompt `card-answer-4`) is sent with
the rule calls; its reply is kept out of the rule answers and never changes a
level. Mood word pairs, scores and the rest above stay out
(`AI_INTEGRATION.md`, Summary call).

## Decision

- **Card (`card-meta-4`).** An ordered list of rules. A rule has a hidden id
  (made from its name at creation and kept on rename), a name (unique within the
  card), `applies_to`
  (a kind of photo, or null for every photo), and lines: `meets` and `misses`
  (one or more each) and `mixed` and `not_a_fault` (optional). It is the same
  shape as the suggested guideline Markdown, and the editor builds it from
  that Markdown by plain code, reporting any text it cannot place.
- **Answers.** Each rule gets one of `meets`, `mixed`, `misses`, or
  `cannot_assess` or `not_applicable`, and a justification written before the
  level. Nothing combines them into a score or verdict.
- **Calls.** Each rule gets its own call, carrying the fixed system text, the
  fixed instruction (the level definitions, justification first, when to use
  the two non-level answers) and the rule's lines as written. All of a photo's
  calls are sent at once; the shared model-call cap (ADR 0017) bounds how many
  reach the model together. `ANALYSIS_RULES_PER_CALL` groups rules into fewer
  calls (0 puts all of them in one); the default is 1. Inside the calls a rule
  goes by an id made from its current name, not its stored id, so a renamed
  rule is sent exactly as a brandcheck `Card` with the same rules sends it;
  each answer goes back under the stored id.
- **Picture-kind check.** When any rule names a kind of photo, one more call,
  in parallel with the rule calls, asks which of those kinds the photo is. A
  rule whose kind it rules out is shown as not applicable and its rule call's
  answer is dropped. The rule calls themselves carry no applicability
  question or line (`rule-levels-3`; a "Does not apply when" line tried in
  `rule-levels-2` was removed).
- **Settings.** 1024 px image, temperature 0. Log-probabilities are off by
  default; when turned on they are stored with the raw replies for analysis
  and never shown.
- **The scorer is plain Python** (`brandcheck.scorer`, ADR 0020), with no
  Django, database or Celery imports, so the app and the package share it.
- **Old data.** Stored runs and guideline versions are never rewritten. A run
  saved as `result-1` is returned as `older_result`, its stored answers read
  plainly, and the UI says it used an older format. Guideline versions with a
  `card-meta-2` or `card-meta-3` card stay readable and can be reactivated,
  but new analyses with them are refused (`ANSWER_CARD_OUTDATED`), and an
  already queued run on one fails with `answer_card_outdated`.

## Consequences

- A photo with 19 rules takes 20 model calls; prompt tokens grow with the
  number of rules. Grouping is the lever if the server gets busy.
- The admin guideline test makes the same calls. So that a busy cap does not
  fail it while batches run, each of its calls that finds every slot taken
  for `MODEL_CALL_TEST_WAIT_SECONDS` is tried again until
  `MODEL_CALL_WAIT_SECONDS` have passed since the test started; only then does
  it answer `503 MODEL_BUSY`. A test chat message still tries once.
- A run fails unless every call's reply is valid; transport failures are
  retried and only the failed calls are redone.
- The brand-colour (palette) rule is left out of the Capital One card until
  approved swatches exist.
- A verdict, when one is wanted, still needs a decision policy (ADR 0010).
