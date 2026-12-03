# Changelog

## 0.3.1

New:
- Cards can be a Markdown guideline in the Alignly app's format (`## Rule name`, then
  `- Meets:`, `- Misses:`, `- Mixed:` and `- Not a fault:` bullets), read with plain code, not a
  model. `--card guideline.md` works for `check` and `evaluate`, and the chatbot reads `.md`
  cards from its cards folder. In Python: `load_card("guideline.md")`, `card_from_markdown` and
  `read_markdown`.
- `alignlyphotos make-card` makes the card from a guideline (.md, .txt, .docx or .pdf), the
  same three ways as the app: a guideline in the rules format is built by plain code, anything
  else is drafted with AI using the same prompt as the app's AI draft (`--ai` forces it). In
  Python: `draft_card` and `read_guideline`.
- `alignlyphotos new-card` writes the app's guideline template to fill in.
- `check` prints a photo's answers grouped like the app's result page: Misses, Mixed, Meets,
  Can't assess, Not applicable, with a count each. The report and CSV say "Not applicable" and
  "This photo is not one of: ..." like the app.
- New dependency: `pypdf`, to read PDF guidelines.
- `alignlyphotos show-card` prints every rule as a table, or one rule in full with `--rule`.
- `alignlyphotos edit-card` changes a Markdown card and saves it: add rules, add or remove
  Meets, Misses, Mixed and Not a fault lines, change what a rule applies to, rename or remove
  rules. In Python: `card_table`, `rule_details`, `edit_card`, `card_to_markdown`, `save_card`.
- `examples/capital-one-guideline.md` and a Colab demo notebook, kept out of the PyPI upload.

## 0.3.0

Renamed from `brandcheck` to `alignlyPhotos`. Install with `pip install alignlyPhotos`, import
`alignlyphotos`, run `alignlyphotos` and `alignlyphotos-mcp`. Versions up to 0.2.0 were
published as `brandcheck`.

Changed, and not compatible with 0.2 (see "Moving from 0.2 to 0.3" in the README):
- Cards are written in Python (`Card` and `Rule`). Each rule says what a photo that `meets` it
  shows and what signs mean it `misses`.
- Each rule is asked in its own model call, and a photo's calls run at once. `calls="one"` or a
  list of groups packs rules into fewer calls.
- Each rule comes back as a level (`meets`, `mixed`, `misses`, `cannot_assess` or
  `not_applicable`) with a justification, in place of a 0-100 score.
- Rules that only apply to some kinds of photo are skipped, using one extra call that asks what
  kind of photo it is.
- `alignlyphotos check` replaces `score`. `evaluate` compares levels per rule with people's labels.
- Removed: `make_card`, JSON cards, the old free-text Markdown guidelines, weights, must-pass,
  the brand score, `show-card`, `edit-card` and `--min-score`.
- The scorer lives in `alignlyphotos.scorer` and is the same code the Alignly app runs.

## 0.2.0 (published as brandcheck)

New:
- `brandcheck score` takes folders and scores several photos at a time (`--workers`, default 4).
  One photo failing no longer stops the rest.
- Retries: a timeout, dropped connection, busy server (429 or 5xx) or broken JSON is tried again,
  waiting 2, 5 then 10 seconds (`--retries`, default 2). Missing settings or a wrong key stop the
  whole run straight away with a clear message.
- `--csv FILE`: one row per photo, best first, with a column per rule.
- `--html FILE`: a single-file report with thumbnails, scores and the reasons for each photo.
- `--cache DIR`: photos already scored with the same card, settings and model are not sent again.
- `--min-score N`: exit code 3 when any photo scores below N, for automated pipelines.
- `brandcheck show-card` and `brandcheck edit-card`: review a card as a table and change weights
  or must-pass rules without editing JSON.
- `brandcheck evaluate`: compare scores with human labels (on-brand yes/no and per-rule scores).
  Reports agreement, off-brand photos caught, the best cut-off, per-rule agreement and the
  biggest disagreements.
- `AnthropicModel` to run on Claude (`pip install brandcheck[anthropic]`,
  `VISION_MODEL_PROVIDER=anthropic`).
- `brandcheck-mcp`: brandcheck as tools for chatbots such as Claude Desktop
  (`pip install brandcheck[mcp]`).

Changed:
- `check_photo` results include `cached` (True or False).
- `score --json` with more than one photo prints a list. Failed photos appear with an `error`.

## 0.1.0

First release: `make_card`, `check_photo`, `brandcheck make-card` and `brandcheck score`.
