# Answer card research: findings and open questions

This note summarizes the October 2026 experiments and literature review behind
the answer card (`decisions/0009-guideline-answer-card.md`,
`decisions/0010-scored-criteria-without-overall-verdict.md`). The decisions are
recorded in the ADRs and the contracts. This note owns the evidence and the
open questions. `literature-review.md` covers the earlier survey that led to
the hybrid measured-and-model design.

## Method in brief

- Test set: 36 Capital One portal Do/Don't examples (18 Do, 18 Don't), each
  labeled for one criterion only, plus five controlled edits (darken, blur,
  oversaturate, harsh contrast, drawn illustration overlay). The examples are
  curated portal layouts, not upload-like photos, and one image moves agreement
  by about 3 points. Nothing here is a validated accuracy figure.
- Model: Qwen3-VL-32B (AWQ Instruct) behind the provided vLLM endpoint,
  temperature 0, images as a 1024 px JPEG, guided JSON output.
- An early prototype (since removed; the package and the app replaced it)
  implemented the resulting flow and was used for the later runs.

## Findings

### Form of the answer

- Free-text observations mapped to pass or fail by code matched the portal
  labels on only 12 to 14 of 36 examples, and a model that names its own fields
  produced dozens of different field names across 43 images.
- A free 0 to 100 number used only a handful of distinct values (mostly 100, 25,
  0, 75). This matches the literature: LLM judges cluster on round numbers and
  rarely use the low range.
- Five described levels matched the labels on 28 of 36 examples, the same as
  anchored numbers, with an explicit mapping to code and no loss. The
  literature favors a short ordered list of named levels with an explicit
  "cannot assess" option and the score read from the level token's
  probabilities.
- Model confidence is not trustworthy as stated: probabilities above 0.99 were
  common on wrong answers. Calibration can change what a score means but cannot
  add the ability to separate good from bad photos; the raw signal has to be
  good first.
- The model almost never chose "unsure" on its own.

### Accuracy and its limits

- No tested arrangement is reliable enough to approve photos. Agreement with
  portal labels ranged from 17 to 28 of 36 or 38 depending on the arrangement,
  and "always approve" scores 50 percent on this balanced set. Most rule-breaking
  examples were still approved (13 to 16 of 18 in the compiled-card runs).
- Weak rules: subtle ones such as natural color editing, color hierarchy and
  harmony, retouching, focal point and depth of field. A photo with no clear
  focal point was rated fully compliant in every arrangement and on every
  repeat.
- Deliberate damage was usually caught: darkening, harsh contrast and blur
  moved the right criterion; oversaturation moved it only a little; a drawn
  illustration overlay was missed by every arrangement, including a must-pass
  criterion written for it.
- Repeats at temperature 0 returned identical answers for a fixed card. The
  structured output was valid in every call.
- Splitting one card into one call per criterion or per small group was not
  better than one call (10 of 16 versus 11 of 16 on a lighting-to-depth subset),
  and costs several times the input tokens.
- Guideline text in every call doubled input tokens (about 7,000 to 15,000) and
  raised latency without a measured accuracy gain.
- Conclusion: use the card to describe and flag, with human judgment for
  everything not clearly failed. Do not claim approval accuracy yet.

### Compiling the guideline into a card

- A compiled card is structurally stable: across five compiles the grouping of
  rules into criteria matched 94 to 100 percent, tiers and the must-pass set
  were identical. Criterion ids and the wording of score descriptions were not
  stable, and even temperature 0 on the shared server did not repeat exactly.
  The card must therefore be frozen and never silently recompiled.
- The compiler broke its own coverage contract in every run: it listed some
  rules as excluded while also creating criteria for them, and turned
  context-only rules into criteria. A short deterministic validator caught every
  case and must be part of the product.
- Stability came mostly from the guideline already carrying rule ids, weights
  and score descriptions. With such a guideline (32 rules) the compiler kept all
  32 ids, weights and must-pass flags and copied all score descriptions
  verbatim. With plain prose the compiler works but infers weights from wording
  ("essential", "matters", "welcome"), merges or splits rules differently on each
  run, and makes criteria out of "this is acceptable" remarks. Both need human
  review.
- The guideline's own wording matters: removing explicit gates and templates for
  a more natural prose version kept all topics but made field boundaries a
  compiler choice.

### Measurements, metadata and boxes

- Plain-code pixel measurements (lightness, contrast, sharpness, saturation,
  palette and others) are accurate on controlled tests and monotonic under
  controlled edits. They are descriptions of pixels, not brand compliance.
- Sending them to the model did not improve agreement. A deliberately false
  brightness value changed the model's explanation of a dark photo without
  changing its decision and without any uncertainty flag. Numbers can therefore
  leak into explanations as claims.
