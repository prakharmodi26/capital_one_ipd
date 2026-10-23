"""Prototype web server: guideline -> answer card, and photo analysis against a saved card.

Run from this folder:  uvicorn app:app --port 8000   (see README.md)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import urllib.request
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import analyze
import cards
import compiler
import imageprep
import measure
import qwen
import store

ROOT = Path(__file__).parent
SAMPLES = ROOT / "samples"
app = FastAPI(title="Alignly prototype")
JOBS: dict[str, dict] = {}
_tasks: set[asyncio.Task] = set()  # keep references so running jobs are not garbage collected


class CompileRequest(BaseModel):
    markdown: str


class SaveRequest(BaseModel):
    name: str
    markdown: str
    card: dict | None = None


@app.get("/api/status")
def status():
    return {"model": qwen.MODEL, "qwen_configured": qwen.configured(), "card_meta_version": cards.CARD_VERSION,
            "photo_summary": cards.PHOTO_SUMMARY}


@app.get("/api/meta-schema")
def meta_schema():
    return cards.CARD_SCHEMA


SAMPLE_GUIDELINES = {1: ("Capital One photography (demo)", "guideline.md", "sample-card.json"),
                     2: ("Capital One photography v2 (compile-ready)", "guideline-v2.md", "sample-card-v2.json"),
                     3: ("Capital One photography v3 (natural)", "guideline-v3.md", "sample-card-v3.json")}


@app.get("/api/sample-guideline")
def sample_guideline(v: int = 1):
    if v not in SAMPLE_GUIDELINES:
        raise HTTPException(404, "unknown sample guideline")
    name, md, _ = SAMPLE_GUIDELINES[v]
    return {"name": name, "markdown": (SAMPLES / md).read_text()}


@app.get("/api/sample-card")
def sample_card(v: int = 1):
    """A card compiled earlier for a sample guideline, so the demo can continue if the model is slow."""
    if v not in SAMPLE_GUIDELINES:
        raise HTTPException(404, "unknown sample card")
    path = SAMPLES / SAMPLE_GUIDELINES[v][2]
    if not path.exists():
        raise HTTPException(404, "no precompiled sample card")
    return JSONResponse(cards.normalize_card(json.loads(path.read_text())))


@app.post("/api/compile")
async def compile_endpoint(req: CompileRequest):
    if not req.markdown.strip():
        raise HTTPException(422, {"problems": ["guideline Markdown is empty"]})
    try:
        return await compiler.compile_card(req.markdown)
    except qwen.QwenError as exc:
        raise HTTPException(502, {"kind": exc.kind, "problems": [exc.message]}) from None


@app.post("/api/validate")
def validate(req: SaveRequest):
    card = cards.normalize_card(req.card)
    problems = cards.validate_card(card, req.markdown)
    warnings = [] if problems else cards.quote_warnings(card, req.markdown)
    return {"problems": problems, "quote_warnings": warnings}


@app.post("/api/guidelines", status_code=201)
def save_guideline(req: SaveRequest):
    try:
        record = store.save_guideline(req.name, req.markdown, req.card)
    except store.SaveError as exc:
        raise HTTPException(422, {"problems": exc.problems}) from None
    return {k: record[k] for k in ("slug", "name", "version", "created_at", "guideline_hash")}


@app.get("/api/guidelines")
def guidelines():
    return store.list_guidelines()


@app.get("/api/guidelines/{slug}/{version}")
def guideline(slug: str, version: int):
    record = store.get_guideline(slug, version)
    if not record:
        raise HTTPException(404, "unknown guideline version")
    return record


UNSPLASH_LIST = SAMPLES / "unsplash.json"
UNSPLASH_CACHE = store.DATA / "cache" / "unsplash"
UNSPLASH_MAX_BYTES = 15 * 1024 * 1024


def unsplash_photos() -> dict[str, dict]:
    if not UNSPLASH_LIST.exists():
        return {}
    return {p["id"]: p for p in json.loads(UNSPLASH_LIST.read_text())["photos"]}


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "alignly-prototype"})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - host is checked by the caller
        data = response.read(UNSPLASH_MAX_BYTES + 1)
    if len(data) > UNSPLASH_MAX_BYTES:
        raise ValueError("image too large")
    return data


async def unsplash_image(photo_id: str) -> tuple[bytes, str]:
    """Bytes of a listed Unsplash example. Downloaded on first use into the gitignored data/ cache, never committed."""
    photo = unsplash_photos().get(photo_id)
    if photo is None or not photo["image_url"].startswith("https://images.unsplash.com/"):
        raise HTTPException(404, "unknown Unsplash example")
    path = UNSPLASH_CACHE / f"{photo_id}.jpg"
    if not path.exists():
        try:
            data = await asyncio.to_thread(_download, photo["image_url"])
        except Exception:  # noqa: BLE001 - network, HTTP and size errors all mean the example cannot be fetched now
            raise HTTPException(502, "could not download this Unsplash example (offline?); pick another photo or upload one") from None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path.read_bytes(), f"unsplash-{photo_id}.jpg"


@app.get("/api/unsplash")
def unsplash_list():
    return list(unsplash_photos().values())


@app.get("/api/unsplash/{photo_id}/image")
async def unsplash_file(photo_id: str):
    await unsplash_image(photo_id)
    return FileResponse(UNSPLASH_CACHE / f"{photo_id}.jpg", media_type="image/jpeg")


@app.get("/api/samples")
def samples():
    return [{"file": p.name, "label": p.stem.replace("_", " ")} for p in sorted((SAMPLES / "photos").glob("*.*"))]


@app.post("/api/analyze")
async def analyze_endpoint(slug: str = Form(...), version: int = Form(...), mode: str = Form("single"),
                           context: str = Form(""), unsplash: str = Form(""),
                           sample: str = Form(""), file: UploadFile | None = File(None)):
    guideline_record = store.get_guideline(slug, version)
    if not guideline_record:
        raise HTTPException(422, "analysis only runs against a saved guideline + card pair; save one first")
    if mode not in ("per_field", "single"):
        raise HTTPException(422, "mode must be per_field or single")
    if len(context) > analyze.MAX_CONTEXT_CHARS:
        raise HTTPException(422, f"context is {len(context)} characters; the limit is {analyze.MAX_CONTEXT_CHARS}")
    if file is not None and file.filename:
        data, name = await file.read(), file.filename
    elif unsplash:
        data, name = await unsplash_image(unsplash)
    elif sample:
        path = SAMPLES / "photos" / Path(sample).name
        if not path.is_file():
            raise HTTPException(404, "unknown sample photo")
        data, name = path.read_bytes(), path.name
    else:
        raise HTTPException(422, "provide an image file or a sample photo")
    try:
        prepared = imageprep.prepare(data, name)
    except imageprep.ImageRejected as exc:
        raise HTTPException(422, str(exc)) from None
    measurements = measure.measure_image(prepared.rgb, prepared.info)
    job = analyze.new_job(guideline_record, mode, analyze.clean_context(context), name,
                          hashlib.sha256(data).hexdigest(), prepared, measurements)
    JOBS[job["id"]] = job

    async def run():
        await analyze.run_job(job, guideline_record, prepared)
        store.save_result(job, prepared.model_jpeg)

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"id": job["id"]}


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    if job_id in JOBS:
        return JOBS[job_id]
    saved = store.get_result(job_id)
    if saved:
        return saved
    raise HTTPException(404, "unknown job")


@app.get("/api/results")
def results():
    return store.list_results()


@app.get("/api/results/{rid}")
def result(rid: str):
    saved = store.get_result(rid)
    if not saved:
        raise HTTPException(404, "unknown result")
    return saved


@app.get("/api/results/{rid}/image")
def result_image(rid: str):
    path = store.result_image_path(rid)
    if not path:
        raise HTTPException(404, "no image for this result")
    return FileResponse(path, media_type="image/jpeg")


app.mount("/samples/photos", StaticFiles(directory=SAMPLES / "photos"), name="sample-photos")
app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
