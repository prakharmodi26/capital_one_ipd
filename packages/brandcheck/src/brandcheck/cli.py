"""Command line: `brandcheck make-card` and `brandcheck score`.

The model comes from the VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY and VISION_MODEL_NAME
environment variables.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from brandcheck import __version__
from brandcheck.analysis import AnswerFailed
from brandcheck.check import InvalidCard, check_photo, make_card
from brandcheck.compiler import CompileFailed
from brandcheck.images import ImageRejected
from brandcheck.model import ModelBudgetExceeded, ModelUnavailable, OpenAICompatibleModel


def _make_card(args, model) -> int:
    markdown = Path(args.guideline).read_text(encoding="utf-8")
    result = make_card(markdown, model, tries=args.tries)
    Path(args.output).write_text(json.dumps(result["card"], indent=2) + "\n", encoding="utf-8")
    print(f"Card with {len(result['card']['fields'])} criteria saved to {args.output}")
    for warning in result["quote_warnings"]:
        print(f"  warning: {warning}")
    return 0


def _score(args, model) -> int:
    card = json.loads(Path(args.card).read_text(encoding="utf-8"))
    for photo in args.photos:
        result = check_photo(
            photo, card, model, user_context=args.context or "", summary=not args.no_summary
        )
        if args.json:
            print(json.dumps({"photo": photo, **result}, indent=2))
        else:
            _print_result(photo, result)
    return 0


def _print_result(photo: str, result: dict) -> None:
    score = result["brand_score"]
    print(f"\n{photo}")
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
    print("  These are suggestions for a person to review, not a decision.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brandcheck", description="Score brand photos against a guideline."
    )
    parser.add_argument("--version", action="version", version=f"brandcheck {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    card = sub.add_parser("make-card", help="turn a guideline Markdown file into an answer card")
    card.add_argument("guideline", help="guideline .md file")
    card.add_argument("-o", "--output", default="card.json", help="where to save the card")
    card.add_argument("--tries", type=int, default=2, help="model attempts before giving up")
    card.set_defaults(run=_make_card)

    score = sub.add_parser("score", help="score one or more photos against a card")
    score.add_argument("photos", nargs="+", help="JPEG or PNG files")
    score.add_argument("--card", required=True, help="card .json file from make-card")
    score.add_argument("--context", help="background about the photo, e.g. 'live event'")
    score.add_argument("--no-summary", action="store_true", help="skip the photo summary call")
    score.add_argument("--json", action="store_true", help="print the full result as JSON")
    score.set_defaults(run=_score)
    return parser


def main(argv: list[str] | None = None, model=None) -> int:
    args = build_parser().parse_args(argv)
    model = model or OpenAICompatibleModel.from_env()
    try:
        return args.run(args, model)
    except ModelUnavailable as exc:
        if exc.kind == "not_configured":
            print(
                "error: set VISION_MODEL_BASE_URL, VISION_MODEL_API_KEY and VISION_MODEL_NAME",
                file=sys.stderr,
            )
        else:
            print(f"error: model unavailable ({exc.kind})", file=sys.stderr)
    except ModelBudgetExceeded:
        print("error: the guideline or reply is too long for the model", file=sys.stderr)
    except CompileFailed as exc:
        print(f"error: could not make a valid card: {exc}", file=sys.stderr)
    except InvalidCard as exc:
        print(f"error: card is not valid: {exc}", file=sys.stderr)
    except AnswerFailed as exc:
        print(f"error: the model's answer was not usable ({exc})", file=sys.stderr)
    except ImageRejected as exc:
        print(f"error: {exc}", file=sys.stderr)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())