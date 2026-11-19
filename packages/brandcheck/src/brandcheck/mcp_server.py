"""brandcheck as tools for a chatbot (Claude Desktop or any MCP client).

Install with `pip install brandcheck[mcp]` and run `brandcheck-mcp`. The model settings come
from the same VISION_MODEL_* variables. Cards are saved by name in BRANDCHECK_HOME
(default ~/.brandcheck/cards).

The flow the chatbot is told to follow: make a card from a guideline, show it to the person
and ask them to confirm or change it, then score photos with it.
"""

from __future__ import annotations

import functools
import json
import os
import re
import threading
import uuid
from pathlib import Path

from brandcheck.adapters import model_from_env
from brandcheck.batch import check_many, find_photos
from brandcheck.card_tools import card_table
from brandcheck.card_tools import edit_card as _edit
from brandcheck.check import check_photo as _check
from brandcheck.check import load_card
from brandcheck.check import make_card as _make

INSTRUCTIONS = """brandcheck scores brand photos against a photography guideline.
1. To set up a brand, call make_card with the guideline file. It takes a few minutes, so call
   card_status every 30 seconds or so until it is done.
2. When the card is ready, show the person the rules (name, weight, must-pass) and anything
   not turned into a rule, and ask them to confirm or change it before scoring any photo.
   Use edit_card for changes. Do not score photos with a card the person has not confirmed.
3. Score photos with check_photo or check_folder. Explain the brand match score, which
   must-pass rules were missed and why, using the evidence. Photos are file paths on this
   computer: ask for the path if the person only attached a picture.
Every score is a suggestion for a person to review, never an approval."""

_jobs: dict[str, dict] = {}
_get_model = model_from_env  # replaced in tests


def cards_dir() -> Path:
    return Path(os.environ.get("BRANDCHECK_HOME", Path.home() / ".brandcheck")) / "cards"


def _card_path(name: str) -> Path:
    path = Path(name)
    if path.suffix == ".json" and path.is_file():
        return path
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise ValueError("give the card a name, e.g. capital-one")
    return cards_dir() / f"{slug}.json"


def _read(name: str) -> dict:
    path = _card_path(name)
    if not path.is_file():
        raise ValueError(f"no card named '{name}'. Use list_cards to see the saved ones.")
    return load_card(json.loads(path.read_text(encoding="utf-8")))


def _save(name: str, card: dict) -> Path:
    path = _card_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    return path


# ---- tools --------------------------------------------------------------------------------


def list_cards() -> str:
    """List the saved brand cards and how many rules each has."""
    folder = cards_dir()
    found = sorted(folder.glob("*.json")) if folder.is_dir() else []
    if not found:
        return "No cards saved yet. Make one with make_card from a guideline Markdown file."
    lines = []
    for path in found:
        try:
            card = load_card(json.loads(path.read_text(encoding="utf-8")))
            must = sum(f["must_pass"] for f in card["fields"])
            lines.append(f"{path.stem}: {len(card['fields'])} rules, {must} must-pass")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"{path.stem}: could not be read ({exc})")
    return "\n".join(lines)


def make_card(guideline_path: str, name: str) -> str:
    """Start turning a guideline Markdown file into a card saved under `name`. This takes a
    few minutes and runs in the background: call card_status with the returned job id."""
    markdown = Path(guideline_path).expanduser().read_text(encoding="utf-8")
    _card_path(name)  # check the name before starting
    job_id = uuid.uuid4().hex[:8]
    _jobs[job_id] = {"state": "running", "name": name}

    def run():
        try:
            result = _make(markdown, _get_model())
            path = _save(name, result["card"])
            _jobs[job_id].update(state="done", path=str(path), warnings=result["quote_warnings"])
        except Exception as exc:  # noqa: BLE001  reported through card_status
            _jobs[job_id].update(state="failed", error=f"{type(exc).__name__}: {exc}")

    threading.Thread(target=run, daemon=True).start()
    return f"Started making card '{name}' (job {job_id}). Check with card_status('{job_id}')."


