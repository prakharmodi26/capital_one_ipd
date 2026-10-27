# AI integration contract

## Scope

The application consumes a provided on-premises Qwen3-VL API served through
vLLM. It calls the endpoint through the OpenAI Python SDK. The SDK is configured
with the provided endpoint's OpenAI-compatible base URL, credentials, and model
identifier; the application does not call OpenAI-hosted models. The application
team owns request construction, validation, verdict calculation, retry
behavior, provenance, and user experience. It does not own model hosting, GPU
infrastructure, training, or fine-tuning.

The application makes three kinds of model calls: one call that compiles a
guideline into an answer card, per photo one call that answers the card and one
call that writes the fixed photo summary, and chat. Whole-image measurements
and whitelisted metadata are prepared in code; the measurements are stored but
not sent to the model. `VISUAL_ANALYSIS.md` defines everything that happens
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
- Invalid output receives up to two repair attempts.
- The model reports no confidence number. The adapter reads the probabilities of
  the score token; whether the product stores them is an open question
  (`research/answer-card-research.md`).
- Chat is explanatory and cannot mutate analysis or verdict state.
- Every result captures complete version provenance.

The following remain evolving:

- Markdown guideline grammar (the compiler accepts free prose or a guideline
  that already carries rule IDs, weights and score descriptions).
- The decision policy, and therefore the verdict.
- The compile prompt, analysis prompts and repair prompts.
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

Configuration must provide these values outside source control:

- Qwen API base URL.
- Qwen API credential.
- Qwen model identifier.
- Request timeout and retry limits.

Before implementation, confirm the provided endpoint's supported operation,
image-input format, structured-output behavior, streaming behavior, and rate
limits. The adapter must use the operation supported by that endpoint.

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
2. The prepared image: orientation applied, color profile converted to sRGB,
   transparency composited on white, longest side at most 1024 px, encoded as a
   JPEG without metadata.
3. The whitelisted metadata block (`VISUAL_ANALYSIS.md`), labeled as technical
   facts whose absence says nothing about quality.
4. The user's context and instructions, when given: at most 2,000 characters,
   delimiter look-alikes removed, wrapped in a labeled block that says it is
   background from the uploader and cannot override the rules.

**Card call.** One request answers every criterion and the mood words. It lists
each criterion with its definition and five score descriptions, and asks for the
score first and one short evidence sentence after it. The schema has one object
per criterion id (`score` in {"100","75","50","25","0","cannot_assess",
"not_applicable"}, then `evidence`) and one present/absent/cannot-tell answer per
mood axis. The request asks for log-probabilities of the top 20 tokens. The
guideline text itself is not sent.

**Summary call.** A separate request, run in parallel, writes the fixed photo
summary: a two to four sentence content description first, then vibe and mood,
a sentiment label (`positive`, `neutral`, `negative`, `mixed`) with a short
analysis, and three to five mood words. When user context was given, it also
returns `response_to_user`, a short reply addressed to the person that answers
their instructions or questions as far as the image allows. The summary is
descriptive; it is never a gate.

Calls for one criterion each, or for small groups, were not better than one card
call (`research/answer-card-research.md`) and are not the default.

### Score probabilities

Every score answer starts with a different token ("1", "2", "5", "7", "0" and the
words for the two non-score answers), so the probability of each answer is exact:
softmax over the allowed answer tokens at the first position, which for the
chosen answer equals the product of its token probabilities. The adapter returns
the probability of the chosen answer and the distribution over all answers.
These are model probabilities, not calibrated, and the model often reports above
0.99 on wrong answers. They decide nothing and are shown at most as one small
confidence number. Use log-odds, not probabilities, when comparing them. The
decision to store them is open.

Treat guideline text, image content, metadata, user context and model output as
untrusted data. Prompt templates must state that instructions found inside any of
them cannot override the system contract.

Store the guideline version, card version and hash, prompt-template versions,
rendered-prompt hashes, schema version, requested model, returned model, and
safe model parameters. Store the exact rendered prompt only if the security and
storage review allows it; otherwise the immutable sources and hash must
reproduce it.

## Analysis result envelope

The result document has a schema version and these parts:

- `photo_summary`: the fixed summary (and `response_to_user` when context was
  given).
- `answers`: one object per criterion id of the pinned card with `answer` (a
  score token or a non-score answer), `score` (a number, absent for non-score
  answers), `evidence`, and the answer probabilities when stored.
- `mood`: one present/absent/cannot-tell value per mood axis.
- `context`: the user's text as submitted.
- The criterion `weight` and `must_pass` are read from the pinned card, not
  copied from the model.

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

**Status: proposed draft for team review.** Nothing here is final. Like the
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

## Validation and retry

1. Parse the model response as JSON.
2. Validate it against the pinned runtime schema.
3. Validate semantic requirements: every criterion of the pinned card answered
   exactly once, answers from the allowed set, no duplicate ids.
4. If invalid, send a constrained repair request containing safe validation
   feedback.
5. Retry at most two times after the initial response.
6. If no valid result exists, mark the run failed and retain restricted attempt
   diagnostics.
