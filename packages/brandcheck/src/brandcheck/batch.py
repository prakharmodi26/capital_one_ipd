"""Score many photos at once: a few at a time, one failure never stops the rest, CSV out."""

from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from brandcheck.check import DEFAULT_RETRIES, check_photo, load_card
from brandcheck.model import ModelUnavailable, VisionModel

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png"}
DEFAULT_WORKERS = 4


def find_photos(paths) -> list[Path]:
    """Expand files and folders into a sorted list of photos. Folders are searched one level
    deep for .jpg, .jpeg and .png. Files are kept as given, whatever their suffix."""
    found = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            found += sorted(
                p for p in path.iterdir() if p.is_file() and p.suffix.lower() in PHOTO_SUFFIXES
            )
        else:
            found.append(path)
    return list(dict.fromkeys(found))  # drop repeats, keep order


def check_many(
    photos,
    card: dict,
    model: VisionModel,
    *,
    workers: int = DEFAULT_WORKERS,
    retries: int = DEFAULT_RETRIES,
    summary: bool = False,
    user_context: str = "",
    cache_dir=None,
    on_result=None,
) -> list[dict]:
    """Score every photo. Returns one row per photo, in the order given:
    {"photo", "ok", "result", "error"}. A photo that fails gets ok=False and the error message,
    and the others carry on. `on_result(row, done, total)` is called as each photo finishes.
    """
    card = load_card(card)  # a broken card should stop the run before any model call
    photos = [str(p) for p in photos]
    total = len(photos)
    done = 0

    def one(photo):
        try:
            result = check_photo(
                photo,
                card,
                model,
                user_context=user_context,
                summary=summary,
                retries=retries,
                cache_dir=cache_dir,
            )
            return {"photo": photo, "ok": True, "result": result, "error": None}
        except Exception as exc:  # noqa: BLE001  any failure belongs to this photo only
            if stops_everything(exc):
                raise
            return {"photo": photo, "ok": False, "result": None, "error": _describe(exc)}

    rows = [None] * total
    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        futures = {pool.submit(one, photo): i for i, photo in enumerate(photos)}
        for future in as_completed(futures):
            row = future.result()
            rows[futures[future]] = row
            done += 1
            if on_result:
                on_result(row, done, total)
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)  # don't wait for photos not started
        raise
    pool.shutdown()
    return rows


def stops_everything(exc: Exception) -> bool:
    """Errors every photo would hit: no model settings, a wrong key or a wrong model name."""
    if not isinstance(exc, ModelUnavailable):
        return False
    return exc.kind == "not_configured" or (
        exc.kind == "http" and exc.status_code in (401, 403, 404)
    )


def _describe(exc: Exception) -> str:
    kind = getattr(exc, "kind", None)
    text = str(exc) or type(exc).__name__
    if kind == "http":
        return f"model unavailable (http {getattr(exc, 'status_code', '')})"
    if kind:
        return f"model unavailable ({kind})"
    return f"{type(exc).__name__}: {text}"[:300]


def write_csv(rows: list[dict], path, card: dict) -> None:
    """One row per photo, best brand match first and failures last. After the summary columns
    comes one column per criterion with its score (blank when not scored)."""
    card = load_card(card)
    criteria = [f["id"] for f in card["fields"]]
    header = [
        "photo",
        "status",
        "brand_score",
        "uncapped_score",
        "capped",
        "must_pass_missed",
        "scored",
        "not_scored",
        "error",
        *criteria,
    ]

    def sort_key(row):
        score = _score(row)
        return (not row["ok"], -(score if score is not None else -1))

    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in sorted(rows, key=sort_key):
            if not row["ok"]:
                writer.writerow(
                    [row["photo"], "failed", "", "", "", "", "", "", row["error"]]
                    + [""] * len(criteria)
                )
                continue
            result = row["result"]
            bs = result["brand_score"] or {}
            by_id = {a["id"]: a for a in result["answers"]}
            writer.writerow(
                [
                    row["photo"],
                    "ok",
                    bs.get("score", ""),
                    bs.get("uncapped_score", ""),
                    "yes" if bs.get("capped") else "no",
                    "; ".join(m["name"] for m in bs.get("must_pass_misses", [])),
                    bs.get("scored_count", ""),
                    bs.get("not_scored_count", ""),
                    "",
                ]
                + [_cell(by_id.get(c)) for c in criteria]
            )


def _score(row):
    if not row["ok"]:
        return None
    bs = row["result"]["brand_score"]
    return bs["score"] if bs else None


def _cell(answer):
    if answer is None:
        return ""
    return answer["score"] if answer["score"] is not None else answer["answer"]
