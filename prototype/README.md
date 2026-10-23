# Alignly prototype (throwaway demo)

A standalone demo, separate from `backend/` and `frontend/`. Two parts:

1. **Guideline to answer card.** Paste or upload the brand guideline Markdown, click "Generate answer card"
   (Qwen compiles it with guided JSON), edit the card, "Save guideline".
2. **Photo analysis.** Upload a JPEG/PNG (or click a sample). The page shows the photo summary and the filled
   answer card. Analysis only runs against a saved guideline and card.

There is no overall verdict. Each criterion gets a score; nothing combines them.

## Setup

Python 3.12+ and [uv](https://docs.astral.sh/uv/):

```sh
cd prototype
uv venv
uv pip install -r requirements.txt
```

## Configure the model

```sh
export QWEN_BASE_URL="https://<your-vllm-host>/v1"
export QWEN_API_KEY="<key>"          # never commit this
export QWEN_MODEL="qwen3-vl-32b"     # optional, this is the default
```

For a local test run, read the key from `providers["endeavour-vllm"]` in `~/.pi/agent/models.json.backup`
(`baseUrl` and `apiKey`). The server starts without the variables, so saved results still open, but compiling
and analyzing need them.

## Run

```sh
cd prototype
.venv/bin/uvicorn app:app --port 8000
```

Open <http://127.0.0.1:8000>.

## Demo path

1. Tab 1: load "Sample 1", "Sample 2" or "Sample 3" (or upload a `.md`), then "Generate answer card" (2 to 4
   minutes on the shared server) or "Use ready-made card" as the fallback. Change a criterion, then "Save guideline".
   Saving fails with a clear message if there is no card, the card breaks the meta-schema, or the card was generated
   from different guideline text (hash check).
   - Sample 1: portal draft with `Weight:` lines. Sample 2: 32 rules with IDs, weights and written 100/75/50/25/0
     anchors that the compiler copies. Sample 3: plain prose, weights read from wording such as "essential".
2. Tab 2: pick a sample or Unsplash photo (or upload one), optionally add context or instructions, and "Analyze".
   One model call answers the whole card; a second writes the photo summary (with a short response to the user
   when context was given), which appears first.
3. "Saved results": every finished analysis is stored and can be reopened without calling the model.
   `samples/results/` holds a few results shipped with the repo as a last-resort fallback.

## Files

| File | Purpose |
| --- | --- |
| `app.py` | FastAPI routes and in-memory job tracking |
| `cards.py` | Card meta-schema, validation, guideline hash, old-format conversion (the contract) |
| `compiler.py` | Compile prompt: guideline Markdown to card (Qwen, guided JSON) |
| `analyze.py` | Fill a card for a photo with one call, plus the photo summary call |
| `qwen.py` | OpenAI SDK client for the vLLM endpoint, payload-free errors, score-token probabilities |
| `imageprep.py` | One shared prep step (EXIF orientation, ICC to sRGB, alpha on white, 1024 px JPEG for the model) |
| `measure.py` | Plain-code measurements adapted from the validated scout module; computed and stored, not shown or sent |
| `store.py` | JSON files under `data/` (gitignored): immutable guideline versions, results |
| `static/index.html` | The whole UI (vanilla JS, no build step) |
| `samples/` | Sample guidelines, sample photos, Unsplash example list, ready-made cards, bundled results |

## Design notes

- **Card = contract.** `card = {card_version, guideline_hash, photo_summary, fields[], mood_axes[], not_compiled[]}`.
  Each entry in `fields` is one criterion: `id, name, definition, guideline_quote, weight (high|medium|low),
  must_pass, answer_type, anchors{100, 75, 50, 25, 0}`. `answer_type` is `score5` only; `cards.py` is where another
  type would be added. 100 always means the guideline's desired condition, 0 its contrary. The weight says how much a
  criterion counts; `must_pass` is a separate flag. Cards in the first format (`importance`, named `levels`) are
  converted when opened or saved.
- **Answers.** One of the scores 0, 25, 50, 75, 100, or `cannot_assess` / `not_applicable` (shown as "Can't assess"
  and "N/A", never scored), plus one evidence sentence for humans. `score` comes before `evidence` in the schema. The
  score is the first token of the value, so its probability is exact: one small confidence number is shown per
  answer, and the full per-score distribution is stored in the result. Uncalibrated, not used for anything.
- **Fixed photo summary.** Every card carries a locked `photo_summary` block (constant in `cards.py`, added by
  code, required by the meta-schema). Each analysis fills it with its own call: content description, vibe and mood,
  sentiment (label plus analysis), 3-5 mood words, and a `response_to_user` when context was given.
- **Measurements** are computed and stored with each result but never shown or sent to the model (they did not help
  in the experiments, and false values leaked into explanations).
- **Context and instructions** typed on the Analyze tab go into every model call of that analysis, delimited as
  user-provided context, and are stored and shown with the result. Every criterion applies to every photo; one that
  is irrelevant to a photo is answered `not_applicable`.
- **Unsplash examples** (`samples/unsplash.json`) list photo ids, page URLs, credit and CDN URLs only. The server
  downloads an image on first click into `data/cache/` (gitignored). Image files and the dataset are never committed
  (the Unsplash dataset terms restrict redistribution); results made from Unsplash photos are not bundled.
- **Failed answers** are shown as errors; nothing is treated as a pass.
- Object detection is intentionally not included.
- Storage is plain files in `prototype/data/` (set `PROTOTYPE_DATA_DIR` to move it). Delete the folder to reset.
