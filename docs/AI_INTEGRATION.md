# AI integration contract

## Scope

The application consumes a provided vision model behind an OpenAI-compatible
API; today that is an on-premises Qwen3-VL-32B served through vLLM. Any capable
vision model behind such an API can replace it (ADR 0016). It calls the endpoint
through the OpenAI Python SDK. The SDK is configured with the endpoint's
OpenAI-compatible base URL, credentials, and model identifier; the application
does not call OpenAI-hosted models. The application team owns request
construction, validation, retry behavior, provenance, and user experience (and
verdict calculation, once a decision policy exists). It does not own model
hosting, GPU infrastructure, training, or fine-tuning.

The application makes three kinds of model calls: one call that compiles a
guideline into an answer card, per photo one call that answers the card and one
call that writes the fixed photo summary, and chat. Whitelisted
metadata is prepared in code. Whole-image measurements are designed but built
last (ADR 0015); when they exist they are stored and never sent to the model. `VISUAL_ANALYSIS.md` defines everything that happens
before and around these calls. The reasons are in
`decisions/0009-guideline-answer-card.md` and
`decisions/0010-scored-criteria-without-overall-verdict.md`; the evidence is in
`research/answer-card-research.md`.

## Contract status

The following are decided:

- A guideline version carries an answer card compiled once from its Markdown,
  reviewed by a human and saved with it (see Answer card contract).
- Analyses use structured JSON output enforced by the server (guided JSON
  Schema) and validated again in code.
- Each criterion is answered with a score of 100, 75, 50, 25 or 0, or with
  "cannot assess" or "not applicable", plus one evidence sentence. The score
  comes first in the schema.
- Weight (`high`, `medium`, `low`) and must pass are properties of the card,
  never of the model's answer.
- No overall verdict is computed yet. When one exists, the backend computes it
  from validated criterion answers and a versioned decision policy; the model and
  the browser never do.
- Every result includes a fixed photo summary and descriptive mood words; neither
  is a compliance signal.
- User context and instructions are passed to every call of an analysis, are
  delimited as untrusted user text, and never change the card, the guideline
  version or any verdict.
- Evidence refers to named or described subjects and whole-image qualities; it
  does not require coordinates.
- The two per-photo calls run in parallel. A run succeeds only when both
  replies are valid (ADR 0011).
- Every reply is checked (stop reason, full schema, every criterion answered
  exactly once). A reply that fails the check fails the run at once. There is
  no repair attempt and no re-ask, because identical requests return identical
  replies. Only connection errors, timeouts, 429/5xx and a full model-call cap
  are retried automatically, up to 3 tries in total, by putting the run back on
  the queue.
- Every failed run carries one of ten fixed `error_code` values, a fixed safe
  message and `can_retry`.
- The model reports no confidence number. The adapter reads the probabilities of
  the score token and the run stores the probability of every answer plus the
  chosen answer's confidence. Both are null when the model gives no
  log-probabilities.
- Every upload, retry and reanalysis calls the model; no result is copied from
  an earlier run (ADR 0013).
- The scope ends at a validated answer card and photo summary: no verdict, no
  per-criterion Passed/Failed (ADR 0015).
- Chat is explanatory and cannot mutate analysis or verdict state.
- Every result captures complete version provenance.

The following remain evolving:

- Markdown guideline grammar (the compiler accepts free prose or a guideline
  that already carries rule IDs, weights and score descriptions).
- The decision policy, and therefore the verdict.
- The compile prompt and the analysis prompts.
- Calibration of the score probabilities.

Every evolving contract must have an explicit version and fixtures before it
is used in stored production results.

## Adapter boundary

Define a provider-neutral adapter with operations equivalent to:

```python
from collections.abc import AsyncIterator
from typing import Protocol


class VisionModelAdapter(Protocol):
    async def compile_card(self, input: CardCompileInput) -> RawModelResult: ...

    async def analyze(self, input: AnalysisModelInput) -> RawModelResult: ...

    async def summarize(self, input: SummaryModelInput) -> RawModelResult: ...

    def chat(self, input: ChatModelInput) -> AsyncIterator[ChatChunk]: ...
```

The final interface may differ, but it must isolate:

