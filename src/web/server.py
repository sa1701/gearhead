"""GEARHEAD web app (Step 5): FastAPI backend + car-dashboard UI.

Run from the project root:  python run_app.py
Then open http://127.0.0.1:8000
"""
from __future__ import annotations

import random
import uuid
from dataclasses import asdict
from pathlib import Path
from threading import Lock

import sentry_sdk
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..brain.interview import DiagnosisSession
from ..car import explain as car_explain, intake
from ..car.knowledge import CAUSES
from ..car.link import RoadTest
from ..car.session import Result, diagnose as diagnose_car
from ..car.simulator import DEMO_FAULTS, Fault, SimulatedCar
from ..config import NotSetUp, settings
from ..library.images import illustrate
from ..library.search import has_manual
from ..sound import analysis as sound_analysis
from ..sound.diagnosis import diagnose as diagnose_sound
from ..sound.explain import with_explanation

if settings.sentry_dsn:
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        send_default_pii=False,
        max_request_body_size="never",     # the body is what the person typed
        include_local_variables=False,     # so are many of the variables
        traces_sample_rate=1.0,
    )

app = FastAPI(title="GEARHEAD")

STATIC = Path(__file__).parent / "static"
SESSIONS: dict[str, DiagnosisSession] = {}     # oldest first
SESSIONS_LOCK = Lock()     # requests run in several threads
MAX_SESSIONS = 200
MAX_TEXT = 2000        # characters in one question or answer

# Ensure the rendered-image folder exists before we mount it as static.
settings.images_dir.mkdir(parents=True, exist_ok=True)

CARS = [{"id": "nissan-patrol-y61", "name": "Nissan Patrol Y61 (GU) 1997–2010"}]


@app.exception_handler(NotSetUp)
def not_set_up(request: Request, error: NotSetUp):
    """The page shows `detail`, so the person learns what to install instead of seeing a server error."""
    return JSONResponse({"detail": str(error)}, status_code=503)


class StartReq(BaseModel):
    problem: str = Field(max_length=MAX_TEXT)
    car: str = "nissan-patrol-y61"


class AnswerReq(BaseModel):
    session_id: str
    answer: str = Field(max_length=MAX_TEXT)


class SessionReq(BaseModel):
    session_id: str


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/viewer")
def viewer():
    """Standalone 3D part viewer, e.g. /viewer?part=cv-joint (also opens from a diagnosis)."""
    return FileResponse(STATIC / "viewer.html")


class CarReq(BaseModel):
    fault: str = "random"
    seed: int | None = None
    symptoms: list[str] = []     # from /api/car/hear; they only change the order of the checks


class ComplaintReq(BaseModel):
    complaint: str = Field(max_length=500)


@app.get("/car")
def car_page():
    """Watch GEARHEAD find a hidden fault on a simulated car."""
    return FileResponse(STATIC / "car.html")


@app.get("/api/car/faults")
def car_faults():
    return [{"id": name, "name": label} for name, label in DEMO_FAULTS.items()]


@app.post("/api/car/hear")
def car_hear(req: ComplaintReq):
    """Sort the owner's words into symptoms. `understood` is false when the local model is off."""
    if not req.complaint.strip():
        raise HTTPException(400, "Describe the problem first.")
    heard = intake.hear(req.complaint.strip())
    if heard is None:
        return {"understood": False, "about_cooling": True, "symptoms": []}
    return {"understood": True, "about_cooling": heard.about_cooling,
            "symptoms": [{"id": s, "label": intake.SYMPTOMS[s].label} for s in heard.symptoms]}


def _run_car(req: CarReq, seed: int) -> tuple[Result, str, RoadTest]:
    """The same request and seed always give the same car and the same diagnosis."""
    if req.fault != "random" and req.fault not in DEMO_FAULTS:
        raise HTTPException(400, "Pick a fault from the list.")
    if any(s not in intake.SYMPTOMS for s in req.symptoms):
        raise HTTPException(400, "That symptom is not on the list.")
    rng = random.Random(seed)
    name = rng.choice(list(DEMO_FAULTS)) if req.fault == "random" else req.fault
    car = SimulatedCar([] if name == "none" else [Fault(name, rng.uniform(0.9, 1))], seed)
    first_drive = car.road_test()
    return diagnose_car(car, choose=intake.chooser(req.symptoms)), name, first_drive


