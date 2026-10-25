# Capital One brand check: evaluation of guideline v2

**Date:** 2026-10-22. **Model:** the team's Qwen endpoint (`qwen3-vl-32b`), temperature 0.
**Code:** `scripts/brand_eval/`. **Raw outputs:** `data/brand_eval/` (not committed).
**Figures:** `figures/capital-one-eval/`.

## Summary

- On the 45 unseen on-brand Capital One photos, the full pipeline **wrongly rejects 42%** (19 of 45) and sends another 29% to review. It is too strict on photos it was not tuned on. There are two causes, and both can be fixed in the guideline file:
  - The `brand_fit` wording rejects still lifes and environments. Capital One's guide lists both as photo types.
  - The default measurement limits, fitted on 32 photos, are too tight for Capital One's own gallery.
- On photos with one rule broken on purpose, counting only edits of photos that passed unedited, the full pipeline catches:
  - **100%** of underexposed, teal-cast, blurred and doodled copies
  - **92%** of oversaturated and harsh-contrast copies
  - **31%** of fisheye-distorted copies
- **The two stages do different jobs.** Qwen catches blur, doodles and color casts, and names the right rule. The code stage catches oversaturation and harsh contrast, which Qwen mostly misses (14% and 54% alone).
- The guideline-only design works mechanically. A brand is described entirely by its Markdown file, and the code stage reads its limits from that file with no LLM.

## What was tested

| Group | Photos | Correct answer | Notes |
| --- | --- | --- | --- |
| Capital One 32 | 15 Do, 17 Don't from the photography page | Capital One's caption | **Fit accuracy:** the default limits were chosen on these photos |
| Unseen on-brand photos | 45 from the photo-type grids (lifestyle, portraiture, still life, environments, products), personal-identity examples and the Brand Image Gallery | should pass | Never used to fit anything. "Should pass" is our reading of how Capital One presents them; they carry no Do/Don't caption |
| Edited Capital One Do photos | 105 (15 × 7 edits) | should fail, on the edited rule | Bases were used for fitting |
| Edited unseen photos | 315 (45 × 7 edits) | should fail, on the edited rule | The fair test of the edits |

**The 7 edits** (`make_violations.py`; strengths fixed before any results):

| Edit | Expected failing element |
| --- | --- |
| underexposed | exposure |
| teal cast | lighting |
| harsh contrast | lighting |
| oversaturated | color |
| heavy blur | sharpness |
| doodle overlay | no_illustration_overlay |
| fisheye | perspective |

**Image preparation.** The fixture images had their check and X badges painted out, which left marks. So the test copies come from the brand-portal PDF, with the badge cropped off (about 12% of the width, from the left). ph-10 is excluded, because Capital One's teaching grid is drawn over it.

## How the pipeline decides

1. **Code stage, no LLM** (`measure.py`, `policy.py`). It measures brightness, shadow and highlight share, contrast, sharpness, noise, clutter and colorfulness. Default limits:
   - brightness fails below 0.392
   - shadow share fails above 0.151
   - colorfulness fails above 56

   A brand overrides these with `- Limit:` lines in its Markdown, or switches one off with `- Limit: <measurement> off`.
2. **One Qwen call** with the brand's Markdown (brand story, photo types, 14 elements), the measurements as labeled context, and a JSON schema. Qwen returns pass, fail or unclear, plus a sentence of evidence, for every element.
3. **Cross-checks.** Where Qwen and a limit disagree, that element becomes unclear.
4. **Fixed verdict rules:**
   - **Not aligned:** a "must" element fails, or a universal check fails (shortest side under 400 px, or AI metadata).
   - **Needs review:** a "should" element fails, a "must" element is unclear, the AI flag fires, or a cross-check finds a conflict.
   - **Aligned:** none of the above.

Methods compared:
- **code only:** step 1 alone
- **Qwen + rules:** step 2 with step 4, no cross-checks
- **full pipeline:** all four steps

## Results

### Capital One 32 (fit accuracy)

![Confusion matrices](figures/capital-one-eval/1_confusion.png)

| Method | Do: aligned / review / not aligned | Don't: aligned / review / not aligned |
| --- | --- | --- |
| Code only | 11 / 1 / 3 | 5 / 7 / 5 |
| Qwen + rules | 14 / 0 / 1 | 7 / 0 / 10 |
| **Full pipeline** | **10 / 4 / 1** | **2 / 5 / 10** |