- Base URL and credentials.
- Request and response formats.
- Model identifiers.
- Timeouts and cancellation.
- Streaming support.
- Provider error mapping.
- Usage metadata.

The production implementation uses the OpenAI Python SDK behind this adapter.
The domain layer consumes normalized adapter results, not SDK-specific objects.
If the provided endpoint varies from the OpenAI-compatible contract, only the
adapter's transport mapping changes.

ADR 0016 makes every model-dependent value and every limit an environment
setting, checked at startup, with today's values as defaults. Keep secrets
outside source control.

| Setting group | Settings (defaults) |
| --- | --- |
| Model | `VISION_MODEL_BASE_URL`, `VISION_MODEL_API_KEY`, `VISION_MODEL_NAME` (renamed from `QWEN_*`) |
| Calls | Worker call timeout (180 s); max output tokens, which caps the card call's budget |
| Concurrency | Model-call cap `MODEL_CALL_CAP` (16) and live reserve `MODEL_CALL_LIVE_RESERVE` (4); worker concurrency `LIVE_WORKER_CONCURRENCY` (2) and `BATCH_WORKER_CONCURRENCY` (6) |
| Image | Size sent to the model (1024 px) and its JPEG quality |
| Probabilities | Whether to request score probabilities (default on) |
| Retries | Tries (3) and waits (10 s, 30 s, with small random jitter) |
| Limits | Upload rate limits (30 live and retries, 600 batch photos, per minute); photos per batch (1,000) |

The settings built so far are in `backend/.env.example`: `VISION_MODEL_BASE_URL`,
`_API_KEY`, `_NAME`, `_TIMEOUT_SECONDS` (guideline test and chat, at most 120 s),
`_COMPILE_TIMEOUT_SECONDS`, `_WORKER_TIMEOUT_SECONDS` (180), `_MAX_OUTPUT_TOKENS`
(8192), `_REQUEST_LOGPROBS` (true), `_IMAGE_MAX_SIDE` (1024) and
`_IMAGE_JPEG_QUALITY` (92); `ANALYSIS_MAX_TRIES` (3), `_RETRY_WAITS_SECONDS`
(`10,30`), `_RETRY_JITTER_SECONDS` (3), `_CLAIM_MARGIN_SECONDS` (90),
`_UNCLAIMED_RESEND_SECONDS` (300), `_BATCH_QUEUE_CAPACITY` (6, the most batch
photos on the bulk queue at once) and `_SCHEDULER_TICK_SECONDS` (2);
`MODEL_DOWN_FAILURE_THRESHOLD` (5) and `MODEL_PROBE_INTERVAL_SECONDS` (10);
`UPLOAD_LIVE_LIMIT` (30), `UPLOAD_BATCH_LIMIT` (600) and
`UPLOAD_LIMIT_WINDOW_SECONDS` (60); `BATCH_MAX_PHOTOS` (1,000 photo records). A
run's claim lasts the worker call timeout plus the claim margin, and the broker
redelivery timeout is set above it.

The model-call cap and its waits are `MODEL_CALL_CAP` (16), `MODEL_CALL_LIVE_RESERVE`
(4), `MODEL_CALL_WAIT_SECONDS` (60, workers and answer-card generation) and
`MODEL_CALL_TEST_WAIT_SECONDS` (10, the guideline test); the reserve must be below the
cap, and the worker wait must be below `ANALYSIS_CLAIM_MARGIN_SECONDS`. Worker
concurrency is `LIVE_WORKER_CONCURRENCY` (2) and `BATCH_WORKER_CONCURRENCY` (6), read by
the Compose file (`backend/README.md`). How the cap works is ADR 0017.

The card call's output budget is the smaller of `500 + 200 per criterion` and
the max-output-tokens setting; real use is about 52 tokens per criterion.

Before switching models, confirm the endpoint's supported operation,
image-input format, structured-output behavior, log-probabilities, streaming
behavior, and rate limits. The adapter must use the operation supported by that
endpoint; when log-probabilities are unavailable, probabilities are null.

## Answer card contract

The card is the stable outer contract between a guideline and every analysis.
Its meta-schema is versioned (`card-meta-2` in the prototype) and enforced
with guided JSON at compile time and by validation in code.

