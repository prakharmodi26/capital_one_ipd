"""alignlyPhotos as tools for a chatbot (Claude Desktop or any MCP client).

Install with `pip install alignlyPhotos[mcp]` and run `alignlyphotos-mcp`. The model settings come
from the same VISION_MODEL_* variables. Cards are Markdown guidelines (.md) or Python files that
define `card = Card(...)`, kept in ALIGNLYPHOTOS_HOME/cards (default ~/.alignlyphotos/cards) and
picked by name. The chatbot cannot load a card from anywhere else, because loading a Python card
runs its file.
"""

from __future__ import annotations

import functools
import json
import os
import re
from pathlib import Path

from alignlyphotos.adapters import model_from_env
from alignlyphotos.batch import check_many, find_photos
from alignlyphotos.card import Card
from alignlyphotos.card import load_card as _load
from alignlyphotos.check import check_photo as _check

INSTRUCTIONS = """alignlyphotos checks brand photos against a card of photo rules.
Each rule's answer is meets, mixed or misses (or cannot_assess, or not_applicable when the
photo is not the kind of picture the rule is about), with a justification.
1. Call list_cards to see the brands set up on this computer. Cards are written in Python by
   the person; you cannot make or change them.
2. Check photos with check_photo or check_folder. Explain which rules the photo misses or
   only partly meets and why, using the justifications. Photos are file paths on this
   computer: ask for the path if the person only attached a picture.
Every answer is a suggestion for a person to review, never an approval."""

_get_model = model_from_env  # replaced in tests


def cards_dir() -> Path:
    return Path(os.environ.get("ALIGNLYPHOTOS_HOME", Path.home() / ".alignlyphotos")) / "cards"


def _read(name: str) -> Card:
    slug = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-")
    path = next(
        (p for p in (cards_dir() / f"{slug}.md", cards_dir() / f"{slug}.py") if p.is_file()), None
    )
    if not slug or path is None:
        raise ValueError(f"no card named '{name}'. Use list_cards to see the saved ones.")
    return _load(path)


def list_cards() -> str:
    """List the saved brand cards and their rules."""
    folder = cards_dir()
    found = sorted([*folder.glob("*.md"), *folder.glob("*.py")]) if folder.is_dir() else []
    if not found:
        return f"No cards yet. Put a Markdown guideline (.md) or a Python card file in {folder}."
    lines = []
    for path in found:
        try:
            card = _load(path)
            rules = ", ".join(rule.name for rule in card.rules)
            lines.append(f"{path.stem} ({card.name}): {len(card.rules)} rules: {rules}")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"{path.stem}: could not be read ({type(exc).__name__}: {exc})")
    return "\n".join(lines)


def check_photo(photo_path: str, card_name: str, context: str = "") -> str:
    """Check one photo against a saved card. `context` is any background the person gave
    about the photo (for example 'this is from a live event')."""
    result = _check(
        Path(photo_path).expanduser(), _read(card_name), _get_model(), user_context=context
    )
    return json.dumps(_compact(result), indent=2)


def check_folder(folder_path: str, card_name: str) -> str:
    """Check every .jpg, .jpeg and .png in a folder against a saved card. Returns one line
    per photo with the rules it misses. Can take a few minutes for many photos."""
    photos = find_photos([Path(folder_path).expanduser()])
    if not photos:
        return "No .jpg, .jpeg or .png photos in that folder."
    lines = []
    for row in check_many(photos, _read(card_name), _get_model()):
        name = Path(row["photo"]).name
        if not row["ok"]:
            lines.append(f"{name}: could not be checked ({row['error']})")
            continue
        result = row["result"]
        missed = [r.name for r in result.rules if r.level == "misses"]
        mixed = [r.name for r in result.rules if r.level == "mixed"]
        lines.append(
            f"{name}: misses {', '.join(missed) or 'none'}; mixed {', '.join(mixed) or 'none'}"
        )
    return "\n".join(lines)


def _compact(result) -> dict:
    return {
        "rules": [
            {"rule": r.name, "level": r.level, "justification": r.justification}
            for r in result.rules
        ],
        "card": result.card,
        "note": "Suggestions for a person to review, not a decision.",
    }


TOOLS = [list_cards, check_photo, check_folder]


def _friendly(tool, tool_error):
    """Turn errors into a short message the chatbot can pass on, instead of a stack trace."""
    from alignlyphotos.cli import explain_error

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
    server = Server("alignlyphotos", instructions=INSTRUCTIONS)
    for tool in TOOLS:
        server.tool()(_friendly(tool, ToolError))
    return server


def main() -> None:
    try:
        server = build_server()
    except ImportError:
        raise SystemExit(
            "alignlyphotos-mcp needs the mcp extra: pip install 'alignlyPhotos[mcp]'"
        ) from None
    server.run()


if __name__ == "__main__":
    main()
