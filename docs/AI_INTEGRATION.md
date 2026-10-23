# AI integration contract

## Scope

The application consumes a provided on-premises Qwen3-VL API served through
vLLM. It calls the endpoint through the OpenAI Python SDK. The SDK is configured
with the provided endpoint's OpenAI-compatible base URL, credentials, and model
identifier; the application does not call OpenAI-hosted models. The application
team owns request construction, validation, verdict calculation, retry
behavior, provenance, and user experience. It does not own model hosting, GPU
infrastructure, training, or fine-tuning.

The application makes two kinds of analysis calls: a short subject-grounding call
and the analysis call. Code-computed measurements and whitelisted metadata
accompany the analysis call. `VISUAL_ANALYSIS.md` defines everything that happens
before and around these calls.

## Contract status

The following are decided:

- Analyses use structured JSON output.
- The backend validates model output and computes the overall verdict.
- The result includes a summary, characteristics, explanations, textual
  evidence, and uncertainty reasons.
- Evidence refers to named or described subjects and whole-image qualities; it
  does not require coordinates.
- Invalid output receives up to two repair attempts.
- The analysis call receives code-computed measurements and whitelisted metadata.
  The backend cross-checks the model's judgments against them.
- The result includes a descriptive mood block, separate from characteristic
  judgments.
- The model reports no confidence number. Uncertainty is expressed as reasons.
- Chat is explanatory and cannot mutate analysis or verdict state.
- Every result captures complete version provenance.

The following remain evolving:

- Markdown guideline grammar.
- Characteristic definitions and statuses.
- Exact model-output JSON schema.
- Backend decision-policy grammar.
- Prompt templates and repair prompts.

Every evolving contract must have an explicit version and fixtures before it
is used in stored production results.

## Adapter boundary

Define a provider-neutral adapter with operations equivalent to:

```python
from collections.abc import AsyncIterator
from typing import Protocol


class VisionModelAdapter(Protocol):
    async def analyze(self, input: AnalysisModelInput) -> RawModelResult: ...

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

## Prompt composition

An analysis request combines:

1. A versioned system prompt defining safety and output behavior.
2. The exact pinned guideline Markdown or its validated compiled form.
3. The versioned output schema.
4. The versioned backend decision-policy inputs required from the model.
5. The normalized image.
6. The measurement block and the metadata block (`VISUAL_ANALYSIS.md`): values
   with units, labeled as automatically computed and possibly wrong.
7. Request identifiers for safe correlation when supported.

Treat guideline text, image content, metadata, and measurements as untrusted
data. Prompt templates must state that instructions found inside any of them
cannot override the system contract.

Vision-language models trust text over the image when the two conflict. The
prompt therefore tells the model to report any conflict between a measurement and
what it sees in `uncertainty_reason`, and only whitelisted numeric metadata is
included.

Store the guideline version, prompt-template version, rendered-prompt hash,
schema version, policy version, requested model, returned model, and safe model
parameters. Store the exact rendered prompt only if the security and storage
review allows it; otherwise the immutable sources and hash must reproduce it.

## Structured analysis envelope

The following is illustrative, not the final schema:

```json
{
  "schema_version": "1",
  "summary": "Short overall analysis",
  "characteristics": [
    {
      "id": "visual_tone",
      "name": "Visual tone",
      "status": "pass",
      "explanation": "The photograph has a warm, approachable tone.",
      "evidence": [
        "Natural expressions of the people in the foreground",
        "Warm ambient lighting across the photograph"
      ],
      "uncertainty_reason": null,
      "measurements_used": ["tone.mean_luminance"],
      "measurement_conflict": null
    }
  ],
  "mood": {
    "descriptors": ["warm", "candid"],
    "posed_vs_candid": "candid",
    "summary": "A relaxed, friendly moment.",
    "evidence": ["Natural expressions of the people in the foreground"],
    "guideline_alignment": {
      "guideline_states_tone": true,
      "status": "pass",
      "explanation": "Matches the guideline's approachable tone."
    }
  }
}
```

`measurements_used` names the measurements a judgment relied on.
`measurement_conflict` states any disagreement the model noticed. `mood` is
descriptive; its alignment entry exists only when the guideline states a tone.

The stable outer envelope should use arrays for dynamic characteristics rather
than characteristic names as JSON properties. This lets new guideline versions
change the characteristic set without changing database columns or general UI
rendering.

The schema must reject unknown structural corruption, missing required
characteristics, invalid statuses, and duplicate characteristic IDs. Preserve
unknown forward-compatible metadata only through an explicit extension field.

## Backend verdict calculation

The model returns characteristic judgments and evidence. The backend applies a
decision policy pinned to the guideline version and stores the computed
`aligned`, `not_aligned`, or `needs_review` verdict.

The final policy grammar is intentionally undecided. It may classify
characteristics as blocking, review-triggering, advisory, or use another
general mechanism agreed during implementation. Regardless of grammar:

- The policy is deterministic for a validated result.
- The policy is versioned and stored or reproducibly referenced.
- The browser never calculates the verdict.
- Unhandled uncertainty takes the conservative path to `needs_review`.
- A policy error fails the run rather than silently approving the image.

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
3. Validate semantic requirements such as expected characteristic coverage.
4. If invalid, send a constrained repair request containing safe validation
   feedback.
5. Retry at most two times after the initial response.
6. If no valid result exists, mark the run failed and retain restricted attempt
   diagnostics.
7. Sanitize every returned string (length limits; never rendered as markup).
8. Cross-check the valid result against the measurements and the grounding
   result (`VISUAL_ANALYSIS.md`). A failed check marks the characteristic uncertain
   and leads to `needs_review`. It does not trigger a repair attempt.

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
- Guideline version.
- Prompt-template version.
- Output-schema version.
- Decision-policy version.
- Model identifier/version and material request parameters.
- Measurement-pack version and grounding prompt version.

Reuse creates a new independent analysis record with
`reused_from_analysis_id`. It does not copy chat messages, review events, or
deletion state.

## Chat

Chat context includes:

- The original or model-appropriate derivative image.
- The structured analysis and computed/current verdict.
- The pinned guideline version.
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

- Guideline version and content hash.
- Prompt-template version and rendered hash.
- Output-schema version.
- Decision-policy version.
- Requested and returned model identifiers.
- Safe request parameters.
- Measurement-pack version, the measurement values, the whitelisted metadata used,
  and the grounding result (internal, not displayed).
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
- Verify the cross-check rules and the measurement pack independently of model
  calls, using fixture images.
- Verify historical schemas remain readable.
- Do not call the production Qwen endpoint in ordinary unit or integration
  tests.

Evaluation datasets and model-quality measurement are development work, not
runtime database features. `VISUAL_ANALYSIS.md` lists the datasets and tests used
to calibrate thresholds.

## Endpoint facts

Verified against the provided endpoint: model `qwen3-vl-32b`, chat completions
with base64 image data URLs, JSON output by instruction, and token log
probabilities. The configured context is 32,768 tokens with an 8,192-token output
cap. Not yet verified: structured-output mode, streaming, and rate limits.