def card_status(job_id: str) -> str:
    """Whether a make_card job is still running, failed, or done (then shows the card)."""
    job = _jobs.get(job_id)
    if job is None:
        return f"No job {job_id}."
    if job["state"] == "running":
        return "Still making the card. Check again in about 30 seconds."
    if job["state"] == "failed":
        return f"Making the card failed: {job['error']}"
    text = [f"Card '{job['name']}' is ready ({job['path']}).", "", card_table(_read(job["name"]))]
    for warning in job.get("warnings", []):
        text.append(f"warning: {warning}")
    text += ["", "Show these rules to the person and ask them to confirm or change them."]
    return "\n".join(text)


def show_card(name: str, rule_id: str = "") -> str:
    """Show a card's rules as a table, or everything about one rule if rule_id is given."""
    return card_table(_read(name), details=rule_id or None)


def edit_card(
    name: str, weights: dict[str, str] | None = None, must_pass: dict[str, bool] | None = None
) -> str:
    """Change rule weights (low, medium or high) or must-pass (true/false), by rule id.
    Saves the card and returns the updated table."""
    card = _edit(_read(name), weights=weights, must_pass=must_pass)
    _save(name, card)
    return "Saved.\n\n" + card_table(card)


def check_photo(photo_path: str, card_name: str, context: str = "") -> str:
    """Score one photo against a saved card. `context` is any background the person gave
    about the photo (for example 'this is from a live event'). Takes about 30 to 60 seconds."""
    result = _check(
        Path(photo_path).expanduser(), _read(card_name), _get_model(), user_context=context
    )
    return json.dumps(_compact(result), indent=2)


def check_folder(folder_path: str, card_name: str) -> str:
    """Score every .jpg, .jpeg and .png in a folder against a saved card, four at a time.
    Returns one line per photo, best first. Can take a few minutes for many photos."""
    photos = find_photos([Path(folder_path).expanduser()])
    if not photos:
        return "No .jpg, .jpeg or .png photos in that folder."
    rows = check_many(photos, _read(card_name), _get_model(), summary=False)
    lines = []
    for row in sorted(rows, key=lambda r: -(_score(r) if _score(r) is not None else -1)):
        name = Path(row["photo"]).name
        if not row["ok"]:
            lines.append(f"{name}: could not be scored ({row['error']})")
            continue
        bs = row["result"]["brand_score"] or {}
        misses = ", ".join(m["name"] for m in bs.get("must_pass_misses", []))
        lines.append(
            f"{name}: {bs.get('score')}%" + (f", must-pass missed: {misses}" if misses else "")
        )
    return "\n".join(lines)


def _score(row):
    bs = row["result"]["brand_score"] if row["ok"] else None
    return bs["score"] if bs else None


def _compact(result: dict) -> dict:
    """What the chatbot needs to explain a result, without the raw probabilities."""
    bs = result["brand_score"] or {}
    out = {
        "brand_match": bs.get("score"),
        "uncapped": bs.get("uncapped_score"),
        "capped": bs.get("capped"),
        "must_pass_missed": bs.get("must_pass_misses", []),
        "rules": [
            {
                "rule": a["name"],
                "score": a["answer"],
                "confidence": None if a["confidence"] is None else round(a["confidence"], 2),
                "must_pass": a["must_pass"],
                "evidence": a["evidence"],
            }
            for a in result["answers"]
        ],
        "note": "Suggestions for a person to review, not a decision.",
    }
    if result.get("summary"):
        out["summary"] = result["summary"]
    return out


TOOLS = [list_cards, make_card, card_status, show_card, edit_card, check_photo, check_folder]


def _friendly(tool, tool_error):
    """Turn errors into a short message the chatbot can pass on, instead of a stack trace."""
    from brandcheck.cli import explain_error

    @functools.wraps(tool)
    def wrapper(*args, **kwargs):
        try:
            return tool(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            message = explain_error(exc) or f"{type(exc).__name__}: {exc}"
            raise tool_error(message) from None

    return wrapper


def build_server():
    try:
        from mcp.server.mcpserver import MCPServer as Server
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:  # mcp 1.x
        from mcp.server.fastmcp import FastMCP as Server
        from mcp.server.fastmcp.exceptions import ToolError
    server = Server("brandcheck", instructions=INSTRUCTIONS)
    for tool in TOOLS:
        server.tool()(_friendly(tool, ToolError))
    return server


def main() -> None:
    try:
        server = build_server()
    except ImportError:
        raise SystemExit(
            "brandcheck-mcp needs the mcp extra: pip install 'brandcheck[mcp]'"
        ) from None
    server.run()


if __name__ == "__main__":
    main()
