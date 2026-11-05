# ADR 0016: The vision model is replaceable; every model value and limit is a setting

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Amends:** ADR 0006 (the model named in the stack and the `QWEN_*`
  configuration).

## Context

The specification named Qwen3-VL and the configuration used `QWEN_*` names. The
provided endpoint (read on 2026-11-05) is vLLM 0.25.0 serving
`QuantTrio/Qwen3-VL-32B-Instruct-AWQ` over two GPUs with a context of 32,768
tokens and at most 16 concurrent sequences, and its owner can change it at any
time. The card call also asked for an output budget of `500 + 200 per
criterion` tokens, which is 8,500 at 40 criteria, while real use is about 52 per
criterion.

## Decision

The project works with any capable vision model behind an OpenAI-compatible API.
Code never depends on one model's settings. The provider-neutral adapter and
the OpenAI Python SDK stay as decided; hosted OpenAI models are still not used.

Every model-dependent value and every limit is an environment setting, checked
at startup, with today's values as defaults in `backend/.env.example` and in
Compose. Changing one needs no code change.

| Group | Settings |
| --- | --- |
| Model | URL, key and name: `VISION_MODEL_BASE_URL`, `VISION_MODEL_API_KEY`, `VISION_MODEL_NAME` (renamed from `QWEN_*`) |
| Calls | Worker call timeout (180 s); max output tokens, which caps the card call's output budget |
| Concurrency | The model-call cap (16) and the live reserve (4); worker concurrency (2 live, 6 batch) |
| Image | The size sent to the model (1024 px) and its JPEG quality |
| Probabilities | Whether to request score probabilities (default on) |
| Retries | Tries (3) and waits (10 s, 30 s) |
| Limits | Upload rate limits (30 and 600 per minute) |

The card call's output budget is the smaller of `500 + 200 per criterion` and
the max-output-tokens setting. The endpoint facts (model name, context length,
output cap, concurrency ceiling) are recorded in `AI_INTEGRATION.md` as facts
about one deployment, not as requirements.

## Consequences

- Swapping the model is a configuration change plus a check that the endpoint
  supports images, guided JSON and, if probabilities are requested,
  log-probabilities. When it does not, probabilities are null (ADR 0011).
- Scores from different models are not comparable; the pinned model name is part
  of every run's provenance.
- The `QWEN_*` names keep working only until the pipeline change renames them;
  `.env.example` and the docs change together.
- Any concurrency cap is Alignly's own protection for latency and fairness, set
  below the endpoint's ceiling.

## Alternatives considered

- **Hard-code the current model and limits.** Rejected: the endpoint can change
  under the project at any time, and every limit would need a code change.
- **A model registry in the database.** Rejected: one deployment uses one model;
  environment settings are enough.
