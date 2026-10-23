"""JSON-file storage under prototype/data/ (gitignored): immutable guideline versions and analysis results."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import cards

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("PROTOTYPE_DATA_DIR", ROOT / "data"))
GUIDELINES = DATA / "guidelines"
RESULTS = DATA / "results"
# Results shipped with the repo so the demo still opens something if the server or model is down.
BUNDLED_RESULTS = ROOT / "samples" / "results"


class SaveError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]
    return slug or "guideline"


def write_json_atomic(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False))
    tmp.replace(path)


def save_guideline(name: str, markdown: str, card) -> dict:
    """Write one new immutable version. Raises SaveError unless guideline and card satisfy the contract."""
    card = cards.normalize_card(card)
    problems = []
    if not name.strip():
        problems.append("guideline name is required")
    if not markdown.strip():
        problems.append("guideline Markdown is empty")
    if card is None:
        problems.append("no answer card: generate a card before saving (a guideline cannot be saved without one)")
    else:
        problems += cards.validate_card(card, markdown)
    if problems:
        raise SaveError(problems)
    slug = slugify(name)
    folder = GUIDELINES / slug
    folder.mkdir(parents=True, exist_ok=True)
    # Exclusive create: a version file is never overwritten, even by two concurrent saves.
    number = len(list(folder.glob("v*.json"))) + 1
    while True:
        path = folder / f"v{number:04d}.json"
        record = {"slug": slug, "name": name.strip(), "version": number, "created_at": now_utc(),
                  "guideline_hash": cards.guideline_hash(markdown),
                  "guideline_markdown": cards.normalize_markdown(markdown), "card": card}
        try:
            with path.open("x") as handle:
                handle.write(json.dumps(record, indent=2, ensure_ascii=False))
            return record
        except FileExistsError:
            number += 1


def get_guideline(slug: str, version: int) -> dict | None:
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        return None
    path = GUIDELINES / slug / f"v{version:04d}.json"
    if not path.exists():
        return None
    record = json.loads(path.read_text())
    record["card"] = cards.normalize_card(record["card"])  # older versions gain the fixed block on read; files stay as saved
    return record


def list_guidelines() -> list[dict]:
    out = []
    for path in sorted(GUIDELINES.glob("*/v*.json")) if GUIDELINES.exists() else []:
        r = json.loads(path.read_text())
        out.append({"slug": r["slug"], "name": r["name"], "version": r["version"], "created_at": r["created_at"],
                    "guideline_hash": r["guideline_hash"], "field_count": len(r["card"]["fields"])})
    return out


def save_result(result: dict, image_jpeg: bytes | None) -> None:
    write_json_atomic(RESULTS / f"{result['id']}.json", result)
    if image_jpeg:
        (RESULTS / f"{result['id']}.jpg").write_bytes(image_jpeg)


def _result_paths() -> dict[str, Path]:
    paths = {}
    for folder in (BUNDLED_RESULTS, RESULTS):  # data/ wins over bundled copies
        if folder.exists():
            for p in folder.glob("*.json"):
                paths[p.stem] = p
    return paths


def list_results() -> list[dict]:
    out = []
    for rid, path in _result_paths().items():
        r = json.loads(path.read_text())
        out.append({"id": rid, "created_at": r["created_at"], "image_name": r["image"]["name"],
                    "guideline": r["guideline"], "mode": r["mode"], "total_seconds": r["timing"]["total_s"],
                    "errors": sum(1 for a in r["answers"].values() if a.get("error")),
                    "bundled": path.parent == BUNDLED_RESULTS})
    return sorted(out, key=lambda r: r["created_at"], reverse=True)


def get_result(rid: str) -> dict | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
        return None
    path = _result_paths().get(rid)
    return json.loads(path.read_text()) if path else None


def result_image_path(rid: str) -> Path | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
        return None
    for folder in (RESULTS, BUNDLED_RESULTS):
        p = folder / f"{rid}.jpg"
        if p.exists():
            return p
    return None
