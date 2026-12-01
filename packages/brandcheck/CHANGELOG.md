# Changelog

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
