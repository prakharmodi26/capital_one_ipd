# alignlyPhotos

Check brand photos against your brand's photo rules with a vision model.

You write the rules in a Markdown file (or in Python). For each photo, alignlyPhotos asks the
model about every rule and gives you, per rule, a level (**meets**, **mixed** or **misses**, or
**cannot_assess** / **not_applicable**) and a short justification saying what in the photo led
to it. It is the same scorer the Alignly app uses, so a card gives the same calls and answers in
both.

Every answer is a suggestion for a person to review, not an approval.

## Quick start

```
pip install alignlyPhotos
alignlyphotos make-card guideline.pdf                  # your guideline becomes a card of rules
alignlyphotos show-card guideline-card.md              # look at the rules
alignlyphotos edit-card guideline-card.md --add-misses "1=The photo is very dark."
alignlyphotos check photos/ --card guideline-card.md --html report.html
```

Then open `report.html`: every photo, every rule, meets, mixed or misses, and why. Set up the
model first (below). No guideline yet? `alignlyphotos new-card guideline.md` writes a template
to fill in.

## Install

```
pip install alignlyPhotos
```

Needs Python 3.10 or newer. Extras: `alignlyPhotos[anthropic]` to run on Claude,
`alignlyPhotos[mcp]` to use it from a chatbot.

## Set up the model

alignlyPhotos works with any OpenAI-compatible vision model (for example Qwen3-VL served by vLLM,
Ollama, or OpenAI itself). Set three environment variables, with no quotes inside the values:

```
export VISION_MODEL_BASE_URL=https://your-server/v1
export VISION_MODEL_API_KEY=your-key
export VISION_MODEL_NAME=your-model-name
```

On Windows PowerShell use `$env:VISION_MODEL_BASE_URL="https://your-server/v1"` and so on.

To use Claude instead: `pip install alignlyPhotos[anthropic]`, then set
`VISION_MODEL_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` and `VISION_MODEL_NAME` (a Claude model
name).

## 1. Make the card

The card is the brand's list of photo rules, the answer card every photo is checked against.
There are three ways to make it, the same three as the Alignly app's rules editor:

| Way | Command | AI? |
|---|---|---|
| Write the rules yourself | `alignlyphotos new-card guideline.md`, then fill in the template | No |
| Build them from a guideline in the rules format | `alignlyphotos make-card guideline.md`, or just `--card guideline.md` | No |
| Draft them from any guideline (.md, .txt, .docx or .pdf) | `alignlyphotos make-card guideline.pdf` | Yes, one call, a few minutes |

`make-card` picks for you: a guideline in the rules format below is built by plain code, and
anything else is drafted with AI. Add `--ai` to draft with AI anyway. It saves the card as
`NAME-card.md` (or `-o card.md`) and prints its rules. An AI draft uses the same prompt as the
app's "Draft rules from the guideline with AI": it never invents numbers or rules about
personal traits, and every rule needs a person's review (`show-card`, `edit-card`).

### The rules format

A `# ` title names the card, each `## ` heading starts a rule, and labelled bullets fill it:

```
# Capital One photography rules

## Bright, natural light
Applies to: every photo
- Meets: The scene is bright and evenly lit, like daylight or soft window light.
- Misses: Shadows across faces or the main subject are dark and hard-edged.
- Misses: Large parts of the photo are dark or murky.
- Mixed: The light is mostly natural, but a small area has hard shadows.
- Not a fault: Soft, gradual shadows that give faces and objects shape are fine.
```

`Meets` and `Misses` are required, `Mixed` and `Not a fault` are optional, and a missing
`Applies to:` means every photo. The file is read with plain code, not a model, so what you
write is exactly what the model is asked. Lines that are not part of a rule are left out and
listed when the card loads. `examples/capital-one-guideline.md` in the repo is a full example.

```python
from alignlyphotos import load_card

card = load_card("guideline.md")
```

The same card in Python. A card is a name and all of a brand's rules. Each rule has:

- `name`: short and unique within the card.
- `applies_to`: the kind of photo the rule is about, in plain words, or `None` for every photo.
- `meets`: one or more lines saying what a photo that follows the rule visibly shows.
- `misses`: one or more lines naming the visible signs that a photo breaks it.
- `mixed` (optional): when the photo is in between.
- `not_a_fault` (optional): things that look like a fault but are fine.

```python
# card.py
from alignlyphotos import Card, Rule

card = Card(
    name="Capital One photography",
    rules=[
        Rule(
            name="Bright, natural light",
            applies_to=None,
            meets=["The scene is bright and evenly lit, like daylight or soft window light."],
            misses=[
                "Shadows across faces or the main subject are dark and hard-edged.",
                "Large parts of the photo are dark or murky.",
            ],
            mixed=["The light is mostly natural, but a small area has hard shadows."],
            not_a_fault=["Soft, gradual shadows that give faces and objects shape are fine."],
        ),
        Rule(
            name="Real, unposed moments",
            applies_to="lifestyle photos of people in an everyday situation",
            meets=["People are caught in the middle of a real activity."],
            misses=["People have stopped what they are doing to pose for the camera."],
        ),
    ],
)
```

