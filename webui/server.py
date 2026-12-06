import asyncio
import json
import time
from pathlib import Path

import cv2
import numpy as np
from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config, survey

STATIC = Path(__file__).parent / "static"
NO_CACHE = {"Cache-Control": "no-cache"}   # so a restart never leaves a stale page


class FreshStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response


def create_app(state, frames, log, sphero=None, out_dir=Path("."), fps=config.STREAM_FPS, study=None,
               results=None):
    app = FastAPI()
    session = survey.Session()
    app.mount("/static", FreshStaticFiles(directory=STATIC), name="static")
    pages = []  # (event loop, queue of outgoing messages) per open page

    def snapshot():
        return state.to_dict() | {"sphero": sphero.to_dict() if sphero else None,
                                  "study": study.to_dict() if study else None,
                                  "survey": session.to_dict() | {"results": results.to_dict()} if results else None}

    def send_all(msg):
        """Send a message to every page, from any thread."""
        for loop, queue in list(pages):
            loop.call_soon_threadsafe(queue.put_nowait, msg)

    def broadcast_state():
        """Send the full state to every page, from any thread."""
        send_all({"type": "state", "state": snapshot()})

    if sphero:
        sphero.on_change = broadcast_state
    if study:
        study.send = send_all
        study.on_change = broadcast_state

    def handle(msg):
        """Run one command from a page. Returns False if the pages need no new state."""
        name = msg["name"]
        if name == "save_frame":
            cv2.imwrite(str(out_dir / config.SNAPSHOT_PATH), frames.get_frame())
            log.emit(f"saved {config.SNAPSHOT_PATH}")
        elif name.startswith("sphero_"):
            if sphero is None:
                log.emit("The Sphero panel is off", "warn")
            elif name == "sphero_connect":
                sphero.connect(msg.get("toy"))
            elif name == "sphero_disconnect":
                sphero.disconnect()
            elif name == "sphero_aim":
                if study is None or study.running:
                    log.emit("Aim the Sphero before a trial, not during one", "warn")
                else:
                    sphero.aim(study.position)
            else:
                raise ValueError(f"unknown command {name!r}")
        elif name == "maze" and study is not None and study.running:
            log.emit("A trial is running: change the maze after it ends", "warn")
        elif study is not None and name in study.COMMANDS:
            return study.handle(name, msg)
        elif name == "session_start":
            try:
                session.start(msg.get("participant"), msg.get("order"))
            except ValueError as exc:
                log.emit(str(exc), "warn")
                return
            log.emit(f"Session: {session.participant}, order {session.order} "
                     f"({' → '.join(survey.ORDERS[session.order])})")
        else:
            state.handle_command(name, msg)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers=NO_CACHE)

    @app.get("/survey")
    def survey_page():
        return FileResponse(STATIC / "survey.html", headers=NO_CACHE)

    @app.get("/api/survey")
    def survey_info():
        return survey.definitions() | {"session": session.to_dict()}

    @app.post("/api/survey")
    def survey_submit(payload: dict = Body(...)):
        """Save one form."""
        if results is None:
            return JSONResponse({"ok": False, "error": "Surveys are off"}, 400)
        part = payload.get("part")
        if part not in survey.SURVEYS:
            return JSONResponse({"ok": False, "error": f"Unknown part {part!r}"}, 400)
        try:
            row, errors = session.row(part, payload.get("answers") or {}, payload.get("round"))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, 400)
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, 422)
        results.save(part, row)
        broadcast_state()
        return {"ok": True}

    tone = np.array([(i / 255.0) ** (1.0 / config.STREAM_GAMMA) * 255 for i in range(256)])
    tone = np.clip(128 + config.STREAM_CONTRAST * (tone - 128), 0, 255).astype(np.uint8)

    def look(frame):
        """Brightness, contrast and color strength for the page; the tracker sees the raw frame."""
        frame = cv2.LUT(frame, tone)
        gray = cv2.cvtColor(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        return cv2.addWeighted(frame, config.STREAM_SATURATION, gray, 1 - config.STREAM_SATURATION, 0)

    @app.get("/video.mjpg")
    def video(limit: int = 0):
        """The camera as MJPEG."""
        def stream():
            sent = 0
            while not limit or sent < limit:
                jpeg = cv2.imencode(".jpg", look(frames.get_frame()), [cv2.IMWRITE_JPEG_QUALITY, config.JPEG_QUALITY])[1]
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
                sent += 1
                time.sleep(1 / fps)
        return StreamingResponse(stream(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()
        queue.put_nowait({"type": "state", "state": snapshot()})

        def send_log(record):
            loop.call_soon_threadsafe(queue.put_nowait, record)

        log.subscribe(send_log)
        pages.append((loop, queue))

        async def send_loop():
            while True:
                await socket.send_json(await queue.get())

        sender = asyncio.create_task(send_loop())
        try:
            while True:
                msg = await socket.receive_text()
                changed = True
                try:
                    changed = handle(json.loads(msg)) is not False
                except Exception as exc:
                    log.emit(f"bad message {msg}: {exc}", "error")
                if changed:
                    broadcast_state()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            pages.remove((loop, queue))
            log.unsubscribe(send_log)

    return app
