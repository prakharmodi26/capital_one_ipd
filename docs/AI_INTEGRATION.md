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