The model reads each rule exactly as written, one line per sentence. Write lines about what can
be seen in the photo. A rule without a `meets` or `misses` line, an empty line, or two rules with
the same name are refused when the card is made.

### Look at it and change it

```
alignlyphotos show-card guideline.md                 # every rule as a table
alignlyphotos show-card guideline.md --rule 1        # one rule in full, lines numbered
alignlyphotos edit-card guideline.md --add-misses "Bright, natural light=The photo is mostly black."
alignlyphotos edit-card guideline.md --remove-line "Bright, natural light=misses 2"
alignlyphotos edit-card guideline.md --applies-to "Clear focal point=every photo"
alignlyphotos edit-card guideline.md --add-rule "Smiling people" \
    --add-meets "Smiling people=People smile naturally." --add-misses "Smiling people=Nobody smiles."
alignlyphotos edit-card guideline.md --rename "3=Clear subject" --remove-rule "Eye-level perspective"
```

A rule is its name or its number from `show-card`. `edit-card` saves over the file (or to `-o
new.md`) and prints the new table. Every option can be given more than once, and a change that
would leave a rule without a Meets or Misses line is refused with nothing saved. The saved file
is the same format, so it opens in the Alignly app too.

In Python: `card_table(card)`, `rule_details(card, 1)`, `edit_card(card, add_misses={...})` and
`save_card(card, "guideline.md")`.

## 2. Check photos

```python
from alignlyphotos import OpenAICompatibleModel, check_photo
from card import card

model = OpenAICompatibleModel.from_env()
result = check_photo("photo.jpg", card, model)
for r in result.rules:
    print(r.name, r.level, r.justification)
```

By default each rule is asked in its own model call, and all of a photo's calls are sent at
once. When some rules apply only to a kind of photo, one more call asks which of those kinds the
photo is; a rule whose kind the photo is not comes back `not_applicable`, decided by that check.
You can pack rules into fewer calls; the result has the same shape either way:

```python
check_photo("photo.jpg", card, model, calls="one")  # every rule in one call
check_photo("photo.jpg", card, model, calls=[["Rule A", "Rule B"], ["Rule C"]])
```

Rules left out of a `calls` list get a call of their own. One rule per call caught the most
faults in testing; packing saves tokens.

A result has:

- `rules`: one `RuleResult` per rule, in card order: `name`, `level`, `justification`,
  `applies_to` and `decided_by` (`model` or `picture_kind_check`).
- `card`, `card_fingerprint`, `prompt_version` and `model`: what produced it.
- `calls`: each call's rules, seconds, tries and token counts; `seconds`, `prompt_tokens` and
  `output_tokens` for the photo; `picture_kinds`, the kind check's answers.
- `to_dict()` for JSON, `count("misses")`, `rule("Rule A")`.

Other options: `user_context="live event"` (background for the model), `retries=2` (extra tries
when a call times out, the server is busy or a reply is broken), `max_calls=8` (calls at once),
`cache_dir=".alignlyphotos-cache"` (a photo checked with the same card, settings, prompt version
and model is read back instead of sent again). `photo` can be a path or the file's bytes.

Many photos:

```python
from alignlyphotos import check_many, write_csv, write_html

rows = check_many(["a.jpg", "b.jpg"], card, model, workers=4, max_calls=16)
write_csv(rows, "results.csv", card)  # one row per photo, a level column per rule
write_html(rows, "report.html")  # thumbnails, levels and justifications
```

`workers` photos run at once, and at most `max_calls` model calls are in flight over all of
them. A photo that fails gets an error in its row and the rest carry on.

## Command line

The card is a Markdown guideline (`.md`) or a Python file that defines `card`:

```
alignlyphotos check photo.jpg --card guideline.md
alignlyphotos check photo.jpg --card card.py
alignlyphotos check photos/ --card card.py --csv results.csv --html report.html
alignlyphotos check photos/ --card card.py --calls one
alignlyphotos check photos/ --card card.py --calls "Rule A|Rule B;Rule C"
```

Options: `--context`, `--workers 4`, `--max-calls 16`, `--retries 2`, `--cache DIR`, `--json`,
`-q`. Exit codes: 0 all good, 1 something failed.

Only load Python card files you trust: loading one runs its code. Markdown cards run no code.

## Check accuracy against people's labels

Make a CSV with a `photo` column (path relative to the CSV) and one column per rule, named
exactly as the rule, holding `meets`, `mixed`, `misses`, `cannot_assess` or `not_applicable`.
Blank cells are skipped.

```
photo,"Bright, natural light","Real, unposed moments"
shoot1/a.jpg,meets,meets
shoot1/b.jpg,misses,
```

```
alignlyphotos evaluate labels.csv --card card.py
```

