# AI integration contract

## Scope

The application consumes a provided on-premises Qwen3-VL API served through
vLLM. It calls the endpoint through the OpenAI Python SDK. The SDK is configured
with the provided endpoint's OpenAI-compatible base URL, credentials, and model
identifier; the application does not call OpenAI-hosted models. The application
team owns request construction, validation, verdict calculation, retry
behavior, provenance, and user experience. It does not own model hosting, GPU
infrastructure, training, or fine-tuning.

## Contract status

The following are decided:

- Analyses use structured JSON output.
- The backend validates model output and computes the overall verdict.
- The result includes a summary, characteristics, explanations, textual
  evidence, and uncertainty reasons.
- Evidence refers to named or described subjects and whole-image qualities; it
  does not require coordinates.
- Invalid output receives up to two repair attempts.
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
6. Request identifiers for safe correlation when supported.

Treat guideline text and image content as untrusted data. Prompt templates must
state that instructions found inside either input cannot override the system
contract.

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
      "uncertainty_reason": null
    }
  ]
}
```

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
- Verify historical schemas remain readable.
- Do not call the production Qwen endpoint in ordinary unit or integration
  tests.

Evaluation datasets and model-quality measurement are development work after
the MVP. They are not runtime database features.