- Several tempting shortcuts fail on the portal's own examples: edge density is
  not clutter, a centered saliency mass is not good framing, hue count is not
  harmony, whole-image sharpness is not depth of field, and average color
  offsets are not white balance error.
- Portal images carry no EXIF, color profile or text chunks. Missing metadata is
  normal and is never a negative signal. Measuring and sending the same pixels
  (orientation applied, color profile converted, transparency composited on
  white) avoids mismatches between what the model and the code see; small
  images make size-dependent values incomparable and should be flagged.
- A subject-grounding call is cheap (about 3 seconds) and its boxes looked
  right, but boxes and region statistics added at most one example of
  agreement (21 versus 20 of 36) and did not fix false approvals. They are not
  needed for the first version.

### Mood

- Free mood words repeat well between runs but barely differ between Do and
  Don't images ("calm" and "authentic" appear in both groups), so they cannot
  separate aligned from non-aligned photos. A pair of words per axis, rated
  present, absent or cannot tell, is stable but unvalidated.
- The only labels available are 20 photos labeled by an AI model, a single
  pass, flagged as provisional and not ground truth. No human mood labels exist.

### Safety of the descriptive text

- Instructions to avoid describing age, gender or other protected traits reduce
  but do not remove such wording in evidence strings (a lexical check found a
  small share of strings, roughly 0.4 to 2 percent in different runs). Treat
  evidence as untrusted text and consider a post-check.

### Cost and speed

- One call for about 30 criteria took about 45 to 50 seconds on the shared
  endpoint at a concurrency of two, with roughly 7,000 input and 1,600 output
  tokens. The summary call adds about 8 seconds but runs in parallel. Compiling
  a 38 KB guideline takes about 4 minutes. Timings include load from other users.

## Open questions

These are not decisions.

1. **Decision policy.** How scores, weights and must-pass flags become an overall
   decision, if at all. A weighted mean hides single failures (a photo failing
   one criterion stayed "aligned"); a floor rule on weighted criteria flagged
   more rule-breakers in an exploratory run but is not recommended. No
   thresholds were chosen.
2. **Calibration data and labeling.** Calibration needs human labels of
   upload-like photos: about 150 to fit a simple calibrator and check whether the
   signal has any resolution, 300 to 500 to certify a review band, 1,000 or more
   for per-criterion calibrators (derived estimates, not published rules). Open:
   who labels (brand editors), a second rater on at least 100 photos, whether
   raters see the model's answer, labels for the final decision and for each
   criterion, and the acceptable false-approval rate and review load. Splits
   must keep near-duplicates together, and any change to model, prompt, schema
   or guideline needs a recheck.
3. **Weights and must-pass fields.** Weights and must-pass choices in the sample
   guidelines are inferred from the portal's emphasis, not defined by it. Which
   criteria may be must-pass (only pixel-assessable ones?), how to treat rules
   that depend on provenance such as AI use, and whether a must-pass criterion
   whose perception is weak (the overlay) is allowed to act as a veto.
4. **Who writes weights.** Whether guideline authors must write ids, weights,
   must-pass flags and score descriptions, or whether the compiler may infer
   them from prose (inference works but is less stable).
5. **Verdict language and the review queue.** What the human-review queue holds
   while no verdict exists.
6. **Palette swatches.** The portal names a palette but gives no color values, so
   palette criteria cannot be evaluated or measured.
7. **Mood labeling.** Who labels mood, whether mood can ever block a photo, and
   how to measure its agreement with human judgment.
8. **Decision-token probabilities.** The prototype stores the log-probabilities
   of the score token and shows one uncalibrated confidence number. Whether the
   product stores them, and how this fits the statement in `AI_INTEGRATION.md`
   that the model reports no confidence number (the adapter extracts them, the
   model reports nothing), needs a decision.
9. **Measurements as a cross-check.** Whether measurements are shown to users,
   or used to flag disagreement with the model; neither is validated. Stored
   values are kept for later study.
10. **Subject boxes.** Whether a grounding step is worth adding for subject-versus
    background criteria (depth of field, focal point), tested first by passing
    boxes as text for those criteria; a separate detector model needs its own
    decision record.
11. **Improving weak criteria.** Untested ideas: per-criterion focused calls or a
    describe-then-answer pair of calls, contrastive anchors or reference images
    for weak rules, an instruction to pass only with visible evidence, the
    "thinking" model checkpoint, and a larger labeled set from real uploads.
12. **Context handling.** How live-event or other user context should shift the
    interpretation of lighting and perspective criteria without becoming a
    blanket waiver.
13. **Guideline size.** The model context (32,768 tokens) bounds the guideline
    that can be compiled in one call; the product limit and the behavior for
    longer guidelines are open.
14. **Safety of evidence text.** Whether to add a post-check for protected-trait
    wording in evidence and summaries.