@app.post("/api/car/diagnose")
def car_diagnose(req: CarReq):
    """Hide a fault in a simulated car, diagnose it, and only then reveal what it was."""
    seed = random.randrange(10**9) if req.seed is None else req.seed
    result, name, first_drive = _run_car(req, seed)
    return {**asdict(result), "hidden_fault": DEMO_FAULTS[name], "hidden_id": name, "seed": seed, "simulated": True,
            "first_drive": asdict(first_drive),
            "causes": {cause: known.label for cause, known in CAUSES.items()}}


@app.post("/api/car/explain")
def car_explain_run(req: CarReq):
    """A plain-English summary of a run from /api/car/diagnose, found again by its seed. May be null."""
    if req.seed is None:
        raise HTTPException(400, "Send the seed of the run to explain.")
    return {"explanation": car_explain.explanation(_run_car(req, req.seed)[0])}


@app.get("/api/cars")
def cars():
    return CARS


@app.get("/api/status")
def status():
    """Which brain is loaded — the UI shows this as the 'engine' badge."""
    provider = settings.resolved_provider()
    model = settings.ollama_model if provider == "ollama" else settings.model
    return {"provider": provider, "model": model, "local": provider == "ollama"}


@app.post("/api/start")
def start(req: StartReq):
    if not req.problem.strip():
        raise HTTPException(400, "Describe the problem first.")
    if not has_manual(req.car):
        raise NotSetUp(f"No service manual is loaded for this car yet. Put its PDFs in manuals/{req.car} and run "
                       "`python ingest_manuals.py`. The fault hunt at /car works without one.")
    session = DiagnosisSession(req.problem.strip(), car=req.car)
    sid = uuid.uuid4().hex
    with SESSIONS_LOCK:
        SESSIONS[sid] = session
        while len(SESSIONS) > MAX_SESSIONS:
            SESSIONS.pop(next(iter(SESSIONS)))
    step = session.start()
    step["session_id"] = sid
    step["sections"] = len(session.sources())  # for the SOURCES mini-readout
    return step


@app.post("/api/answer")
def answer(req: AnswerReq):
    session = SESSIONS.get(req.session_id)
    if session is None:
        raise HTTPException(404, "This chat is no longer open. Reload the page to start a new one.")
    if session.done:
        raise HTTPException(409, "This diagnosis is finished. Reload the page to start a new one.")
    return session.answer(req.answer.strip())


async def _read_audio(request: Request) -> bytes:
    """The uploaded file is the raw request body (so no multipart library is needed).
    Reads at most MAX_BYTES, and refuses an oversized upload before reading it all."""
    limit = sound_analysis.MAX_BYTES
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"That file is too large (limit {limit // (1024 * 1024)} MB).")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"That file is too large (limit {limit // (1024 * 1024)} MB).")
    if not data:
        raise HTTPException(400, "No audio was sent.")
    return bytes(data)


def _analyze_upload(data: bytes, filename: str) -> dict:
    try:
        return sound_analysis.analyze(data, label=(filename or "recording").strip()[:80] or "recording")
    except sound_analysis.UnsupportedFormat as e:
        raise HTTPException(415, str(e))
    except sound_analysis.AudioError as e:
        raise HTTPException(400, str(e))


@app.post("/api/audio/analyze")
async def audio_analyze(request: Request, filename: str = "recording.wav"):
    """POST the WAV bytes as the body. Returns the recording object the 3D viewer plays."""
    rec = _analyze_upload(await _read_audio(request), filename)
    rec.pop("strength"); rec.pop("silent")
    return rec


@app.post("/api/audio/diagnose")
async def audio_diagnose(request: Request, filename: str = "recording.wav"):
    """Same upload, plus a rule-based guess from the clicks (a heuristic, not a trained model).
    If local Ollama is running, it adds a plain-English `explanation`; the verdict never changes."""
    rec = _analyze_upload(await _read_audio(request), filename)
    verdict = diagnose_sound(rec["clicks"], rec.pop("strength"), rec["duration"], rec.pop("silent"))
    return {"recording": rec, "diagnosis": await run_in_threadpool(with_explanation, verdict)}


@app.post("/api/illustrate")
def illustrate_endpoint(req: SessionReq):
    session = SESSIONS.get(req.session_id)
    if session is None:
        raise HTTPException(404, "Session not found.")
    if not session.hits:  # the brain declined, so there is no manual page to show
        return {"images": [], "captions": ""}
    res = illustrate(session.problem, session.hits, subdir=session.car, max_images=2)
    return {
        "images": [f"/page_images/{Path(p).name}" for p in res["images"]],
        "captions": res["captions"],
    }


app.mount("/page_images", StaticFiles(directory=str(settings.images_dir)), name="page_images")
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
