"""Command line: new-card, make-card, show-card, edit-card, check and evaluate.

The card is a Markdown guideline (.md) or a Python file that defines `card = Card(...)`. The
model comes from environment variables: VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY and
VISION_MODEL_NAME (plus VISION_MODEL_PROVIDER=anthropic to use Claude).

Exit codes: 0 all good, 1 something failed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from alignlyphotos import __version__, scorer
from alignlyphotos.adapters import PROVIDERS, model_from_env
from alignlyphotos.batch import (
    DEFAULT_MAX_CALLS,
    DEFAULT_WORKERS,
    check_many,
    find_photos,
    write_csv,
)
from alignlyphotos.card import InvalidCard, card_from_markdown, load_card, read_markdown
from alignlyphotos.card_tools import card_table, edit_card, rule_details, save_card
from alignlyphotos.check import DEFAULT_RETRIES
from alignlyphotos.draft import TEMPLATE, DraftFailed, draft_card, read_guideline
from alignlyphotos.evaluate import evaluate, format_report, read_labels
from alignlyphotos.images import ImageRejected
from alignlyphotos.model import ModelBudgetExceeded, ModelUnavailable
from alignlyphotos.report import LABELS, NOTES, ORDER, why, write_html


def _calls(value: str):
    """--calls per_rule, one, or groups of rule names: 'Rule A|Rule B;Rule C'."""
    if value in ("per_rule", "one"):
        return value
    return [[name.strip() for name in group.split("|")] for group in value.split(";")]


def _check(args, get_model) -> int:
    card = load_card(args.card)
    photos = find_photos(args.photos)
    if not photos:
        print("error: no .jpg, .jpeg or .png photos found", file=sys.stderr)
        return 1
    many = len(photos) > 1

    def progress(row, done, total):
        if many and not args.quiet:
            print(f"[{done}/{total}] {Path(row['photo']).name}  {_short(row)}", file=sys.stderr)

    rows = check_many(
        photos,
        card,
        get_model(),
        calls=_calls(args.calls),
        workers=args.workers,
        max_calls=args.max_calls,
        retries=args.retries,
        user_context=args.context or "",
        cache_dir=args.cache,
        on_result=progress,
    )
    if args.csv:
        write_csv(rows, args.csv, card)
    if args.html:
        write_html(rows, args.html, title=card.name)

    if args.json:
        items = [_json_item(r) for r in rows]
        print(json.dumps(items if many else items[0], indent=2))
    elif many:
        _print_table(rows)
    elif rows[0]["ok"]:
        _print_result(rows[0]["photo"], rows[0]["result"])
    else:
        print(f"error: {rows[0]['error']}", file=sys.stderr)

    for path, kind in ((args.csv, "CSV"), (args.html, "Report")):
        if path:
            print(f"{kind} saved to {path}", file=sys.stderr)
    failed = [r for r in rows if not r["ok"]]
    if failed and many:
        print(f"{len(failed)} of {len(rows)} photos could not be checked.", file=sys.stderr)
    return 1 if failed else 0


def _short(row) -> str:
    if not row["ok"]:
        return f"failed: {row['error']}"
    result = row["result"]
    text = f"{result.count('misses')} misses, {result.count('mixed')} mixed"
    return text + (" (cached)" if result.cached else "")


def _json_item(row) -> dict:
    if row["ok"]:
        return {"photo": row["photo"], **row["result"].to_dict()}
    return {"photo": row["photo"], "error": row["error"]}


def _print_table(rows) -> None:
    width = max(len(Path(r["photo"]).name) for r in rows)
    print(f"\n{'Photo':<{width}}  Misses  Mixed  Rules missed")
    for r in rows:
        name = Path(r["photo"]).name
        if not r["ok"]:
            print(f"{name:<{width}}  failed  {r['error']}")
            continue
        result = r["result"]
        missed = ", ".join(x.name for x in result.rules if x.level == "misses")
        counts = f"{result.count('misses'):>6}  {result.count('mixed'):>5}"
        print(f"{name:<{width}}  {counts}  {missed}".rstrip())
    print("\nThese are suggestions for a person to review, not a decision.")


def _print_result(photo: str, result) -> None:
    print(f"\n{photo}" + ("  (cached)" if result.cached else ""))
    for level in ORDER:  # grouped like the app's result page: misses first
        group = [r for r in result.rules if r.level == level]
        if not group:
            continue
        print(
            f"\n  {LABELS[level]} ({len(group)})" + (f"  {NOTES[level]}" if level in NOTES else "")
        )
        for r in group:
            print(f"    {r.name}")
            print(f"      {why(r)}")
    print()
    tokens = (
        f", {result.prompt_tokens} prompt + {result.output_tokens} output tokens"
        if result.prompt_tokens is not None
        else ""
    )
    print(
        f"  {len(result.calls)} calls in {result.seconds}s{tokens}. Card '{result.card}', "
        f"prompt {result.prompt_version}, model {result.model}."
    )
    print("  These are suggestions for a person to review, not a decision.")


def _evaluate(args, get_model) -> int:
    card = load_card(args.card)
    labels, warnings = read_labels(args.labels, card)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if not labels:
        print("error: no labelled photos in the CSV", file=sys.stderr)
        return 1

    def progress(row, done, total):
        if not args.quiet:
            print(f"[{done}/{total}] {Path(row['photo']).name}  {_short(row)}", file=sys.stderr)

    rows = check_many(
        [label["photo"] for label in labels],
        card,
        get_model(),
        calls=_calls(args.calls),
        workers=args.workers,
        max_calls=args.max_calls,
        retries=args.retries,
        cache_dir=args.cache,
        on_result=progress,
    )
    report = evaluate(labels, rows, card)
    print(json.dumps(report, indent=2) if args.json else format_report(report))
    return 0


def _pairs(values, flag: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for value in values or []:
        which, sep, text = value.partition("=")
        if not sep or not which.strip() or not text.strip():
            raise ValueError(f'{flag} needs RULE=TEXT, like {flag} "Bright, natural light=..."')
        out.setdefault(which.strip(), []).append(text.strip())
    return out


def _new_card(args, get_model) -> int:
    out = Path(args.output)
    if out.suffix.lower() not in (".md", ".markdown", ".txt"):
        out = out.with_suffix(".md")
    if out.exists() and not args.force:
        print(f"error: {out} already exists (add --force to replace it)", file=sys.stderr)
        return 1
    out.write_text(TEMPLATE, encoding="utf-8")
    print(f"Wrote {out}. Open it, replace the [bracketed] parts with your rules, then run:")
    print(f"  alignlyphotos show-card {out}")
    return 0


def _make_card(args, get_model) -> int:
    source = Path(args.guideline)
    text = read_guideline(source)
    out = Path(args.output) if args.output else source.with_name(f"{source.stem}-card.md")
    if out.resolve() == source.resolve():
        print("error: -o must be a different file from the guideline", file=sys.stderr)
        return 1
    title, rules, unplaced = (None, [], [])
    if source.suffix.lower() in (".md", ".markdown", ".txt"):
        title, rules, unplaced = read_markdown(text)
    name = args.name or title or source.stem
    if rules and not args.ai:
        card = card_from_markdown(text, name=name)
        how = "Built by plain code from the guideline's rules (no AI)."
        if unplaced:
            how += f" {len(unplaced)} line(s) were not part of a rule and were left out."
    else:
        why = "--ai was given" if args.ai else "the guideline is not in the rules format"
        print(
            f"Drafting the rules with AI because {why}. This takes a few minutes...",
            file=sys.stderr,
            flush=True,
        )
        card = draft_card(text, get_model(), name=name)
        how = "Drafted with AI. Review every rule: show-card --rule N, then fix with edit-card."
    save_card(card, out)
    print(card_table(card))
    print(f"\n{how}\nSaved to {out}. Use it with: alignlyphotos check photos/ --card {out}")
    return 0


def _show_card(args, get_model) -> int:
    card = load_card(args.card)
    print(rule_details(card, args.rule) if args.rule else card_table(card))
    return 0


def _edit_card(args, get_model) -> int:
    card = load_card(args.card)
    source = Path(args.card)
    out = Path(args.output) if args.output else source
    if out.suffix.lower() not in (".md", ".markdown", ".txt"):
        print(
            f"error: {source.name} is a Python card. Edit the file itself, or add -o card.md "
            "to save the edited card as Markdown",
            file=sys.stderr,
        )
        return 1
    single = {k: v[-1] for k, v in _pairs(args.applies_to, "--applies-to").items()}
    renames = {k: v[-1] for k, v in _pairs(args.rename, "--rename").items()}
    edited = edit_card(
        card,
        new_rules=args.add_rule or (),
        applies_to=single,
        add_meets=_pairs(args.add_meets, "--add-meets"),
        add_misses=_pairs(args.add_misses, "--add-misses"),
        add_mixed=_pairs(args.add_mixed, "--add-mixed"),
        add_not_a_fault=_pairs(args.add_not_a_fault, "--add-not-a-fault"),
        remove_lines=_pairs(args.remove_line, "--remove-line"),
        rename=renames,
        remove_rules=args.remove_rule or (),
        name=args.name,
    )
    save_card(edited, out)
    print(card_table(edited))
    print(f"\nSaved to {out}", file=sys.stderr)
    return 0


def _add_run_options(p) -> None:
    p.add_argument(
        "--card",
        required=True,
        help="the rules: a Markdown guideline (.md) or a Python file defining `card`",
    )
    p.add_argument(
        "--calls",
        default="per_rule",
        help="per_rule (default: one call per rule), one (every rule in one call), "
        "or groups of rule names like 'Rule A|Rule B;Rule C'",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"photos checked at the same time (default {DEFAULT_WORKERS})",
    )
    p.add_argument(
        "--max-calls",
        type=int,
        default=DEFAULT_MAX_CALLS,
        help=f"model calls in flight at once, over all photos (default {DEFAULT_MAX_CALLS})",
    )
    p.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"extra tries when a call fails (default {DEFAULT_RETRIES})",
    )
    p.add_argument("--cache", metavar="DIR", help="reuse results for photos already checked")
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.add_argument("-q", "--quiet", action="store_true", help="no progress lines")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="alignlyphotos", description="Check brand photos against a card of rules."
    )
    parser.add_argument("--version", action="version", version=f"alignlyphotos {__version__}")
    parser.add_argument(
        "--provider",
        choices=PROVIDERS,
        help="which kind of model API (default: VISION_MODEL_PROVIDER or openai)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new-card", help="start a new guideline from the template")
    p.add_argument("output", nargs="?", default="guideline.md", help="default: guideline.md")
    p.add_argument("--force", action="store_true", help="replace the file if it exists")
    p.set_defaults(run=_new_card)

    p = sub.add_parser(
        "make-card",
        help="turn a guideline (.md, .txt, .docx or .pdf) into a card",
        description="A guideline in the rules format (## Rule, - Meets:, - Misses:) is turned "
        "into a card by plain code. Any other guideline, or --ai, is drafted with AI "
        "(one model call, a few minutes), for you to review.",
    )
    p.add_argument("guideline", help="a .md, .txt, .docx or .pdf file")
    p.add_argument("-o", "--output", help="where to save the card (default: NAME-card.md)")
    p.add_argument("--ai", action="store_true", help="draft with AI even if it is in the format")
    p.add_argument("--name", help="the card's name (default: the guideline's title)")
    p.set_defaults(run=_make_card)

    p = sub.add_parser("show-card", help="show a card's rules as a table, or one rule in full")
    p.add_argument("card", help="a Markdown guideline (.md) or a Python card file")
    p.add_argument("--rule", help="show this rule in full (name or number)")
    p.set_defaults(run=_show_card)

    p = sub.add_parser(
        "edit-card",
        help="change rules in a Markdown card and save it",
        description="Change rules and save the card. RULE is a rule name or its number from "
        "show-card. Every option can be given more than once.",
    )
    p.add_argument("card", help="a Markdown guideline (.md), or a Python card with -o")
    p.add_argument("-o", "--output", help="save here instead of over the card (a .md file)")
    p.add_argument(
        "--add-rule",
        action="append",
        metavar="NAME",
        help="new rule; give it --add-meets and --add-misses lines too",
    )
    p.add_argument(
        "--applies-to",
        action="append",
        metavar="RULE=TEXT",
        help='the kind of photo, or "every photo"',
    )
    for kind in ("meets", "misses", "mixed", "not-a-fault"):
        p.add_argument(
            f"--add-{kind}",
            action="append",
            metavar="RULE=TEXT",
            help=f"add a {kind.replace('-', ' ').capitalize()} line",
        )
    p.add_argument(
        "--remove-line",
        action="append",
        metavar="RULE=LINE",
        help='drop a line, like "Bright, natural light=misses 2"',
    )
    p.add_argument("--rename", action="append", metavar="RULE=NEW NAME")
    p.add_argument("--remove-rule", action="append", metavar="RULE")
    p.add_argument("--name", help="a new card name")
    p.set_defaults(run=_edit_card)

    p = sub.add_parser("check", help="check photos (files or folders) against a card")
    p.add_argument("photos", nargs="+", help="JPEG or PNG files, or folders of them")
    _add_run_options(p)
    p.add_argument("--context", help="background about the photos, e.g. 'live event'")
    p.add_argument("--csv", metavar="FILE", help="save one row per photo")
    p.add_argument("--html", metavar="FILE", help="save a report with thumbnails")
    p.set_defaults(run=_check)

    p = sub.add_parser("evaluate", help="compare levels with people's labels")
    p.add_argument("labels", help="labels .csv: a photo column and one column per rule name")
    _add_run_options(p)
    p.set_defaults(run=_evaluate)
    return parser


def explain_error(exc: Exception) -> str | None:
    """A one-line message for errors a user can act on, or None for real bugs."""
    if isinstance(exc, ModelUnavailable):
        if exc.kind == "not_configured":
            return (
                "set VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY and VISION_MODEL_NAME"
                " (no quotes inside the values)"
            )
        if exc.kind == "http" and exc.status_code in (401, 403):
            return (
                f"the model server refused the key (http {exc.status_code}),"
                " check VISION_MODEL_API_KEY"
            )
        if exc.kind == "http" and exc.status_code == 404:
            return (
                "the model server has no such model (http 404),"
                " check VISION_MODEL_NAME and VISION_MODEL_BASE_URL"
            )
        code = f" {exc.status_code}" if exc.status_code else ""
        return f"model unavailable ({exc.kind}{code})"
    if isinstance(exc, ModelBudgetExceeded):
        return "the prompt or reply is too long for the model"
    if isinstance(exc, InvalidCard):
        return f"card is not valid: {exc}"
    if isinstance(exc, DraftFailed):
        return f"the AI draft was not a valid card after two tries ({exc}). Try again"
    if isinstance(exc, scorer.AnswerFailed):
        return f"the model's answer was not usable ({exc})"
    if isinstance(exc, (ImageRejected, OSError, json.JSONDecodeError, ValueError)):
        return str(exc)
    return None


def main(argv: list[str] | None = None, model=None) -> int:
    args = build_parser().parse_args(argv)

    def get_model():
        return model or model_from_env(args.provider)

    try:
        return args.run(args, get_model)
    except Exception as exc:  # noqa: BLE001
        message = explain_error(exc)
        if message is None:
            raise
        print(f"error: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
