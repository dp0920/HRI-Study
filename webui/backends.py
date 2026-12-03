import threading
import time
import urllib.request
from typing import Protocol

import cv2
import numpy as np

from . import config


class FrameSource(Protocol):
    def size(self) -> tuple: ...           # (width, height)
    def get_frame(self) -> np.ndarray: ...  # BGR uint8, H x W x 3


class HeadDriver(Protocol):
    """A camera mount the program can tilt (the Reachy's head). Phones and webcams have none:
    their backends return head=None and the camera is aimed by hand."""
    def set_pitch(self, degrees: float) -> None: ...
    def get_pitch(self) -> float: ...


# fakes (no hardware)

class FakeHeadDriver:
    def __init__(self, pitch=0.0):
        self.pitch = pitch
        self.calls = []  # every pitch sent, for tests

    def set_pitch(self, degrees):
        self.calls.append(degrees)
        self.pitch = degrees

    def get_pitch(self):
        return self.pitch

    def wiggle_antennas(self):
        self.calls.append("wiggle")


class FakeFrameSource:
    """A grey floor seen at an angle, with a dark 123 mm square (the marker) to calibrate on, and a sphero
    standing on the entrance of the first bank maze. The geometry is a real camera's: 610 mm up, looking
    down 26 degrees, focal length 1000 px, with the square 900 mm out."""

    # corners of the drawn square as fractions of the frame, in calibration click order:
    # near-left, near-right, far-right, far-left
    RECT = ((0.471739, 0.602849), (0.528261, 0.602849), (0.52575, 0.553574), (0.47425, 0.553574))
    SPHERO = (0.392864, 0.316481)         # the entrance cell of a maze lying 80 mm beyond the square

    def __init__(self, width=1920, height=1080, head=None):
        self.w, self.h, self.head = width, height, head
        noise = np.random.default_rng(0).normal(200, 6, (height, width, 1))
        self.table = np.repeat(noise.clip(0, 255).astype(np.uint8), 3, axis=2)
        cv2.polylines(self.table, [np.int32(self.rect_corners())], True, (60, 60, 60), 3, cv2.LINE_AA)
        self.count = 0

    def rect_corners(self):
        """The rectangle's corners in frame pixels, in calibration click order."""
        return [(x * self.w, y * self.h) for x, y in self.RECT]

    def sphero_center(self):
        """Where the fake sphero's centre is drawn, in frame pixels (shifted by the head pitch)."""
        shift = int((self.head.get_pitch() - config.PITCH) * 12) if self.head else 0
        return int(self.w * self.SPHERO[0]), int(self.h * self.SPHERO[1]) - shift

    def size(self):
        return self.w, self.h

    def get_frame(self):
        self.count += 1
        frame = self.table.copy()
        cv2.circle(frame, self.sphero_center(), self.h // 36, (70, 70, 75), -1, cv2.LINE_AA)
        cv2.circle(frame, self.sphero_center(), self.h // 90, (255, 0, 255), -1, cv2.LINE_AA)   # its light
        cv2.putText(frame, f"FAKE frame {self.count}", (20, self.h - 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (90, 90, 90), 2)
        return frame


def make_fake_backends(width=1920, height=1080):
    head = FakeHeadDriver(config.PITCH)
    return FakeFrameSource(width, height, head), head


# an iPhone (Continuity Camera) or any webcam, through the shared camera classes

class CameraFrameSource:
    """Reads a src/reachy/camera.py Camera on its own thread and keeps the latest frame, so the
    video stream, screenshots and several open pages never read the camera at the same time."""

    def __init__(self, camera, first_frame_timeout=5.0):
        self.camera = camera
        self.camera.open()
        self.last = None
        self._lock = threading.Lock()
        deadline = time.monotonic() + first_frame_timeout
        while self.last is None:
            self._read()
            if self.last is None:
                if time.monotonic() > deadline:
                    self.camera.close()
                    raise SystemExit("The camera opened but sent no picture. Unlock the phone and keep "
                                     "the camera uncovered, then try again.")
                time.sleep(0.05)
        threading.Thread(target=self._loop, daemon=True).start()

    def _read(self):
        frame = self.camera.get_frame()
        if frame is not None:
            with self._lock:
                self.last = frame

    def _loop(self):
        while True:
            self._read()
            time.sleep(0.005)

    def size(self):
        return self.last.shape[1], self.last.shape[0]

    def get_frame(self):
        with self._lock:
            return self.last


def make_camera_backends(name):
    """name: "iphone" (the cable-connected iPhone) or a webcam index like "0". No head."""
    from camera import IPhoneCamera, WebcamSource   # src/reachy/camera.py
    if name == "iphone":
        camera = IPhoneCamera()
        print(f"Using {camera.name} (camera index {camera.source})", flush=True)
    else:
        camera = WebcamSource(int(name))
    return CameraFrameSource(camera), None


# real Reachy Mini

def daemon_running():
    try:
        return b"running" in urllib.request.urlopen(config.DAEMON_STATUS_URL, timeout=2).read()
    except Exception:
        return False


class ReachyFrameSource:
    def __init__(self, mini):
        self.mini = mini
        self.last = None
        for _ in range(50):  # wait up to ~2.5 s for the first frame
            if self.get_frame() is not None:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("no frame from the Reachy camera")

    def size(self):
        return self.last.shape[1], self.last.shape[0]

    def get_frame(self):
        frame = self.mini.media.get_frame()
        if frame is not None:
            self.last = frame.copy()
        return self.last


class ReachyHeadDriver:
    def __init__(self, mini):
        self.mini = mini
        self.pitch = 0.0

    def set_pitch(self, degrees):
        from reachy_mini.utils import create_head_pose
        pose = create_head_pose(x=config.HEAD_X_MM, pitch=degrees, mm=True, degrees=True)
        self.mini.goto_target(head=pose, duration=0.3)
        self.pitch = degrees

    def get_pitch(self):
        return self.pitch

    def wiggle_antennas(self, degrees=config.ANTENNA_DEG):
        """The visual warning: one smooth swing of both antennas, about 1 s; the head stays still.
        Blocks for the whole swing (the study runs it on its own thread)."""
        a = np.deg2rad(degrees)
        for target, seconds in (([a, -a], 0.25), ([-a, a], 0.5), ([0.0, 0.0], 0.25)):
            self.mini.goto_target(antennas=np.array(target), duration=seconds)


def make_reachy_backends():
    from reachy_mini import ReachyMini
    from camera import CameraExposure   # src/reachy/camera.py; the same setup `main.py --camera reachy` does
    try:
        CameraExposure().enable()
    except Exception as exc:
        print(f"warning: camera exposure helper failed ({exc}); the image may be darker", flush=True)
    mini = ReachyMini()
    time.sleep(1.0)
    return ReachyFrameSource(mini), ReachyHeadDriver(mini)
