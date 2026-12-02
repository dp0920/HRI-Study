"""python -m webui [--backend fake|iphone|webcam|reachy] [--camera N] [--sphero SB-XXXX] [--port 8765]

  fake     simulated camera and head, no hardware (default)
  iphone   an iPhone plugged in by USB cable (Continuity Camera, macOS)
  webcam   any webcam by index: --camera N
  reachy   the Reachy Mini; its daemon is started for you (./start_daemon.sh) and stopped when you quit
"""

import argparse
import contextlib
import signal
import sys

import uvicorn

from daemon import ReachyDaemon      # src/reachy/daemon.py

from . import PROJECT_ROOT, backends, config
from .log import LogBus
from .results import ResultsStore
from .server import create_app
from .sphero import SpheroService
from .state import AppState
from .study import Study
from .tracker import SpheroTracker


def main():
    p = argparse.ArgumentParser(prog="python -m webui")
    p.add_argument("--backend", choices=("fake", "iphone", "webcam", "reachy"), default="fake")
    p.add_argument("--camera", default="0", help="webcam index for --backend webcam")
    p.add_argument("--sphero", metavar="NAME", help="the BOLT's Bluetooth name, e.g. SB-69F1 "
                   "(can also be typed in the page)")
    p.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    p.add_argument("--maze", type=int, default=None, help="which maze of the bank to start with (default: the first)")
    p.add_argument("--pitch", type=float, default=config.PITCH, help="starting head tilt (Reachy only)")
    args = p.parse_args()

    for sig in (signal.SIGTERM, signal.SIGHUP):    # kill, or the terminal window closing: still clean up
        signal.signal(sig, lambda *_: sys.exit(1))
    reachy = ReachyDaemon() if args.backend == "reachy" else contextlib.nullcontext()
    with reachy:                                   # starts the daemon and wakes the robot; on exit sleeps and stops it
        if args.backend == "reachy":
            frames, head = backends.make_reachy_backends()
        elif args.backend == "iphone":
            frames, head = backends.make_camera_backends("iphone")
        elif args.backend == "webcam":
            if not args.camera.isdigit():
                sys.exit(f"--camera must be a webcam index like 0, not {args.camera!r}")
            frames, head = backends.make_camera_backends(args.camera)
        else:
            frames, head = backends.make_fake_backends()

        log = LogBus()
        if args.backend == "reachy":
            reachy.watch(log.emit)                 # says so if the daemon loses the robot
        if hasattr(head, "warn"):
            head.warn = lambda message: log.emit(message, "warn")
        state = AppState(frames.size(), head, log, backend=args.backend, pitch=args.pitch, maze_id=args.maze)
        sphero = SpheroService(log, name=args.sphero)
        study = Study(state, sphero, SpheroTracker(frames), head, log, out_dir=PROJECT_ROOT)
        results = ResultsStore(PROJECT_ROOT / "results", log)
        print(f"Survey answers are saved in {results.dir}")
        app = create_app(state, frames, log, sphero=sphero, out_dir=PROJECT_ROOT, study=study, results=results)
        print(f"Open http://localhost:{args.port}  (Ctrl+C to stop)")
        state.start()
        study.start()
        try:
            # an open browser tab must not hold up Ctrl+C
            uvicorn.run(app, port=args.port, log_level="warning", timeout_graceful_shutdown=2)
        finally:
            sphero.close()      # otherwise a late Bluetooth notification aborts Python on the way out


main()
