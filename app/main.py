"""FastAPI app: static UI, WebSocket /ws/transcribe, export and review APIs.

Run: python -m app.main   (serves http://localhost:8000; LCK_PORT overrides the port)
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import export
from app.asr.engine import ROOT, AsrEngine, load_config, load_glossary_prompt
from app.asr.streaming import make_transcriber

SESSIONS = ROOT / "sessions"
SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LANGS = {"id", "en", "auto"}
PORT = int(os.environ.get("LCK_PORT", "8000"))
state: dict = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the ASR engine once at startup and print the detected device/model."""
    eng = AsrEngine()  # falls back to CPU by itself (with a warning) when CUDA is unusable
    state["engine"] = eng
    cfg = load_config()
    state["glossary"] = load_glossary_prompt() if cfg.get("use_glossary_prompt") else None
    print("ASR engine:", eng.info)
    print(f"Ready. Open http://localhost:{PORT} in Chrome or Edge (Ctrl+C to stop)")
    yield


app = FastAPI(lifespan=lifespan)


class Word(BaseModel):
    """One confirmed word sent back by the browser for export and review."""
    start: float
    end: float
    text: str


class ExportReq(BaseModel):
    """Request body of the export and review endpoints."""
    words: list[Word] = Field(max_length=500_000)
    timestamps: bool = False


@app.get("/api/info")
def info():
    """Device/model info shown in the UI footer, plus the default speech language."""
    i = state["engine"].info
    return {"device": i.device, "compute_type": i.compute_type, "model": i.model_size,
            "load_seconds": round(i.load_seconds, 2), "language": load_config()["language"]}


@app.post("/api/segments")
def segments(req: ExportReq):
    """Group words into timestamped lines for the review mode."""
    return {"segments": export.group_words([w.model_dump() for w in req.words])}


@app.post("/api/export/{fmt}")
def do_export(fmt: str, req: ExportReq):
    """Download the transcript as txt, srt or docx."""
    words = [w.model_dump() for w in req.words]
    if fmt == "txt":
        return Response(export.to_txt(words, req.timestamps), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="transkrip.txt"'})
    if fmt == "srt":
        return Response(export.to_srt(words), media_type="application/x-subrip; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="transkrip.srt"'})
    if fmt == "docx":
        return Response(export.to_docx(words, req.timestamps),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": 'attachment; filename="transkrip.docx"'})
    return JSONResponse({"error": "unknown format"}, 400)


@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket, sid: str = "", t0: float = 0.0, language: str = "auto"):
    """Binary Int16 16 kHz PCM in; JSON status/update/error out. Send the text "stop" to finish."""
    # Browsers do not apply same-origin policy to WebSockets: refuse pages from other sites
    # (and DNS-rebinding hosts) so a random website cannot drive the local ASR.
    origin = ws.headers.get("origin")
    if origin and urlparse(origin).hostname not in {"localhost", "127.0.0.1", "::1"}:
        await ws.close(code=1008)
        return
    await ws.accept()
    if not SID_RE.match(sid) or language not in LANGS or not (0 <= t0 < 1e6):
        await ws.close(code=1008)
        return
    eng: AsrEngine = state["engine"]
    tr = make_transcriber(eng, language, state["glossary"], start_time=t0)
    SESSIONS.mkdir(exist_ok=True)
    stop = asyncio.Event()

    async def send(obj: dict) -> None:
        try:
            await ws.send_json(obj)
        except Exception:
            pass  # client gone; transcript is still autosaved below

    async def worker() -> None:
        while True:
            final = stop.is_set()
            if final or tr.ready():
                await send({"type": "status", "value": "processing"})
                try:
                    u = await asyncio.to_thread(tr.step, final)
                except Exception as e:
                    await send({"type": "error", "message": f"ASR error: {e}"})
                    return
                if u and u.confirmed:
                    with open(SESSIONS / f"{sid}.jsonl", "a", encoding="utf-8") as f:  # autosave
                        for w in u.confirmed:
                            f.write(json.dumps({"start": w.start, "end": w.end, "text": w.text},
                                               ensure_ascii=False) + "\n")
                if u:
                    lat = (sum(u.latencies) / len(u.latencies)) if u.latencies else u.partial_latency
                    await send({"type": "update", "latency": lat, "decode_s": u.decode_s,
                                "confirmed": [{"start": w.start, "end": w.end, "text": w.text}
                                              for w in u.confirmed],
                                "partial": u.partial_text})
                await send({"type": "status", "value": "listening"})
                if final:
                    return
            else:
                await asyncio.sleep(0.05)

    await send({"type": "ready", **info()})
    task = asyncio.create_task(worker())
    try:
        while not task.done():
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes"):
                raw = msg["bytes"][: len(msg["bytes"]) // 2 * 2]  # int16 needs an even byte count
                tr.feed(np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0)
            elif msg.get("text") == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        stop.set()  # flush remaining words, even after an abrupt disconnect
        await task
        await send({"type": "done"})
        try:
            await ws.close()
        except Exception:
            pass


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    print("Loading the ASR model (the first run downloads it and can take a minute). Do not open the page before the 'Ready' line.")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
