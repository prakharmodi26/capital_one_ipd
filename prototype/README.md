# Alignly prototype

This is the prototype we built to prove the guideline-to-answer-card and
photo-analysis flow end to end against the real model. It is a standalone folder,
separate from `backend/` and `frontend/`, and it is the reference for them:
use it as the working example of behavior, prompts and contracts. **Every
capability listed below must end up in the application.** The product documents
in `docs/` describe the same flow (`docs/WORKFLOWS.md`, `docs/AI_INTEGRATION.md`)
and win where they differ.

Two parts:

1. **Guideline to answer card.** Paste or upload the brand guideline Markdown, click "Generate answer card"
   (Qwen compiles it with guided JSON), edit the card, "Save guideline".
2. **Photo analysis.** Upload a JPEG/PNG (or click a sample). The page shows the photo summary and the filled
   answer card. Analysis only runs against a saved guideline and card.

There is no overall verdict. Each criterion gets a score; nothing combines them (`docs/decisions/0010-scored-criteria-without-overall-verdict.md`).

## Capabilities the application must have

Use this list to check the application against the prototype.

1. **Guideline editor:** paste, import a `.md` file (with a read-error message), a rendered Markdown preview.
2. **Answer card generation:** one guided-JSON Qwen call compiles the guideline into a card against a fixed
   meta-schema; code validates it (schema, unique ids, hash), retries once with the problems, shows progress for
   the minutes it takes, refuses guidelines too long for the model context.
3. **Card review and editing:** criteria with name, weight (high, medium, low), must-pass flag, definition and five
   score descriptions (100, 75, 50, 25, 0); add and remove criteria; mood word pairs; passages left out; a
   readable preview; raw JSON; the fixed photo summary block shown locked and never removable.
4. **Save contract:** guideline and card are saved together as an immutable version; saving fails with a clear
   message when there is no card, the card breaks the meta-schema, or its hash does not match the text. Saved
   versions can be opened in the editor again, and versions in the first card format are converted on read.
5. **Ready-made cards** for the sample guidelines as a fallback when the model is slow.
6. **Photo input:** JPEG or PNG validated by decoded content, type, extension, size and dimensions; sample photos.
7. **One image preparation step** for the model and the measurements: EXIF orientation, color profile to sRGB,
   transparency on white, at most 1024 px JPEG without metadata.
8. **Metadata shown plainly:** format, size, camera data (EXIF) and color profile present or "none".
9. **Measurements** computed on the same pixels and stored with each result, never sent to the model.
10. **Context and instructions** (optional, at most 2,000 characters) given with a photo, delimited and passed to
    every model call, stored and shown with the result.
11. **Card call:** one request answers every criterion and the mood words; score first, then one evidence sentence;
    scores 100, 75, 50, 25, 0 or "Can't assess" / "N/A".
12. **Score probabilities:** read from the score token (exact), stored with the answer, shown as one small
    confidence number, used for nothing else.
13. **Summary call:** content description, vibe and mood, sentiment, mood words, and a short response to the user
    when context was given; shown first.
14. **Result view:** summary and response first, then per-criterion rows (weight, must pass, score, evidence,
    confidence), mood words, the context; a failed criterion shows its error without failing the others.
15. **Saved results:** every finished analysis is stored and reopens without calling the model; timestamps shown
    in the user's local time.
16. **Resilience:** a clear banner with retry when the server cannot be reached; no half-broken page.
17. **Prompt safety:** no description of age, gender, ethnicity or other protected traits, no guessed
    relationships; image text, metadata and user context are data, not instructions.
18. **Configuration** from environment settings (`.env.example`), never from source.

## Setup

Python 3.12+ and [uv](https://docs.astral.sh/uv/):

```sh
cd prototype
uv venv
uv pip install -r requirements.txt
```

## Configure the model

Copy `.env.example` to `.env` and fill in the values:

```sh
cp .env.example .env
```

`QWEN_BASE_URL` and `QWEN_API_KEY` are required; `QWEN_MODEL` defaults to `qwen3-vl-32b`. The server reads `.env`
on start (variables already set in the environment win). `.env` is ignored by git, so never commit a real key. The
server starts without them, so saved results still open, but compiling and analyzing need them.

## Run

```sh
cd prototype
.venv/bin/uvicorn app:app --port 8000
```

Open <http://127.0.0.1:8000>.

## Walkthrough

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
| `measure.py` | Plain-code measurements adapted from the validated measurement module (pack `scout-pixels-1`); computed and stored, not shown or sent |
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
