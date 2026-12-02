import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

import cv2
from fastapi import Body, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config, marker, survey

STATIC = Path(__file__).parent / "static"
NO_CACHE = {"Cache-Control": "no-cache"}   # always check for a newer file, so a restart never leaves a stale page


class FreshStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(NO_CACHE)
        return response


def draw_maze(frame, segments):
    """The maze walls (frame-pixel segments from AppState.wall_segments) drawn on a copy of frame."""
    out = frame.copy()
    for x1, y1, x2, y2, t in segments:
        cv2.line(out, (round(x1), round(y1)), (round(x2), round(y2)), (0, 255, 0), t, cv2.LINE_AA)
    return out


def create_app(state, frames, log, sphero=None, out_dir=Path("."), fps=config.STREAM_FPS, study=None,
               results=None):
    """results: a results.ResultsStore for the questionnaires (None: no survey panel)."""
    app = FastAPI()
    session = survey.Session()
    app.mount("/static", FreshStaticFiles(directory=STATIC), name="static")
    pages = []  # (event loop, queue of outgoing messages) per open page

    def snapshot():
        return state.to_dict() | {"sphero": sphero.to_dict() if sphero else None,
                                  "study": study.to_dict() if study else None,
                                  "survey": session.to_dict() | {"results": results.to_dict()} if results else None}

    def send_all(msg):
        """Send a message to every page. Safe to call from any thread."""
        for loop, queue in list(pages):
            loop.call_soon_threadsafe(queue.put_nowait, msg)

    def broadcast_state():
        """Send the full state to every page. Safe to call from any thread (the Sphero worker does)."""
        send_all({"type": "state", "state": snapshot()})

    if sphero:
        sphero.on_change = broadcast_state
    if study:
        study.send = send_all            # warnings and the tracked Sphero
        study.on_change = broadcast_state

    def save(path, image):
        path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), image)
        log.emit(f"saved {path.relative_to(out_dir)}")

    def handle(msg):
        """Returns False if the pages need no new state (the stick, sent 10 times a second)."""
        if msg["type"] == "click":
            state.handle_click(float(msg["x"]), float(msg["y"]))
            return
        name = msg["name"]
        if name == "screenshot":
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            save(out_dir / config.SCREENSHOT_DIR / f"maze_{stamp}.png", draw_maze(frames.get_frame(), state.segments))
        elif name == "save_frame":
            save(out_dir / config.SNAPSHOT_PATH, frames.get_frame())
        elif name == "detect_marker":
            state.set_marker(marker.detect(frames.get_frame()))
        elif name.startswith("sphero_"):
            if sphero is None:
                log.emit("The Sphero panel is off", "warn")
            elif name == "sphero_connect":
                sphero.connect(msg.get("toy"))
            elif name == "sphero_disconnect":
                sphero.disconnect()
            elif name == "sphero_test":
                sphero.test_roll()
            elif name == "sphero_aim":
                if study is None or study.running:
                    log.emit("Aim the Sphero before a trial, not during one", "warn")
                else:
                    sphero.aim(study.position)
            else:
                raise ValueError(f"unknown command {name!r}")
        elif name in ("maze", "new_maze") and study is not None and study.running:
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
        return survey.definitions() | {"session": session.to_dict(), "enabled": results is not None,
                                       "last_trial": study.last_trial if study else None}

    @app.post("/api/survey")
    def survey_submit(payload: dict = Body(...)):
        """{part: A|B|C|log, round: practice|1|2|3 (B and log), answers: {question id: value}}"""
        if results is None:
            return JSONResponse({"ok": False, "error": "Surveys are off"}, 400)
        part = payload.get("part")
        if part not in survey.SURVEYS:
            return JSONResponse({"ok": False, "error": f"Unknown part {part!r}"}, 400)
        extra = {"k": config.STUDY_CELL_IN_SPHEROS}
        if state.layout:
            extra["maze"] = f"{state.layout.cols}x{state.layout.rows}"
        last = study.last_trial if study else None
        if part == "log" and last and last.get("participant") == session.participant:
            extra |= {"trial": last["trial"], "trial_end": last["reason"]}
        try:
            row, errors = session.row(part, payload.get("answers") or {}, payload.get("round"), extra)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, 400)
        if errors:
            return JSONResponse({"ok": False, "errors": errors}, 422)
        results.save(part, row)
        broadcast_state()
        return {"ok": True}

    @app.get("/video.mjpg")
    def video(limit: int = 0):
        """Raw camera frames. ?limit=N stops after N frames (used by the tests)."""
        def stream():
            sent = 0
            while not limit or sent < limit:
                jpeg = cv2.imencode(".jpg", frames.get_frame(), [cv2.IMWRITE_JPEG_QUALITY, config.JPEG_QUALITY])[1]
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

        def send_log(record):  # log lines can come from other threads
            loop.call_soon_threadsafe(queue.put_nowait, record)

        log.subscribe(send_log)  # replays recent history, then live lines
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
                    broadcast_state()  # send the full state after every change
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            pages.remove((loop, queue))
            log.unsubscribe(send_log)

    return app