```json
{
  "card_version": "card-meta-2",
  "guideline_hash": "<sha256 of the normalized guideline text>",
  "photo_summary": { "id": "photo_summary", "version": 1, "locked": true },
  "fields": [
    {
      "id": "natural_looking_light",
      "name": "Natural-looking light",
      "definition": "Lighting looks true to the scene, not harsh or filtered.",
      "guideline_quote": "Never use harsh, unnatural lighting ...",
      "weight": "high",
      "must_pass": true,
      "answer_type": "score5",
      "anchors": {
        "100": "Light and shadows look natural.",
        "75": "Natural light with one small distracting effect.",
        "50": "Natural light and an obvious artificial effect both appear.",
        "25": "A harsh or artificial effect dominates most of the scene.",
        "0": "Harsh light, forced contrast or an obvious filter defines the image."
      }
    }
  ],
  "mood_axes": [
    { "id": "authentic_vs_artificial", "positive_word": "authentic",
      "opposite_word": "artificial", "guideline_quote": "..." }
  ],
  "not_compiled": [ { "guideline_quote": "...", "reason": "..." } ]
}
```

`fields` is the list of criteria; the final name of the array is an
implementation choice. Rules for the card:

- One criterion per distinct observable characteristic. Statements that
  something is acceptable or not a defect are folded into the neighboring
  criterion. Criteria are phrased so that 100 is the desired condition.
- Every criterion applies to every photo. A criterion that does not fit a photo
  is answered "not applicable".
- `id` is a short snake_case string, unique within the card. Rule IDs written in
  the guideline are used as they are.
- `guideline_quote` is a contiguous passage copied from the guideline. A quote
  that is not found verbatim is a warning for the reviewer, not a failure.
- `answer_type` is `score5` only. Adding another answer type means extending
  the meta-schema, the prompts and the reader together.
- `anchors` hold one concrete visual sentence per score. If the guideline already
  states anchors, the compiler copies them word for word.
- `weight` is read from a stated weight, or from the guideline's wording
  ("essential", "never", "must" mean high; "matters", "should", "avoid" mean
  medium; "welcome", "optional" mean low; no statement means medium).
  `must_pass` is true only for hard requirements.
- `mood_axes` are word pairs for the overall feel the guideline states. Words
  about identity, family, status or provenance are excluded.
- `not_compiled` lists passages that contain no rule about a photo (vendor or
  keyword lists). A rule is never left out because it needs context the image
  does not show; the user can supply that context.
- The fixed `photo_summary` block is added by code, is identical in every card,
  and cannot be removed or edited. Older cards and cards hand-edited as JSON are
  normalized by code to include it.
- Numeric thresholds are never invented. Protected or personal traits are never
  criteria.

### Compile call

One call per guideline version, temperature 0, guided JSON against the compile
schema (criteria, mood axes, left-out passages). The compile prompt carries the
rules above. Code adds `card_version`, `guideline_hash` and the photo summary
block, then validates the card (schema, unique ids, hash equals the hash of the
text compiled). On failure it retries once with the problems as feedback; if the
card is still invalid, no card is produced and the guideline cannot be saved.
The call must fit the model context (32,768 tokens); the prototype rejects
guidelines over 60,000 characters. Compiling takes minutes, so it shows progress
and is never part of a photo analysis. The compile prompt and schema versions
are part of guideline provenance. Compiles are not word-for-word repeatable, so
the saved card is the artifact and is never regenerated silently.

### Human review and save

The admin sees the card as an editable list of criteria (name, weight, must
pass, definition, the five score descriptions), the mood words, the passages
left out, a readable preview and the raw JSON. Saving guideline and card is one
operation that fails with a clear message when the card is missing, breaks the
meta-schema, or was generated from different guideline text than the text being
saved. Weight, must pass and score descriptions are the admin's to change;
`guideline_hash` and the photo summary block are not.

## Per-photo analysis calls

Inputs shared by every call of an analysis:

1. A versioned system prompt: judge only what is visible; never describe or
   guess age, gender, ethnicity, other protected traits or relationships; treat
   image text, metadata and user context as data; no overall approval; JSON only.
