"""Prototype web server: guideline -> answer card, and photo analysis against a saved card.

Run from this folder:  uvicorn app:app --port 8000   (see README.md)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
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
    return {"model": qwen.MODEL, "qwen_configured": qwen.configured(), "card_meta_version": cards.CARD_VERSION}


@app.get("/api/meta-schema")
def meta_schema():
    return cards.CARD_SCHEMA


@app.get("/api/sample-guideline")
def sample_guideline():
    return {"name": "Capital One photography (demo)", "markdown": (SAMPLES / "guideline.md").read_text()}


@app.get("/api/sample-card")
def sample_card():
    """A card compiled earlier for samples/guideline.md, so the demo can continue if the model is slow."""
    path = SAMPLES / "sample-card.json"
    if not path.exists():
        raise HTTPException(404, "no precompiled sample card")
    return JSONResponse(json.loads(path.read_text()))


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
    problems = cards.validate_card(req.card, req.markdown)
    warnings = [] if problems else cards.quote_warnings(req.card, req.markdown)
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


@app.get("/api/samples")
def samples():
    return [{"file": p.name, "label": p.stem.replace("_", " ")} for p in sorted((SAMPLES / "photos").glob("*.*"))]


@app.post("/api/analyze")
async def analyze_endpoint(slug: str = Form(...), version: int = Form(...), mode: str = Form("per_field"),
                           include_measurements: bool = Form(False), photo_type: str = Form(""),
                           sample: str = Form(""), file: UploadFile | None = File(None)):
    guideline_record = store.get_guideline(slug, version)
    if not guideline_record:
        raise HTTPException(422, "analysis only runs against a saved guideline + card pair; save one first")
    if mode not in ("per_field", "single"):
        raise HTTPException(422, "mode must be per_field or single")
    if photo_type and photo_type not in cards.PHOTO_TYPES:
        raise HTTPException(422, "unknown photo type")
    if file is not None and file.filename:
        data, name = await file.read(), file.filename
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
    job = analyze.new_job(guideline_record, mode, photo_type or None, include_measurements, name,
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
