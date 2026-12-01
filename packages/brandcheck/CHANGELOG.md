# Changelog

## 0.3.0

A new way of checking, shared with the Alignly app: you write a brand's rules in Python, and
each rule gets a level (meets, mixed or misses, or cannot_assess / not_applicable) with a
justification. This release breaks 0.2 code and cards.

New:
- `Card(name, rules)` and `Rule(name, applies_to, meets, misses, mixed, not_a_fault)`, checked
  when made: a name, at least one Meets and one Misses line, one line per sentence, unique rule
  names. Each rule's id is made from its name and stays hidden.
- `check_photo` asks one model call per rule by default, all at once, plus one picture-kind
  call when a rule applies only to some kinds of photo. `calls="one"` or
  `calls=[["Rule A", "Rule B"], ...]` packs rules into fewer calls; the result is the same
  shape either way.
- Results are a `PhotoResult`: per-rule `RuleResult`s, the card name and fingerprint, prompt
  version, model, and each call's seconds, tries and token counts.
- `brandcheck.scorer`: request builders, the picture-kind check, the reply reader and the
  answer mapping, the same module the Alignly backend scores with.
- `check_many(..., max_calls=16)` caps model calls in flight over all photos.
- `ModelReply.usage` for token counts.

Removed: `make_card` (AI guideline-to-card), JSON and Markdown cards, 0-100 scores, weights,
must-pass, the brand score, confidence, mood words, the photo summary, `show-card`,
`edit-card` and `--min-score`.

Migrating from 0.2:
- Rewrite the card in Python as `card = Card(...)`. For each old criterion write a `Rule`:
  what the 100 anchor described goes in `meets`, what the 0 or 25 anchors described goes in
  `misses` (one visible sign per line), and drop weights and must-pass.
- `check_photo(photo, card, model)` returns a `PhotoResult`: read `result.rules` (each with
  `level` and `justification`) instead of `result["brand_score"]` and `result["answers"]`.
  Drop `summary=` and `logprobs=`.
- Command line: `brandcheck score photos/ --card card.json` is now
  `brandcheck check photos/ --card card.py`. Labels for `evaluate` hold a level per rule name
  instead of scores and `on_brand`.
- MCP cards are Python files in `~/.brandcheck/cards`; the chatbot no longer makes or edits
  them.

## 0.2.0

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