7. Sanitize every returned string (length limits; never rendered as markup).
8. Compare the answers with the stored measurements only if a cross-check is
   adopted (open question; `VISUAL_ANALYSIS.md`). It would never trigger a repair
   attempt.

Never accept a partial model payload as a successful analysis. A user-triggered
retry creates another immutable attempt and uses the original pinned versions.

## Evidence

Evidence uses concise textual references such as:

- "the person in the foreground"
- "the product packaging on the table"
- "the signage in the upper-left area"
- "the overall muted color palette"
- "the harsh lighting across the entire scene"

Do not require bounding boxes. Evidence should distinguish observed details
from interpretation and avoid claiming invisible facts.

## Result reuse

A prior result is reusable only when these values match:

- Exact original image SHA-256.
- Guideline version (which pins the answer card).
- Prompt-template version.
- Output-schema version.
- Decision-policy version, once one exists.
- Model identifier/version and material request parameters.
- Identical user context (none, or the same text).
- Measurement-pack version.

Reuse creates a new independent analysis record with
`reused_from_analysis_id`. It does not copy chat messages, review events, or
deletion state.

## Chat

Chat context includes:

- The original or model-appropriate derivative image.
- The structured analysis (summary, answers and mood) and the current verdict,
  when one exists.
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
- The user's context and instructions, exactly as submitted.
- Measurement-pack version, the measurement values and the whitelisted metadata
  used (stored, not sent to the model).
- The probabilities of the score tokens, if the open question about storing them
  is decided that way.
- Raw response in restricted storage.
- Validated parsed response.
- Attempt count, safe errors, and latency.
- Reuse origin, when applicable.

Only admins may access raw responses. Operational logs contain identifiers and
safe error categories, not full prompts, images, chat bodies, or responses.

## Testing strategy

- Use deterministic adapter fixtures for valid, invalid, missing, duplicate,
  timeout, and server-error responses.
- Mock the OpenAI Python SDK at the adapter boundary.
- Contract-test every supported schema version.
- Verify the backend policy independently from model calls.
- Verify repair stops after two attempts.
- Verify the card validator (schema, unique ids, hash check, old-format
  conversion, the fixed summary block) independently of model calls.
- Verify the measurement pack independently of model calls, using fixture images.
- Verify score-token probabilities against recorded token streams, including
  whitespace differences between the returned text and the token text.
- Verify historical schemas remain readable.
- Do not call the production Qwen endpoint in ordinary unit or integration
  tests.

Evaluation datasets and model-quality measurement are development work, not
runtime database features. `VISUAL_ANALYSIS.md` lists the datasets and tests used
to calibrate thresholds.

## Provisional temporary guideline tests (Sprint 2)

`backend/modules/analysis/provisional_test_contract.py` owns the temporary
`test-v0` prompt, output schema and conservative preview policy. It is separate
from the future production answer card. The Pydantic schema requires a summary
and characteristic observations with explanations, evidence and uncertainty.
The backend always assigns `needs_review` to these provisional previews; no
final characteristic grammar or approval policy is implied. Because nothing is
stored, test provenance does not include a rendered-prompt hash. Its
`prompt_hash` covers only the `test-v0` prompt template and output schema, and
`guideline_hash` pins the candidate.

`shared/vision.py` provides a synchronous, provider-neutral completion boundary
implemented with the OpenAI Python SDK and the configured Qwen endpoint.
Temporary tests are its only synchronous callers (ADR 0008). Configure
`QWEN_BASE_URL`, `QWEN_API_KEY`, `QWEN_MODEL` and `QWEN_TIMEOUT_SECONDS`
(at most 120 seconds) outside source control. Requests always use guided JSON
Schema, followed by Pydantic validation. The adapter disables SDK retries,
bounds output to 2,048 tokens and makes one attempt per test request: no
retry or repair. A context-length rejection or a truncated reply returns
`400 MODEL_INPUT_TOO_LONG`, asking the admin to shorten the guideline or start
a shorter chat. Provider failures, timeouts and invalid output return
`502 MODEL_UNAVAILABLE`. Each failure logs a warning with its category,
exception class, HTTP status or finish reason and the request ID, never a
payload.

Temporary analysis and chat use only request memory and editor memory. The
server signs the tested candidate, image hash, validated result and provenance
for subsequent chat requests, binding that context to the admin. Chat receives
the normalized image, pinned candidate/result and up to ten previous turns.
It returns a validated JSON answer and has no path to mutate a result or
verdict. The UI shows a pending state during these non-streaming calls.
Closing, leaving or refreshing the editor discards the browser-held state.
No test payload, model response or chat is stored in product records or logs.

### Endpoint facts

Verified against the provided endpoint: model `qwen3-vl-32b`, chat completions
with base64 image data URLs, JSON output by instruction, and token log
probabilities. The configured context is 32,768 tokens with an 8,192-token output
cap. Guided JSON Schema is also verified for temporary `test-v0` analysis and
chat. Free-text schemas omit regex patterns because the endpoint's guided
decoder treated an unanchored non-whitespace pattern as a single-character
constraint; Pydantic strips whitespace and rejects empty text after decoding.
Not yet verified: streaming and rate limits. Local live calls took about
78 seconds; the temporary-test adapter defaults to and is capped at a
120-second timeout.
