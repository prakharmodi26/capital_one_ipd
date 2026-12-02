"""Check many photos: a few at a time, a cap on model calls in flight, one failure never stops
the rest, CSV out."""

from __future__ import annotations

import csv
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from alignlyphotos.card import Card, InvalidCard
from alignlyphotos.check import DEFAULT_RETRIES, call_groups, check_photo, model_label
from alignlyphotos.model import ModelUnavailable, VisionModel

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png"}
DEFAULT_WORKERS = 4
DEFAULT_MAX_CALLS = 16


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


class _Capped:
    """A model that lets at most `limit` calls run at once, across every photo."""

    def __init__(self, model: VisionModel, limit: int):
        self._model = model
        self._slots = threading.BoundedSemaphore(max(1, limit))
        self.label = model_label(model)  # the cache key names the real model

    def complete(self, *args, **kwargs):
        with self._slots:
            return self._model.complete(*args, **kwargs)


def check_many(
    photos,
    card: Card,
    model: VisionModel,
    *,
    calls="per_rule",
    workers: int = DEFAULT_WORKERS,
    max_calls: int = DEFAULT_MAX_CALLS,
    retries: int = DEFAULT_RETRIES,
    user_context: str = "",
    cache_dir=None,
    on_result=None,
) -> list[dict]:
    """Check every photo. Returns one row per photo, in the order given:
    {"photo", "ok", "result" (a PhotoResult), "error"}. `workers` photos are checked at once
    and at most `max_calls` model calls run at once in all. A photo that fails gets ok=False
    and the error message, and the others carry on. `on_result(row, done, total)` is called as
    each photo finishes.
    """
    if not isinstance(card, Card):
        raise InvalidCard(["card must be a Card"])
    call_groups(card, calls)  # a bad packing stops the run before any model call
    photos = [str(p) for p in photos]
    capped = _Capped(model, max_calls)
    total, done = len(photos), 0

    def one(photo):
        try:
            result = check_photo(
                photo,
                card,
                capped,
                calls=calls,
                user_context=user_context,
                retries=retries,
                cache_dir=cache_dir,
            )
            return {"photo": photo, "ok": True, "result": result, "error": None}
        except Exception as exc:  # noqa: BLE001  any failure belongs to this photo only
            if stops_everything(exc):
                raise
            return {"photo": photo, "ok": False, "result": None, "error": describe(exc)}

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


def describe(exc: Exception) -> str:
    kind = getattr(exc, "kind", None)
    if kind == "http":
        return f"model unavailable (http {getattr(exc, 'status_code', '')})"
    if kind:
        return f"model unavailable ({kind})"
    return f"{type(exc).__name__}: {str(exc) or type(exc).__name__}"[:300]


def write_csv(rows: list[dict], path, card: Card) -> None:
    """One row per photo, in the order checked. After the summary columns comes one column
    per rule (its name) with the level. Failed photos have an error and no levels."""
    names = [rule.name for rule in card.rules]
    header = ["photo", "status", "misses", "mixed", "meets", "error", *names]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            if not row["ok"]:
                blanks = [""] * len(names)
                writer.writerow([row["photo"], "failed", "", "", "", row["error"], *blanks])
                continue
            result = row["result"]
            levels = {r.name: r.level for r in result.rules}
            counts = [result.count(level) for level in ("misses", "mixed", "meets")]
            writer.writerow(
                [row["photo"], "ok", *counts, ""] + [levels.get(name, "") for name in names]
            )