The report shows how often alignlyPhotos gave the label's level, a label-against-alignlyPhotos
table, per rule agreement with the misses caught and the misses given wrongly, and the
disagreements with alignlyPhotos's justification. In Python: `read_labels` and `evaluate`.

## Using a different model

Anything with a matching `complete` method works. Pass it in place of `OpenAICompatibleModel`:

```python
from alignlyphotos import ModelReply


class MyModel:
    def complete(
        self,
        messages,
        schema,
        *,
        name="",
        max_tokens=2048,
        timeout=None,
        logprobs=False,
        require_stop=True,
    ):
        # call your model with the OpenAI-style messages, ask for JSON matching `schema`
        return ModelReply(
            content=json_text,
            requested_model="mine",
            returned_model="mine",
            finish_reason="stop",
            usage={"prompt_tokens": 1200, "output_tokens": 90},
        )
```

The model has to accept an image with text and return JSON in the requested shape. Return
`finish_reason="length"` when the reply was cut off. `usage` is optional. The prompts were
tuned on Qwen3-VL, so check a new model with `alignlyphotos evaluate` first.

## Building on top

`alignlyphotos.scorer` holds the parts the Alignly app and `check_photo` both use, as plain
functions on the card's dictionary form (`card.to_dict()`):

- `requests_for(card_dict, image_data_url, groups=..., ...)`: every model call of one photo as
  data (`CallRequest`: messages, JSON schema, output budget), the picture-kind check first.
- `read_reply(request, content, finish_reason)`: checks one reply against its schema and
  returns it, or raises `AnswerFailed` / `AnswerCutOff`.
- `answers_from(card_dict, replies_by_call_key)`: one answer per rule, applying the kind check.
- `call_ids(card_dict)`: the id each rule goes by inside the calls, made from its current name,
  so a card with other stored ids (the app keeps them on rename) sends the same calls.
- `kinds_of`, `rule_block`, `rules_schema`, `SYSTEM`, `INSTRUCTION`, `KINDS_PROMPT`,
  `PROMPT_VERSION`.

`alignlyphotos.images.prepare(data).data_url()` makes the photo copy the model sees (upright,
sRGB, at most 1024 px, JPEG without metadata).

## Use it from a chatbot (MCP)

```
pip install alignlyPhotos[mcp]
```

Put your card files in `~/.alignlyphotos/cards` (change with `ALIGNLYPHOTOS_HOME`), for example
`~/.alignlyphotos/cards/capital-one.md` (Markdown) or `capital-one.py` (Python). Then add
alignlyPhotos to Claude Desktop's config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "alignlyphotos": {
      "command": "alignlyphotos-mcp",
      "env": {
        "VISION_MODEL_BASE_URL": "https://your-server/v1",
        "VISION_MODEL_API_KEY": "your-key",
        "VISION_MODEL_NAME": "your-model-name"
      }
    }
  }
}
```

If Claude Desktop can't find `alignlyphotos-mcp`, use its full path instead (run
`which alignlyphotos-mcp` on Mac/Linux or `where alignlyphotos-mcp` on Windows to get it).

Then ask things like "check the photos in ~/shoot1 against capital-one". The chatbot can list
cards and check photos and folders. It picks cards by name from the cards folder only and cannot
make or change them.

## Moving from 0.2 to 0.3

The package was called `brandcheck` up to 0.2. Uninstall it and install `alignlyPhotos`, then
change `import brandcheck` to `import alignlyphotos`.

0.3 breaks 0.2 code and cards. It removes the Python `make_card`, JSON cards, 0-100 scores,
weights, must-pass, the brand score, confidence, mood words, the photo summary and
`--min-score`. In 0.3.1 `make-card`, `show-card` and `edit-card` are back for the new rules,
and `draft_card` replaces `make_card` in Python.

- The easiest way: `alignlyphotos make-card guideline.md` drafts a new card from your old
  guideline. Or rewrite the card as a Markdown guideline in the format above, or in Python as
  `card = Card(...)`. For each old criterion write a rule:
  what the 100 anchor described goes in `meets`, what the 0 or 25 anchors described goes in
  `misses` (one visible sign per line), and drop weights and must-pass. Rule names must be
  unique.
- `check_photo(photo, card, model)` returns a `PhotoResult`: read `result.rules` (each with
  `level` and `justification`) instead of `result["brand_score"]` and `result["answers"]`.
  Drop `summary=` and `logprobs=`.
- Command line: `alignlyphotos score photos/ --card card.json` is now
  `alignlyphotos check photos/ --card card.py`. Labels for `evaluate` hold a level per rule name
  instead of scores and `on_brand`.
- MCP cards are Markdown or Python files in `~/.alignlyphotos/cards`. The chatbot no longer
  makes or edits them.

## Run the tests

```
pip install -e ".[test,mcp,anthropic]"
pytest
```

The tests use a fake model, so they need no network or API key.