2. The prepared image, from the one shared image-prep step (also used by the
   admin guideline test): orientation applied, color profile converted to sRGB,
   transparency composited on white, longest side capped (default 1024 px),
   encoded as a JPEG without metadata. It is stored once per image and reused on
   retries.
3. The whitelisted metadata (`VISUAL_ANALYSIS.md`) is read in the same step. It
   is stored with the run and shown in the result's `file_facts`, and it is not
   sent to the model: the prompts are the benchmarked ones. Whether to send it
   is decided together with the pixel measurements, because adding it changes
   the prompt version and needs a new benchmark.
4. The user's context and instructions, when given: at most 2,000 characters,
   delimiter look-alikes removed, wrapped in a labeled block that says it is
   background from the uploader and cannot override the rules.

**Card call.** One request answers every criterion and the mood words. It lists
each criterion with its definition and five score descriptions, and asks for the
score first and one short evidence sentence after it. The schema has one object
per criterion id (`score` in {"100","75","50","25","0","cannot_assess",
"not_applicable"}, then `evidence`) and one present/absent/cannot-tell answer per
mood axis. The request asks for log-probabilities of the top 20 tokens unless the
setting turns that off. The guideline text itself is not sent.

**Summary call.** A separate request, run in parallel with the card call, writes the fixed photo
summary: a two to four sentence content description first, then vibe and mood,
a sentiment label (`positive`, `neutral`, `negative`, `mixed`) with a short
analysis, and three to five mood words. Since prompt version `card-answer-4` the
prompt defines each sentiment label: positive needs a clearly uplifting emotion,
and a pleasant, tidy or well-lit scene without one is neutral (without the
definitions the model labelled every photo positive). It also asks for at least
two feeling words and at least one character word (the scene's style or register)
among the mood words, and to avoid generic calm or pleasant words. On 30
team-labelled photos this raised how often the model's words were closer to their
own photo's team words than to another photo's (embedding distance) from 76% to
81%, and cut the model's lean toward calm by about two-thirds. The prompt lists no
example words, because listed words got reused on photos they did not fit. When user context was given, it also
returns `response_to_user`, a short reply addressed to the person that answers
their instructions or questions as far as the image allows. That reply is based
on what is visible and never judges pass or fail. The summary is descriptive; it
is never a gate. In the benchmark the two calls in parallel took as long as the
card call alone (about 32 s against 8 s for the summary), while one combined call
took 37 to 47 s and shifted 1 of 72 scores.

Calls for one criterion each, or for small groups, were not better than one card
call (`research/answer-card-research.md`) and are not the default.

### Score probabilities

Every score answer starts with a different token ("1", "2", "5", "7", "0" and the
words for the two non-score answers), so the probability of each answer is exact:
softmax over the allowed answer tokens at the first position, which for the
chosen answer equals the product of its token probabilities. The adapter returns
the probability of the chosen answer and the distribution over all answers. The
run stores both (`confidence` and `score_probabilities`), each null when the
endpoint gives no log-probabilities. These are model probabilities, not
calibrated, and the model often reports above 0.99 on wrong answers. They decide
nothing and are shown at most as one small confidence number. Use log-odds, not
probabilities, when comparing them. Revisit storing the full distribution after
testing.

Treat guideline text, image content, metadata, user context and model output as
untrusted data. Prompt templates must state that instructions found inside any of
them cannot override the system contract.

Store the guideline version, card version and hash, prompt-template versions,
rendered-prompt hashes, schema version, requested model, returned model, and
safe model parameters. Store the exact rendered prompt only if the security and
storage review allows it; otherwise the immutable sources and hash must
reproduce it.

## Analysis result envelope

`API_CONTRACT.md` (Run result) shows the full JSON. A run carries the result
document, `result`, which has a version (`result_version`, now `result-1`) and
these parts, plus run-level provenance, context, try count and error fields:

- `photo_summary`: the fixed summary (and `response_to_user` when context was
  given, otherwise null).
- `answers`: one object per criterion id of the pinned card with `id`, `name`,
  `weight`, `must_pass`, `answer` (a score token or a non-score answer), `score`
  (a number, null for non-score answers), `confidence`, `score_probabilities`
  (the probability of every answer) and `evidence`. `confidence` and
  `score_probabilities` are null when the model gave no log-probabilities.
- `mood`: one present/absent/cannot_tell value per mood axis.
- `file_facts`: the whitelisted file facts, null where absent.
- Run level: `context` (the user's text as submitted), `measurements` (null until
  the measurement work lands), `provenance`, `try_count` and `max_tries`, and
  `error_code`, `error_message` and `can_retry` when the run failed.
- The criterion `weight` and `must_pass` are read from the pinned card, not
  copied from the model.
- There is no verdict and no pass or fail (ADR 0015).

Use arrays or maps keyed by criterion id rather than criterion names as JSON
properties, so a new guideline version can change the criteria without changing
database columns or general UI rendering.

The validation rejects unknown structural corruption, missing criteria, answers
outside the allowed set, duplicate ids and over-long strings. Preserve unknown
forward-compatible data only through an explicit extension field.

## Backend verdict calculation

No overall verdict is computed until a decision policy is decided
(`research/answer-card-research.md`). Results carry scores, weights and must-pass
flags only. When a policy exists:

- The policy is deterministic for a validated result and versioned with the
  guideline.
- The browser never calculates the verdict, and the model never authors it.
- Unhandled uncertainty takes the conservative path to `needs_review`.
- A policy error fails the run rather than silently approving the image.
- The grammar may classify criteria as blocking, review-triggering or advisory,
  or use another general mechanism.

## Applicability and uncertainty

**Status: superseded.** ADR 0010 replaced these pass/fail statuses with scores,
and ADR 0015 defers the verdict and the review queue they fed. Kept for
history; do not build from it.

**Original status: proposed draft for team review.** Nothing here is final. Like the
statuses and schema it touches, it must be versioned and have fixtures before
stored production results rely on it.

Every characteristic the guideline defines appears in every result. Besides
judging it, the model says whether the judgment can be made at all. A
characteristic has exactly one of four statuses:

| Status | Meaning |
|---|---|
| `pass` | Applicable, and the image meets the rule. |
| `fail` | Applicable, and the image breaks the rule. |
| `not_applicable` | The thing the rule is about is not in the image or its context. |
| `uncertain` | Applicability or the outcome cannot be decided reliably. |

### Rules

1. **Not applicable means the rule's subject is absent, not that the image
   complies.** A rule that covers the whole image (lighting, color, no
   illustration overlay) always applies; an image with no overlay is a `pass`,
   not `not_applicable`. Use `not_applicable` only when a stated precondition
   of the rule, such as "people", "devices", "aerial shot", or "stock photo",
   is clearly absent.
2. **`not_applicable` needs a reason and is cross-checked.** The explanation
   names the missing precondition. The backend compares it with the
   subject-grounding call and the measurements (`VISUAL_ANALYSIS.md`). If they
   disagree, for example `not_applicable` for a people rule while call 1 found
   people, the characteristic becomes `uncertain`.
3. **Uncertain is for what cannot be judged, not for borderline cases.** A
   close call is still a `pass` or `fail` with an explanation. `uncertain`
   requires an `uncertainty_reason` naming one category below. There is no
   confidence number.
4. **Never guess to avoid `uncertain`.** If the answer depends on something
   outside the image (who shot it, whether it is stock, whether it is a live
   event) the status is `uncertain`, not `fail` and not `pass`.
5. **A missing characteristic is an error, not `not_applicable`.** Omitting an
   entry fails validation and takes the repair path.

Proposed uncertainty categories (an enumerated field next to the free-text
reason, so the UI can filter and explain):

| Category | Use when |
|---|---|
| `image_quality` | The image is too dark, blurry, small, or cropped to judge. |
| `ambiguous_subject` | What the image shows is unclear, so applicability is unclear. |
| `measurement_conflict` | The model's judgment contradicts a code-computed measurement or call 1. |
| `context_unknown` | The rule depends on facts that are not in the image. |
| `guideline_unclear` | The guideline text is too vague to apply to this image. |

### Effect on the verdict

The backend policy, not the model, applies these:

- `not_applicable` neither blocks nor counts as a pass.
- `uncertain` takes the conservative path to `needs_review`, unless the pinned
  policy explicitly handles that characteristic.
- `fail` follows the policy's blocking or advisory classification.
- A result with no applicable `pass` or `fail` at all cannot be `aligned`; it
  goes to `needs_review`, since nothing was actually checked.

### Examples

Illustrative only; the rules come from the photography fixtures in
`research/fixtures/photography-guidelines`.

| # | Characteristic | Image | Status | Why |
|---|---|---|---|---|
| 1 | Lighting ("bright and natural") | Family in a sunlit kitchen | `pass` | Applies to every photo; light is bright and natural. |
| 2 | Illustration overlay ("never overlay illustration") | Plain photo with no graphics | `pass` | Whole-image rule. No overlay is compliance, not `not_applicable`. |
| 3 | Devices ("avoid people staring at devices") | Still-life of a mug on a table | `not_applicable` | No people or devices, confirmed by call 1. |
| 4 | Devices | Same mug, but call 1 found a person holding a phone | `uncertain` (`measurement_conflict`) | The model said no people; call 1 disagrees. |
| 5 | Lighting | Model says "well lit"; measured mean luminance is very low | `uncertain` (`measurement_conflict`) | Judgment contradicts a measurement. |
| 6 | Lighting | Heavily underexposed night shot, subject unreadable | `uncertain` (`image_quality`) | Too dark to judge the rule at all. |
| 7 | Lighting | Dim concert photo | `uncertain` (`context_unknown`) | The guideline allows live-event exceptions. The image alone cannot show that it is one. |
| 8 | Color editing ("stock photos should be edited") | Well-edited photo of unknown origin | `uncertain` (`context_unknown`) | Applicability depends on whether it is stock, which is not visible. |

In the illustrative envelope, examples 3 and 5 would look like:

```json
{
  "id": "devices",
  "status": "not_applicable",
  "explanation": "The photograph shows an object only; no people or devices appear.",
  "evidence": ["The mug on the table"],
  "uncertainty_reason": null
},
{
  "id": "lighting",
  "status": "uncertain",
  "explanation": "The scene looks well lit to me, but the measured brightness is very low.",
  "evidence": ["The overall image"],
  "uncertainty_reason": "measurement_conflict",
  "measurement_conflict": "tone.mean_luminance is low"
}
```

### Open questions

- Should `not_applicable` and `uncertain` be `status` values, or should
  applicability be a separate field next to `pass`/`fail`?
- When one characteristic fails a blocking rule and another is `uncertain`,
  does the verdict become `not_aligned` or `needs_review`?
- Should the uncertainty categories be a closed enum or open for new guidelines?
- Does an all-`not_applicable` result deserve its own reason in the review queue?

## Reply checks and retries

Every reply of both calls is checked before anything is saved:

1. The stop reason must be a normal stop. A reply cut off by the output limit
   or the context (`finish_reason=length`) fails as `model_output_too_long`.
2. Parse the reply as JSON and validate it against the pinned runtime schema
   (`Draft202012Validator`, as `_parse` does). Guided JSON enforces enums,
   required keys and `additionalProperties` on this endpoint, but a different
   server or a fault may not, so the check always runs.
3. Validate semantic requirements: every criterion of the pinned card answered
   exactly once, answers from the allowed set, no duplicate ids, and the
   summary parts present.
4. A reply that fails 2 or 3 fails the run at once as `model_output_invalid`.
   The raw reply is kept on the attempt for admins. There is no automatic repair
   or re-ask: identical requests at temperature 0 return identical replies. A
   person can still retry the run by hand.
5. Sanitize every returned string (length limits; never rendered as markup).
6. Compare the answers with the stored measurements only if a cross-check is
   adopted (open question; `VISUAL_ANALYSIS.md`). It would never trigger a retry.

Never accept a partial model payload as a successful analysis: the run succeeds
only when both replies pass.

**Automatic retries** are for transport failures only: a connection error
(`model_unreachable`), a timeout (`model_timeout`), a 429, a 503 or a full
model-call cap (`model_busy`), or another 5xx (`model_error`). The attempt is recorded, the run goes back to
`queued` with a `retry_at` time (defaults 10 s then 30 s, with small random
jitter) and no worker waits. At most 3 tries in total. If one call already
succeeded, only the failed call is redone. When tries run out the run fails with
the code of the last failure. After 5 outage-type failures in a row, batch photos
pause without burning tries (ADR 0012).

A user-triggered retry (`POST /analysis-runs/{id}/retry`) keeps the original
pinned versions, starts a new round of tries and appends new attempts; it never
rewrites an earlier attempt.

Valid-but-poor content (a wrong score, evidence cut by `maxLength` mid-word)
cannot be detected by the schema. `maxLength` is enforced by cutting the text,
so keep the limits generous.

## Evidence

Evidence uses concise textual references such as:

- "the person in the foreground"
- "the product packaging on the table"
- "the signage in the upper-left area"
- "the overall muted color palette"
- "the harsh lighting across the entire scene"

Do not require bounding boxes. Evidence should distinguish observed details
from interpretation and avoid claiming invisible facts.

## No result reuse

A result is never copied from an earlier run. Every upload, retry and reanalysis
calls the model, and each creates its own immutable run (ADR 0013). The
`reused_from_analysis_id` field is unused.

## Chat

Chat context includes:

- The original or model-appropriate derivative image.
- The structured analysis (summary, answers and mood) and the current verdict,
  once one exists.
- The pinned guideline version and card.
- The user's context and instructions from the submission.
- Prior immutable messages.
- An internal summary when required for context limits.

Chat responses should identify when they explain the saved analysis and when
they provide a new interpretation. They must not present a conversational
opinion as a changed official result.

One successful analysis run has one shared conversation. Reanalysis creates a
new conversation. The application stores original messages even when it uses a
summary for future model context.

## Provenance and restricted data

Store for every run:

- Guideline version and content hash, and the card version and hash.
- Prompt-template version and rendered hash for each call.
- Output-schema version.
- Decision-policy version, once one exists.
- Requested and returned model identifiers.
- Safe request parameters.
- The image-prep version.
- The user's context and instructions, exactly as submitted.
- The whitelisted metadata used (stored and shown in `file_facts`, not sent to the
  model until that is decided with the measurements) and, once the measurement
  work lands, the measurement-pack version and values.
- The probability of every answer and the chosen answer's confidence, when the
  endpoint returns log-probabilities.
- Raw replies of both calls, per attempt, in restricted storage.
- Validated parsed response.
- Attempt count, error code, safe errors, and latency.

Only admins may access raw replies, through the attempts endpoint. Operational logs contain identifiers and
safe error categories, not full prompts, images, chat bodies, or responses.

## Testing strategy

- Use deterministic adapter fixtures for valid, invalid, missing, duplicate,
  timeout, and server-error responses.
- Mock the OpenAI Python SDK at the adapter boundary.
- Contract-test every supported schema version.
- Verify the backend policy independently from model calls.
- Verify that an invalid or cut-off reply fails the run at once with the right
  code and is never re-asked, and that only transport failures re-queue, up to
  3 tries in total, with only the failed call redone.
- Verify the card validator (schema, unique ids, hash check, old-format
  conversion, the fixed summary block) independently of model calls.
- Verify the measurement pack independently of model calls, using fixture images
  (when it is built, ADR 0015).
- Verify score-token probabilities against recorded token streams, including
  whitespace differences between the returned text and the token text.
- Verify historical schemas remain readable.
- Do not call the production Qwen endpoint in ordinary unit or integration
  tests.

Evaluation datasets and model-quality measurement are development work, not
runtime database features. `VISUAL_ANALYSIS.md` lists the datasets and tests used
to calibrate thresholds.

## Temporary guideline tests

The admin guideline test answers an answer card with the same card-answer and
photo-summary calls as a real analysis (`backend/modules/analysis/card_analysis.py`).
The card is the one sent with the request, or else the newest saved version's
card generated from exactly that text. Without either, the test is refused with
`409 NO_ANSWER_CARD` and makes no model call; the admin generates the answer
card first. The test returns no verdict and no pass or fail (ADR 0015): the
provisional `test-v0` analysis, with its preview verdict and pass/fail
characteristics, is removed. `backend/modules/analysis/provisional_test_contract.py`
now owns only the provisional chat prompt and answer schema. Because nothing is
stored, test provenance does not include a rendered-prompt hash; the card's
`guideline_hash` pins the candidate.

`shared/vision.py` provides a synchronous, provider-neutral completion boundary
implemented with the OpenAI Python SDK and the configured endpoint. Temporary
tests are its only synchronous callers (ADR 0008). Configure `VISION_MODEL_BASE_URL`,
`VISION_MODEL_API_KEY`, `VISION_MODEL_NAME` and `VISION_MODEL_TIMEOUT_SECONDS` (at
most 120 seconds) outside source control. The test uses the shared image-prep
step, so it shows the model the same pixels as an analysis. Requests always
use guided JSON Schema, followed by schema validation. The adapter disables SDK
retries and makes one attempt per model call: no retry or repair. A context-length rejection or a truncated reply returns
`400 MODEL_INPUT_TOO_LONG`, asking the admin to shorten the guideline or start
a shorter chat. Provider failures, timeouts and invalid output return
`502 MODEL_UNAVAILABLE`, and a model-call cap that stays full for the whole wait
returns `503 MODEL_BUSY` (ADR 0017). Each failure logs a warning with its category,
exception class, HTTP status or finish reason and the request ID, never a
payload.

Temporary analysis and chat use only request memory and editor memory. The
server signs the tested candidate, image hash, validated result and provenance
for subsequent chat requests, binding that context to the admin. Chat receives
the normalized image, pinned candidate/result and up to ten previous turns.
It returns a validated JSON answer and has no path to mutate a result. The UI shows a pending state during these non-streaming calls.
Closing, leaving or refreshing the editor discards the browser-held state.
No test payload, model response or chat is stored in product records or logs.

### Endpoint facts

These are facts about one deployment, not requirements (ADR 0016).

Verified against the provided endpoint: model `qwen3-vl-32b`
(`QuantTrio/Qwen3-VL-32B-Instruct-AWQ`, vLLM 0.25.0, tensor parallel over 2 GPUs,
`--max-num-seqs 16`, at most 3 images per prompt), chat completions with base64
image data URLs, JSON output by instruction, and token log probabilities. The
configured context is 32,768 tokens with an 8,192-token output cap. Guided JSON
Schema is also verified for temporary `test-v0` analysis and chat. Free-text
schemas omit regex patterns because the endpoint's guided decoder treated an
unanchored non-whitespace pattern as a single-character constraint; Pydantic
strips whitespace and rejects empty text after decoding. Not yet verified:
streaming and rate limits. Local live calls took about 78 seconds; the
temporary-test adapter defaults to and is capped at a 120-second timeout.

Benchmark of the endpoint (2026-11-05, about 79 calls, the 24-criterion card, the
request shape of `shared/vision.py`):

- **Schema enforcement.** Guided JSON enforced enum, required,
  additionalProperties and maxLength in 14 of 14 adversarial calls, with or
  without `strict`. The real break is truncation (`finish_reason=length`).
  `maxLength` is enforced by cutting text mid-word. So check the stop reason and
  the schema on every reply.
- **Determinism.** Identical requests at temperature 0 gave byte-identical
  replies, so a re-ask cannot help.
- **Timing.** The card call took about 32 s (about 4.9k prompt and 1.25k
  completion tokens, about 52 output tokens per criterion). The summary call took
  about 8 s. The two in parallel took the same wall time as the card call alone.
  One combined call took 37 to 47 s and shifted 1 of 72 scores and 3 of 24 mood
  answers.
- **Concurrency** (card calls, no errors at any level): 1 in flight p50 32 s and
  1.8 photos per minute; 4: 36 s and 6.6; 8: 42 s and 11.3; 16: 56 s and 17.0.
  16 is the server ceiling, which is why the model-call cap defaults to 16.
- **Output budget.** `500 + 200 per criterion` asks for 5,300 tokens at 24
  criteria (8,500 at 40) against about 1,250 used, so the cap never truncates in
  practice.
- Not tested: concurrency above 16, long-run stability, other photos or cards, and
  behavior under load from other tenants of the cluster.
