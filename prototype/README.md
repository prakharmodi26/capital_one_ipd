# Alignly prototype (throwaway demo)

A standalone demo, separate from `backend/` and `frontend/`. Two parts:

1. **Guideline to answer card.** Paste or upload the brand guideline Markdown, click "Generate answer card"
   (Qwen compiles it with guided JSON), edit the card, "Save guideline + card".
2. **Photo analysis.** Upload a JPEG/PNG (or click a sample). The page shows the metadata the file actually
   has, plain-code measurements, and the filled answer card from Qwen. Analysis only runs against a saved
   guideline + card pair.

No scoring or verdict: the page only shows the level each field got, plus a "not calibrated" count of levels.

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

1. Tab 1: "Load sample guideline" (it carries `Importance:` lines), "Generate answer card" (about 2 minutes on
   the shared server; "Load precompiled sample card" is the fallback), change a field, "Save guideline + card".
   Saving fails with a clear message if there is no card, the card breaks the meta-schema, or the card was
   generated from different guideline text (hash check).
2. Tab 2: pick a sample photo, choose per-field (default, 4 parallel calls) or single-call mode, "Analyze".
   Fields fill in as answers arrive; a failing field shows its error without failing the card.
3. "Saved results": every finished analysis is stored and can be reopened without calling the model.
   `samples/results/` holds a few results shipped with the repo as a last-resort fallback.

## Files

| File | Purpose |
| --- | --- |
| `app.py` | FastAPI routes and in-memory job tracking |
| `cards.py` | Card meta-schema, validation, guideline hash (the contract) |
| `compiler.py` | Compile prompt: guideline Markdown to card (Qwen, guided JSON) |
| `analyze.py` | Fill a card for a photo: per-field and single-call modes, level probabilities |
| `qwen.py` | OpenAI SDK client for the vLLM endpoint, payload-free errors, level-token probabilities |
| `imageprep.py` | One shared prep step (EXIF orientation, ICC to sRGB, alpha on white, 1024 px JPEG for the model) |
| `measure.py` | Plain-code measurements adapted from the validated scout module; run on the same prepared pixels |
| `store.py` | JSON files under `data/` (gitignored): immutable guideline versions, results |
| `static/index.html` | The whole UI (vanilla JS, no build step) |
| `samples/` | Sample guideline, sample photos, precompiled card, bundled results |

## Design notes

- **Card = contract.** `card = {card_version, guideline_hash, fields[], mood_axes[], not_compiled[]}`. Each field has
  `id, name, definition, guideline_quote, importance (must|important|nice_to_have), must_pass, applies_to,
  answer_type, levels{clearly_not..clearly_yes}`. `answer_type` is `level5` only; `cards.py` is where another type
  would be added. `yes` always means the guideline's desired condition.
- **Fixed photo summary.** Every card carries a locked `photo_summary` block (constant in `cards.py`, required by the
  meta-schema, so saving fails if it is removed). Each analysis fills it with its own call: content description, vibe
  and mood, sentiment (label plus analysis), and 3-5 mood words. It is shown above the guideline fields.
- **Answers.** One of five levels, or `cannot_assess` / `not_applicable`, plus one evidence sentence (for humans
  only). `level` comes before `evidence` in every schema. Level-token probabilities are stored and shown small as
  "model probability, uncalibrated"; they are not used for anything.
- **Measurements** are shown and stored but not sent to the model unless the toggle is on (they did not help in the
  experiments, and false values leaked into explanations). Small images are flagged as not size-comparable.
- **Unknown or failed answers** are shown as errors; nothing is treated as a pass.
- Object detection is intentionally not included.
- Storage is plain files in `prototype/data/` (set `PROTOTYPE_DATA_DIR` to move it). Delete the folder to reset.
