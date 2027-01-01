"""Loopback-only FastAPI host. One local room, no remote account or movie playback."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
import json
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from stream_model import Conflict, RATES, SECONDS, WAVES, open_studio

ROOT = Path(__file__).resolve().parents[1]
ORIGINS = [
    f"http://{host}:{port}"
    for host in ("127.0.0.1", "localhost")
    for port in (8796, 8802, 8803, 8804)
]


@asynccontextmanager
async def start(app):
    app.state.studio = open_studio()

    async def drive():
        while True:
            await asyncio.sleep(0.25)
            try:
                await asyncio.to_thread(app.state.studio.tick)
            except Exception:
                logging.exception("Release clock unavailable")
                await asyncio.sleep(2)

    task = asyncio.create_task(drive())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=start, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["content-type"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local(request: Request, call_next):
    if request.headers.get("origin") not in [None, *ORIGINS]:
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "Open the local portfolio."}, status_code=403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return response


class Command(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    viewer: str = Field(pattern=r"^[1-9][0-9]{0,2}$")
    rev: int = Field(ge=0)
    op: str = Field(max_length=14)
    value: int | str | None = None
    stars: int | None = None


@app.get("/api/stream")
def view(viewer: str = "1"):
    try:
        studio = app.state.studio
        return dict(**studio.read(viewer), films=list(studio.models.films.values()))
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/stream")
def update(command: Command, request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Send JSON.")
    try:
        return app.state.studio.change(**command.model_dump())
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/stream/events")
async def events():
    async def revisions():
        # Send only a change notification. The browser reads its own selected profile.
        last = None
        with app.state.studio.connect() as db:
            while True:
                rev, mode, started = (
                    db.execute("""SELECT rev,json_extract(state,'$.trial.mode'),
                       json_extract(state,'$.trial.started') FROM room WHERE id=1""").fetchone()
                )
                step = (
                    min(WAVES, int((time.time() - started) / SECONDS))
                    if mode in RATES
                    else 0
                )
                key = (rev, step)
                if key != last:
                    yield f"data: {json.dumps(key)}\n\n"
                    last = key
                await asyncio.sleep(0.35)

    return StreamingResponse(revisions(), media_type="text/event-stream")


@app.get("/")
def home():
    return RedirectResponse("/demo/stream.html")


@app.get("/{path:path}")
def page(path: str):
    asset = (ROOT / path).resolve()
    if (
        ROOT not in asset.parents
        or asset.suffix not in {".html", ".css", ".js", ".svg", ".mp3"}
        or not asset.is_file()
    ):
        raise HTTPException(404)
    return FileResponse(asset)
