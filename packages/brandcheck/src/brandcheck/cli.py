"""Command line: make-card, show-card, edit-card, score and evaluate.

The model comes from environment variables: VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY and
VISION_MODEL_NAME (plus VISION_MODEL_PROVIDER=anthropic to use Claude).

Exit codes: 0 all good, 1 something failed, 3 a photo scored below --min-score.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from brandcheck import __version__
from brandcheck.adapters import PROVIDERS, model_from_env
from brandcheck.analysis import AnswerFailed
from brandcheck.batch import DEFAULT_WORKERS, check_many, find_photos, write_csv
from brandcheck.card_tools import card_table, edit_card, parse_pairs
from brandcheck.check import DEFAULT_RETRIES, InvalidCard, load_card, make_card
from brandcheck.compiler import CompileFailed
from brandcheck.evaluate import DEFAULT_THRESHOLD, evaluate, format_report, read_labels
from brandcheck.images import ImageRejected
from brandcheck.model import ModelBudgetExceeded, ModelUnavailable
from brandcheck.report import write_html

BELOW_MIN_SCORE = 3


def _read_card(path) -> dict:
    return load_card(json.loads(Path(path).read_text(encoding="utf-8")))


def _write_card(card: dict, path) -> None:
    Path(path).write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")


# ---- cards -----------------------------------------------------------------------------


def _make_card(args, get_model) -> int:
    markdown = Path(args.guideline).read_text(encoding="utf-8")
    result = make_card(markdown, get_model(), tries=args.tries)
    _write_card(result["card"], args.output)
    print(f"Card with {len(result['card']['fields'])} criteria saved to {args.output}")
    for warning in result["quote_warnings"]:
        print(f"  warning: {warning}")
    print(f"Review it with: brandcheck show-card {args.output}")
    return 0


def _show_card(args, get_model) -> int:
    print(card_table(_read_card(args.card), details=args.rule))
    return 0


def _edit_card(args, get_model) -> int:
    weights = parse_pairs(args.weight, "--weight")
    must_pass = parse_pairs(args.must_pass, "--must-pass")
    if not weights and not must_pass:
        print("Nothing to change. Use --weight id=high or --must-pass id=no.", file=sys.stderr)
        return 1
    card = edit_card(_read_card(args.card), weights=weights, must_pass=must_pass)
    output = args.output or args.card
    _write_card(card, output)
    for criterion, value in weights.items():
        print(f"  {criterion}: weight {value.lower()}")
    for criterion, value in must_pass.items():
        print(f"  {criterion}: must-pass {value.lower()}")
    print(f"Saved to {output}")
    return 0


# ---- scoring -----------------------------------------------------------------------------


def _score(args, get_model) -> int:
    card = _read_card(args.card)
    photos = find_photos(args.photos)
    if not photos:
        print("error: no .jpg, .jpeg or .png photos found", file=sys.stderr)
        return 1
    many = len(photos) > 1
    model = get_model()

    def progress(row, done, total):
        if many and not args.quiet:
            what = _short(row)
            print(f"[{done}/{total}] {Path(row['photo']).name}  {what}", file=sys.stderr)

    rows = check_many(
        photos,
        card,
        model,
        workers=args.workers,
        retries=args.retries,
        summary=not args.no_summary,
        user_context=args.context or "",
        cache_dir=args.cache,
        on_result=progress,
    )
    if args.csv:
        write_csv(rows, args.csv, card)
    if args.html:
        write_html(rows, args.html)

    if args.json:
        items = [_json_item(r) for r in rows]
        print(json.dumps(items if many else items[0], indent=2))
    elif many:
        _print_table(rows)
    else:
        row = rows[0]
        if row["ok"]:
            _print_result(row["photo"], row["result"])
        else:
            print(f"error: {row['error']}", file=sys.stderr)

    for path, kind in ((args.csv, "CSV"), (args.html, "Report")):
        if path:
            print(f"{kind} saved to {path}", file=sys.stderr)
    failed = [r for r in rows if not r["ok"]]
    if failed:
        if many:
            print(f"{len(failed)} of {len(rows)} photos could not be scored.", file=sys.stderr)
        return 1
    if args.min_score is not None:
        low = [r for r in rows if (_brand(r) is None or _brand(r) < args.min_score)]
        if low:
            print(f"{len(low)} photo(s) below {args.min_score}%.", file=sys.stderr)
            return BELOW_MIN_SCORE
    return 0


def _brand(row):
    bs = row["result"]["brand_score"] if row["ok"] else None
    return bs["score"] if bs else None


def _short(row) -> str:
    if not row["ok"]:
        return f"failed: {row['error']}"
    score = _brand(row)
    text = "not scored" if score is None else f"{score}%"
    return text + (" (cached)" if row["result"].get("cached") else "")


def _json_item(row) -> dict:
    if row["ok"]:
        return {"photo": row["photo"], **row["result"]}
    return {"photo": row["photo"], "error": row["error"]}


def _print_table(rows) -> None:
    ordered = sorted(
        rows, key=lambda r: (not r["ok"], -(_brand(r) if _brand(r) is not None else -1))
    )
    width = max(len(Path(r["photo"]).name) for r in rows)
    print(f"\n{'Photo':<{width}}  {'Match':>6}  Must-pass missed")
    for r in ordered:
        name = Path(r["photo"]).name
        if not r["ok"]:
            print(f"{name:<{width}}  {'failed':>6}  {r['error']}")
            continue
        bs = r["result"]["brand_score"] or {}
        score = bs.get("score")
        misses = ", ".join(m["name"] for m in bs.get("must_pass_misses", []))
        print(f"{name:<{width}}  {'-' if score is None else f'{score}%':>6}  {misses}".rstrip())
    print("\nThese are suggestions for a person to review, not a decision.")


def _print_result(photo: str, result: dict) -> None:
    score = result["brand_score"]
    print(f"\n{photo}" + ("  (cached)" if result.get("cached") else ""))
    if score is None or score["score"] is None:
        print("  Brand match: not scored")
    else:
        capped = f" (capped from {score['uncapped_score']}%)" if score["capped"] else ""
        print(f"  Brand match: {score['score']}%{capped}")
        for miss in score["must_pass_misses"]:
            print(f"  Must-pass missed: {miss['name']} ({miss['score']})")
    for a in result["answers"]:
        confidence = f"{a['confidence']:.0%}" if a["confidence"] is not None else "n/a"
        print(f"  {a['answer']:>14}  conf {confidence:>4}  {a['name']}")
    if result["summary"]:
        print(f"  Summary: {result['summary']['content_description']}")
        if result["summary"].get("response_to_user"):
            print(f"  Reply: {result['summary']['response_to_user']}")
    print("  These are suggestions for a person to review, not a decision.")


# ---- evaluation --------------------------------------------------------------------------


def _evaluate(args, get_model) -> int:
    card = _read_card(args.card)
    labels, warnings = read_labels(args.labels, card)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if not labels:
        print("error: no labelled photos in the CSV", file=sys.stderr)
        return 1

    if args.results:
        rows = _rows_from_json(json.loads(Path(args.results).read_text(encoding="utf-8")))
    else:

        def progress(row, done, total):
            if not args.quiet:
                print(f"[{done}/{total}] {Path(row['photo']).name}  {_short(row)}", file=sys.stderr)

        rows = check_many(
            [label["photo"] for label in labels],
            card,
            get_model(),
            workers=args.workers,
            retries=args.retries,
            summary=False,
            cache_dir=args.cache,
            on_result=progress,
        )
        if args.save:
            items = [_json_item(r) for r in rows]
            Path(args.save).write_text(json.dumps(items, indent=2), encoding="utf-8")
            print(f"Scores saved to {args.save}", file=sys.stderr)

    report = evaluate(labels, rows, card, threshold=args.threshold)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))
    return 0


def _rows_from_json(data) -> list[dict]:
    items = data if isinstance(data, list) else [data]
    rows = []
    for item in items:
        if "error" in item:
            rows.append(
                {"photo": item["photo"], "ok": False, "result": None, "error": item["error"]}
            )
        else:
            result = {k: v for k, v in item.items() if k != "photo"}
            rows.append({"photo": item["photo"], "ok": True, "result": result, "error": None})
    return rows


# ---- parser ------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brandcheck", description="Score brand photos against a guideline."
    )
    parser.add_argument("--version", action="version", version=f"brandcheck {__version__}")
    parser.add_argument(
        "--provider",
        choices=PROVIDERS,
        help="which kind of model API (default: VISION_MODEL_PROVIDER or openai)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("make-card", help="turn a guideline Markdown file into an answer card")
    p.add_argument("guideline", help="guideline .md file")
    p.add_argument("-o", "--output", default="card.json", help="where to save the card")
    p.add_argument("--tries", type=int, default=2, help="model attempts before giving up")
    p.set_defaults(run=_make_card)

    p = sub.add_parser("show-card", help="show a card's rules as a table")
    p.add_argument("card", help="card .json file")
    p.add_argument("--rule", metavar="ID", help="show everything about one rule")
    p.set_defaults(run=_show_card)

    p = sub.add_parser("edit-card", help="change rule weights or must-pass settings")
    p.add_argument("card", help="card .json file")
    p.add_argument(
        "--weight",
        action="append",
        metavar="ID=LEVEL",
        help="low, medium or high (repeat for more rules)",
    )
    p.add_argument(
        "--must-pass",
        action="append",
        metavar="ID=YES/NO",
        help="yes or no (repeat for more rules)",
    )
    p.add_argument("-o", "--output", help="save to a new file instead of changing this one")
    p.set_defaults(run=_edit_card)

    p = sub.add_parser("score", help="score photos (files or folders) against a card")
    p.add_argument("photos", nargs="+", help="JPEG or PNG files, or folders of them")
    p.add_argument("--card", required=True, help="card .json file from make-card")
    p.add_argument("--context", help="background about the photos, e.g. 'live event'")
    p.add_argument("--no-summary", action="store_true", help="skip the photo summary call")
    p.add_argument(
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"photos scored at the same time (default {DEFAULT_WORKERS})",
    )
    p.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"extra tries when the model fails (default {DEFAULT_RETRIES})",
    )
    p.add_argument("--cache", metavar="DIR", help="reuse results for photos already scored")
    p.add_argument("--csv", metavar="FILE", help="save one row per photo")
    p.add_argument("--html", metavar="FILE", help="save a report with thumbnails")
    p.add_argument(
        "--min-score",
        type=int,
        metavar="N",
        help=f"exit with code {BELOW_MIN_SCORE} if any photo scores below N",
    )
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.add_argument("-q", "--quiet", action="store_true", help="no progress lines")
    p.set_defaults(run=_score)

    p = sub.add_parser("evaluate", help="compare scores with human labels")
    p.add_argument("labels", help="labels .csv (photo, on_brand, and/or one column per rule id)")
    p.add_argument("--card", required=True, help="card .json file")
    p.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_THRESHOLD,
        help=f"photos under this score count as flagged (default {DEFAULT_THRESHOLD})",
    )
    p.add_argument(
        "--results",
        metavar="FILE",
        help="use scores saved with --save or score --json instead of scoring again",
    )
    p.add_argument("--save", metavar="FILE", help="save the scores to compare again later")
    p.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    p.add_argument("--retries", type=int, default=DEFAULT_RETRIES)
    p.add_argument("--cache", metavar="DIR", help="reuse results for photos already scored")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("-q", "--quiet", action="store_true", help="no progress lines")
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
        return "the guideline or reply is too long for the model"
    if isinstance(exc, CompileFailed):
        return f"could not make a valid card: {exc}"
    if isinstance(exc, InvalidCard):
        return f"card is not valid: {exc}"
    if isinstance(exc, AnswerFailed):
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
