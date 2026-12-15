"""FastAPI backend: one job queue shared by the Streamlit app and the comparison dashboard.

Run:  uvicorn api:app --host 0.0.0.0 --port 8000
Dashboard: http://localhost:8000/dashboard/        API docs: http://localhost:8000/docs
"""
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import config
from core import asr, pipeline, summarise

app = FastAPI(title="Hinglish tutorial summariser", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/dashboard", StaticFiles(directory=str(config.ROOT / "dashboard"), html=True), name="dashboard")


@app.on_event("startup")
def _start():
    pipeline.start_worker(resume=True)


@app.get("/")
def root():
    return RedirectResponse("/dashboard/")


@app.get("/api/info")
def info():
    models = {}
    for k, m in config.MODELS.items():
        ok, why = asr.model_available(k)
        models[k] = {"label": m["label"], "params": m["params"], "colour": m["colour"], "available": ok, "why": why}
    return {"device": config.DEVICE, "fake": config.FAKE, "summariser": config.SUMMARISER,
            "summariser_label": summarise.backend_label(), "models": models, "screen_modes": pipeline.SCREEN_MODES}


@app.post("/api/jobs")
async def create(file: UploadFile = File(...), models: str = Form("whisper-small,ours,large-v3,trelis"),
                 ocr: bool = Form(True), screen_mode: str = Form("auto"), reference: str = Form("")):
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty file")
    try:
        job_id = pipeline.create_job(file.filename, data, [m.strip() for m in models.split(",") if m.strip()],
                                     ocr_on=ocr, screen_mode=screen_mode, reference=reference)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.enqueue(job_id)
    return {"id": job_id}


@app.get("/api/jobs")
def jobs():
    return pipeline.list_jobs()


def _need(job_id):
    d = pipeline.job_dir(job_id)
    if not (d / "meta.json").exists() or "/" in job_id or ".." in job_id:
        raise HTTPException(404, "No such job")
    return d


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    d = _need(job_id)
    st = pipeline.read_json(d / "status.json", {})
    st["queue_position"] = pipeline.queue_position(job_id)
    return {"meta": pipeline.read_json(d / "meta.json"), "status": st, "result": pipeline.read_json(d / "result.json")}


@app.delete("/api/jobs/{job_id}")
def delete(job_id: str):
    _need(job_id)
    pipeline.delete_job(job_id)
    return {"deleted": job_id}


FILES = {"zip": "results.zip", "audio": "audio.wav"}


@app.get("/api/jobs/{job_id}/file/{name}")
def file(job_id: str, name: str):
    d = _need(job_id)
    if name in FILES:
        p = d / FILES[name]
    elif name == "input":
        p = next(d.glob("input.*"), None)
    else:
        p = d / "exports" / Path(name).name
    if not p or not p.exists():
        raise HTTPException(404, "File not ready")
    return FileResponse(p, filename=f"{job_id}_{p.name}")
