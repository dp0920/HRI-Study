"""python -m webui [--backend fake|iphone|webcam|reachy] [--camera N] [--sphero SB-XXXX] [--port 8765]

  fake     simulated camera and head, no hardware (default)
  iphone   an iPhone plugged in by USB cable (Continuity Camera, macOS)
  webcam   any webcam by index: --camera N
  reachy   the Reachy Mini (./start_daemon.sh must be running)
"""

import argparse
import sys

import uvicorn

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
    p.add_argument("--results-dir", default=str(PROJECT_ROOT / "results"), metavar="FOLDER",
                   help="where survey answers are saved as CSV; use a Google Drive, OneDrive, iCloud or "
                        "Dropbox folder to have them synced (default: results/ in the project)")
    p.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    p.add_argument("--k", type=float, default=config.CELL_IN_SPHEROS,
                   help=f"cell size in sphero diameters (study: {config.STUDY_CELL_IN_SPHEROS})")
    p.add_argument("--pitch", type=float, default=config.PITCH, help="starting head tilt (Reachy only)")
    args = p.parse_args()

    if args.backend == "reachy":
        if not backends.daemon_running():
            sys.exit("The Reachy daemon is not running. Start it in another tab with ./start_daemon.sh")
        frames, head = backends.make_reachy_backends(PROJECT_ROOT)
    elif args.backend == "iphone":
        frames, head = backends.make_camera_backends("iphone")
    elif args.backend == "webcam":
        if not args.camera.isdigit():
            sys.exit(f"--camera must be a webcam index like 0, not {args.camera!r}")
        frames, head = backends.make_camera_backends(args.camera)
    else:
        frames, head = backends.make_fake_backends()

    log = LogBus()
    state = AppState(frames.size(), head, log, backend=args.backend, pitch=args.pitch, k=args.k)
    sphero = SpheroService(log, name=args.sphero)
    study = Study(state, sphero, SpheroTracker(frames), head, log, out_dir=PROJECT_ROOT)
    results = ResultsStore(args.results_dir, log)
    print(f"Survey answers are saved in {results.dir}")
    app = create_app(state, frames, log, sphero=sphero, out_dir=PROJECT_ROOT, study=study, results=results)
    print(f"Open http://localhost:{args.port}  (Ctrl+C to stop)")
    state.start()
    study.start()
    uvicorn.run(app, port=args.port, log_level="warning")


main()
