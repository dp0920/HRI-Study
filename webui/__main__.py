"""python -m webui --backend fake|iphone|webcam|reachy [--camera N] [--sphero SB-XXXX]. Default: fake (no hardware)."""

import argparse
import signal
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
    p.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    p.add_argument("--maze", type=int, default=None, help="which maze of the bank to start with (default: the first)")
    p.add_argument("--pitch", type=float, default=config.PITCH, help="starting head tilt (Reachy only)")
    args = p.parse_args()

    for sig in (signal.SIGTERM, signal.SIGHUP):    # still clean up when killed
        signal.signal(sig, lambda *_: sys.exit(1))
    match args.backend:
        case "reachy":
            if not backends.daemon_running():
                sys.exit("The Reachy daemon is not running. Start it in another tab with ./start_daemon.sh")
            frames, head = backends.make_reachy_backends()
        case "iphone":
            frames, head = backends.make_camera_backends("iphone")
        case "webcam":
            if not args.camera.isdigit():
                sys.exit(f"--camera must be a webcam index like 0, not {args.camera!r}")
            frames, head = backends.make_camera_backends(args.camera)
        case _:
            frames, head = backends.make_fake_backends()

    log = LogBus()
    state = AppState(frames.size(), head, log, pitch=args.pitch, maze_id=args.maze,
                     focal_px=getattr(frames, "focal_px", None))
    sphero = SpheroService(log, name=args.sphero)
    speaker = backends.make_speaker(head)
    study = Study(state, sphero, SpheroTracker(frames), log, out_dir=PROJECT_ROOT, speaker=speaker)
    results = ResultsStore(PROJECT_ROOT / "results", log)
    print(f"Survey answers are saved in {results.dir}")
    app = create_app(state, frames, log, sphero=sphero, out_dir=PROJECT_ROOT, study=study, results=results)
    print(f"Open http://localhost:{args.port}  (Ctrl+C to stop)")
    state.start()
    study.start()
    try:
        # an open tab must not hold up Ctrl+C
        uvicorn.run(app, port=args.port, log_level="warning", timeout_graceful_shutdown=2)
    finally:
        sphero.close()
        if speaker is not None:
            speaker.close()


main()