- The full pipeline approves 2 Don'ts (ph-11, the unbalanced frame, and OfficeDont, the subtle extra hand) and rejects 1 Do (ph-16, the misty coast).
- Qwen never answers "unclear," so all review traffic comes from the cross-checks and the "should" rules.
- Making color, composition and environment "must," or letting AI suspicion reject, changed no verdict.
- Dropping perspective changed no verdict either, but it lowered the share of Don'ts failed for the right reason from 7 to 4 of 17.

![Per-photo verdicts](figures/capital-one-eval/7_verdict_grid.png)
![Element statuses](figures/capital-one-eval/4_elements.png)

### Unseen on-brand photos (should all pass)

![Unseen photos](figures/capital-one-eval/6_unseen.png)

| Method | Aligned | Needs review | Not aligned |
| --- | --- | --- | --- |
| Code only | 23 (51%) | 7 (16%) | 15 (33%) |
| Qwen + rules | 28 (62%) | 0 | 17 (38%) |
| Full pipeline | 13 (29%) | 13 (29%) | 19 (42%) |

**Why on-brand photos fail:**
- **`brand_fit` failed on 12 of 45.** The brand story says places and details "are not the story on their own." The full pipeline rejects 5 of 6 still lifes and all 5 environments, which Capital One lists as photo types. This is a wording problem in our guideline.
- **Default limits:** exposure tripped on 14 photos and colorfulness on 8. Capital One's gallery includes darker, richer photos than the 32 examples the limits were fitted on.
- **Small images:** 2 web-sized tiles fall under the placeholder 400 px minimum.

### Edited copies (one known flaw each)

![Edits](figures/capital-one-eval/5_edits.png)

Share caught among edits whose unedited photo was aligned by the same method (unseen bases). Otherwise a method that already rejects the base would "catch" its copies for free.

| Edit | Code only | Qwen + rules | Full pipeline |
| --- | --- | --- | --- |
| underexposed | 96% | 100% | 100% |
| teal cast | 70% | 89% | 100% |
| heavy blur | 0% | 100% | 100% |
| doodle overlay | 4% | 100% | 100% |
| harsh contrast | 87% | 54% | 92% |
| oversaturated | 83% | 14% | 92% |
| fisheye | 9% | 25% | 31% |

The full pipeline had 13 clean unseen bases, Qwen + rules 28, and code only 23.

**Failed for the right reason** (the edited element failed), across all edited unseen photos:

| Method | Share |
| --- | --- |
| full pipeline | 68% |
| Qwen + rules | 68% |
| code only | 26% |

Fisheye is rarely attributed to perspective (20%). Oversaturation is caught mostly as a color conflict ("unclear") rather than a color failure.

### Phase 1: relevance of generic visual-appeal scores

![Relevance](figures/capital-one-eval/2_relevance.png)
![Measurements and limits](figures/capital-one-eval/3_measurements.png)

On the Capital One 32:
- No generic appeal score or code measurement separated Do from Don't with an AUC of 0.70 or more. Qwen gave 4 out of 5 to most photos.
- The limits that exist came from the two lighting pairs, plus colorfulness, which a reviewer chose to include.

## Limitations

- The Capital One 32 results are fit accuracy. Most rules have one or two example pairs.
- The unseen photos are presumed on-brand, not individually labeled.
- The edits are synthetic and cleaner than real flaws. Real Don'ts, such as clutter, posed moments and composition, cannot be made by an edit.
- One model at temperature 0. Earlier repeats were identical, so run-to-run variance is not measured.
- The badge crop changes framing slightly.

## Next steps

1. **Guideline v3:**
   - Rewrite `brand_fit` so all six photo types pass when they fit the story.
   - Turn the default limits' "fail" into "needs review," so a tight limit costs review time rather than wrongly rejecting a photo.
   - Rerun all groups (about 500 calls).
2. **Per-element probabilities** (asking yes/no per element and reading the answer probability) instead of pass/fail, so strictness can be tuned.
3. **Future experiments:**
   - A labeling page for Unsplash photos (Capital One use case).
   - A made-up second brand's Markdown file, to test whether the same photos get different verdicts.
   - Consensus labels from open models on Kaggle or Colab.
   - Fine-tuning, which needs a decision record.

## Rerun

From the repo root, with `.env` set and the brand-portal PDF saved locally:

```
uv run scripts/brand_eval/prepare_images.py --pdf <path to capone_photobrandstandards.pdf>
uv run scripts/brand_eval/extract_tiles.py --pdf <same path>
uv run scripts/brand_eval/make_violations.py
uv run scripts/brand_eval/run_eval.py --repeats 1
uv run scripts/brand_eval/report.py
uv run scripts/brand_eval/plots.py
```

Phase 1 (relevance) and limit fitting: `relevance.py --repeats 3`, then `fit_limits.py --include colorfulness --write`.
