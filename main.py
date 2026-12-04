"""Serveur DocAgent. Aucun document n'est enregistré : l'état reste dans le navigateur."""
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

import agents, documents, llm
from samples import SAMPLES

STATIC = Path(__file__).resolve().parent
MAX_BYTES = 5 * 1024 * 1024
app = FastAPI(title="DocAgent")
hits: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def protect(request: Request, call_next):
    """Limite de débit (protège le quota de la clé) et taille maximale des requêtes."""
    if request.method == "POST":
        if int(request.headers.get("content-length") or 0) > MAX_BYTES + 10_000:
            return JSONResponse({"detail": "Requête trop volumineuse (5 Mo maximum)."}, 413)
        who = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[-1]
        queue, now = hits[who], time.monotonic()
        while queue and now - queue[0] > 60:
            queue.popleft()
        if len(queue) >= 30:
            return JSONResponse({"detail": "Trop de requêtes, patientez une minute."}, 429)
        queue.append(now)
    return await call_next(request)


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=documents.MAX_CHARS)


class ChatIn(TextIn):
    message: str = Field(min_length=1, max_length=500)
    selection: str = Field(default="", max_length=documents.MAX_CHARS)


class ExportIn(TextIn):
    format: str
    report: dict | None = None
    issues: list = []


# Le musée (GitHub Pages) peut appeler ce serveur
app.add_middleware(CORSMiddleware, allow_origins=["https://ghassen-stack.github.io"],
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.post("/api/indices")
async def indices(body: TextIn):
    return await agents.indices(body.text[:3000])


@app.get("/api/status")
def status():
    return {"llm": llm.available(), "model": llm.model() if llm.available() else None}


@app.get("/api/samples")
def samples():
    return SAMPLES


@app.post("/api/import")
async def import_file(file: UploadFile = File(...)):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Fichier limité à 5 Mo.")
    try:
        text = documents.extract(file.filename or "", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception:
        raise HTTPException(400, "Fichier illisible ou endommagé.")
    return {"text": text[:documents.MAX_CHARS], "truncated": len(text) > documents.MAX_CHARS}


@app.post("/api/analyze")
async def analyze(body: TextIn):
    return await agents.analyze_pipeline(body.text)


@app.post("/api/chat")
async def chat(body: ChatIn):
    selection = body.selection if body.selection in body.text else ""
    return await agents.orchestrate(body.text, body.message, selection)


@app.post("/api/export")
def export(body: ExportIn):
    try:
        data, media = documents.export(body.format, body.text, body.report, body.issues)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return Response(data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="docagent.{body.format}"'})


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


# Seuls ces deux fichiers sont publics : le code du serveur ne l'est pas
@app.get("/static/{name}")
def asset(name: str):
    if name not in ("app.js", "style.css"):
        raise HTTPException(404, "Introuvable")
    return FileResponse(STATIC / name)
